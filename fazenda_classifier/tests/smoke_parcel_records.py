"""Native QGIS checks for deleting plots from the plugin's three memory layers."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from qgis.core import QgsApplication, QgsFeature, QgsGeometry, QgsPointXY, QgsProject, QgsVectorLayer

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from fazenda_classifier.outputs import mark_owned_output
from fazenda_classifier.parcel_records import (
    PARCEL_ROLE, POINT_ROLE, WINDOW_ROLE, delete_parcels, next_ua_id, parcel_summary,
)
from fazenda_classifier.spatial import SpatialError


class ParcelDeletionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QgsApplication.instance() or QgsApplication([], False)
        cls.app.initQgis()

    def setUp(self):
        self.project = QgsProject.instance()
        self.project.clear()
        self.layers = []
        for role in (PARCEL_ROLE, WINDOW_ROLE, POINT_ROLE):
            layer = QgsVectorLayer("Point?crs=EPSG:31982&field=UA:string&field=status:string&field=altura_m:double",
                                   role, "memory")
            mark_owned_output(layer, role)
            self.project.addMapLayer(layer)
            self.layers.append(layer)
            for ua in ("CG_001", "CG_002", "CG_003"):
                for index in range(1 if role == PARCEL_ROLE else 3):
                    f = QgsFeature(layer.fields())
                    f.setAttributes([ua, "valido", 7.5])
                    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(index, int(ua[-1]))))
                    self.assertTrue(layer.dataProvider().addFeatures([f])[0])
            layer.selectAll()

    def tearDown(self):
        self.project.clear()

    def snapshot(self):
        return [sorted((f["UA"], f["status"], f["altura_m"], f.geometry().asWkt()) for f in layer.getFeatures())
                for layer in self.layers]

    def test_restore_after_partial_provider_failure(self):
        before = self.snapshot()
        keep_ids = [{f.id() for f in layer.getFeatures() if f["UA"] == "CG_003"} for layer in self.layers]
        provider = self.layers[1].dataProvider()
        real_delete = provider.deleteFeatures

        def partial_delete(ids):
            self.assertTrue(real_delete(sorted(ids)[:2]))
            return False

        with patch.object(provider, "deleteFeatures", side_effect=partial_delete):
            with self.assertRaisesRegex(SpatialError, "excluir registros"):
                delete_parcels(self.project, {"CG_001", "CG_002"})
        self.assertEqual(self.snapshot(), before)
        for layer, unchanged_ids in zip(self.layers, keep_ids):
            self.assertEqual(unchanged_ids, {f.id() for f in layer.getFeatures() if f["UA"] == "CG_003"})
            self.assertEqual(layer.selectedFeatureCount(), layer.featureCount())

    def test_active_user_edits_preserved_and_delete_can_be_retried(self):
        points = self.layers[-1]
        self.assertTrue(points.startEditing())
        f = next(points.getFeatures())
        points.changeAttributeValue(f.id(), points.fields().indexFromName("altura_m"), 9.75)
        before = self.snapshot()
        with self.assertRaisesRegex(SpatialError, "edição"):
            delete_parcels(self.project, {"CG_002"})
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(points.isEditable())
        self.assertTrue(points.isModified())
        self.assertTrue(points.commitChanges())
        delete_parcels(self.project, {"CG_002"})
        self.assertEqual(parcel_summary(self.project), {"CG_001": (3, 3), "CG_003": (3, 3)})
        self.assertEqual(next_ua_id(self.project), "CG_004")


if __name__ == "__main__":
    unittest.main()
