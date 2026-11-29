"""Manage the three in-memory outputs of the QGIS sampling-plot workflow."""
import re
from collections import defaultdict

from qgis.core import Qgis, QgsFeatureRequest, QgsVariantUtils

from .csv_exports import is_valid_height
from .outputs import find_owned_output
from .spatial import SpatialError


PARCEL_ROLE = "conglomerados_M37"
WINDOW_ROLE = "subparcelas_1x10_M37"
POINT_ROLE = "pontos_altura_M37"


def _layers(project):
    for role in (PARCEL_ROLE, WINDOW_ROLE, POINT_ROLE):
        layer = find_owned_output(project, role)
        if layer is not None:
            if layer.fields().indexFromName("UA") < 0:
                raise SpatialError(f"A camada {layer.name()} não tem o campo UA.")
            yield role, layer


def _ua(value):
    return "" if QgsVariantUtils.isNull(value) else str(value).strip()


def _ids(layer):
    index = layer.fields().indexFromName("UA")
    return {_ua(value) for value in layer.uniqueValues(index)} - {""}


def _attributes(layer, names):
    request = QgsFeatureRequest().setFlags(QgsFeatureRequest.NoGeometry)
    return request.setSubsetOfAttributes(names, layer.fields())


def parcel_summary(project):
    """Map every identifiable UA, including orphans, to (points, valid heights)."""
    counts = defaultdict(lambda: [0, 0])
    for role, layer in _layers(project):
        if role != POINT_ROLE:
            for ua in _ids(layer):
                counts.setdefault(ua, [0, 0])
            continue
        has_heights = {"status", "altura_m"}.issubset(layer.fields().names())
        fields = ["UA", "status", "altura_m"] if has_heights else ["UA"]
        for feature in layer.getFeatures(_attributes(layer, fields)):
            ua = _ua(feature["UA"])
            if ua:
                counts[ua][0] += 1
                if has_heights and is_valid_height(feature["status"], feature["altura_m"]):
                    counts[ua][1] += 1
    return {ua: tuple(counts[ua]) for ua in sorted(counts)}


def next_ua_id(project):
    """Choose a new UA after the highest CG number in any surviving output."""
    largest = 0
    for _, layer in _layers(project):
        for ua in _ids(layer):
            match = re.fullmatch(r"CG_([0-9]+)", ua)
            if match:
                largest = max(largest, int(match.group(1)))
    return f"CG_{largest + 1:03d}"


def _existing_ids(layer, ids):
    request = QgsFeatureRequest().setFilterFids(list(ids))
    request.setFlags(QgsFeatureRequest.NoGeometry).setNoAttributes()
    return {feature.id() for feature in layer.getFeatures(request)}


def _restore(layer, original, selected):
    # The memory provider allocates new feature IDs when records are restored.
    # Plot, window and point identifiers in the attributes remain unchanged.
    missing = original.keys() - _existing_ids(layer, original.keys())
    if missing:
        layer.deselect(list(missing))
        before = [original[fid] for fid in sorted(missing)]
        success, restored = layer.dataProvider().addFeatures(before)
        if not success or len(restored) != len(before):
            raise SpatialError(f"Falha ao recuperar registros na camada {layer.name()}.")
        old_and_new = zip(sorted(missing), restored)
        restore_selection = [feature.id() for fid, feature in old_and_new if fid in selected]
        if restore_selection:
            layer.select(restore_selection)
    layer.updateExtents()
    layer.triggerRepaint()


def delete_parcels(project, ua_ids):
    """Remove all features of selected UAs, with compensation across providers."""
    target = set(ua_ids)
    if not target or "" in target:
        raise SpatialError("Selecione ao menos uma parcela identificada.")
    changes, found = [], set()
    for _, layer in _layers(project):
        if layer.isEditable():
            raise SpatialError(f"Conclua a edição da camada {layer.name()} antes de excluir parcelas.")
        ids = set()
        for feature in layer.getFeatures(_attributes(layer, ["UA"])):
            ua = _ua(feature["UA"])
            if ua in target:
                found.add(ua)
                ids.add(feature.id())
        if ids:
            caps = layer.dataProvider().capabilities()
            required = Qgis.VectorProviderCapability.DeleteFeatures | Qgis.VectorProviderCapability.AddFeatures
            if layer.readOnly() or (caps & required) != required:
                raise SpatialError(f"A camada {layer.name()} não permite alterar os registros.")
            originals = {f.id(): f for f in layer.getFeatures(QgsFeatureRequest().setFilterFids(list(ids)))}
            changes.append((layer, originals, layer.selectedFeatureIds()))
    if found != target:
        raise SpatialError("A lista de parcelas mudou. Atualize a seleção antes de excluir.")

    attempted = []
    try:
        for layer, original, selected in changes:
            attempted.append((layer, original, selected))
            ids = set(original)
            if not layer.dataProvider().deleteFeatures(list(ids)) or _existing_ids(layer, ids):
                raise SpatialError(f"Falha ao excluir registros da camada {layer.name()}.")
            layer.deselect(list(ids))
            layer.updateExtents()
            layer.triggerRepaint()
    except Exception as error:
        recovery_errors = []
        for layer, original, selected in reversed(attempted):
            try:
                _restore(layer, original, selected)
            except Exception as recovery_error:
                recovery_errors.append(str(recovery_error))
        if recovery_errors:
            raise SpatialError("Exclusão interrompida. Recuperação incompleta: " + " ".join(recovery_errors)) from error
        raise
