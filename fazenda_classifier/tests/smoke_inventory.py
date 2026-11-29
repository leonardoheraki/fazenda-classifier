"""Native QGIS acceptance checks using synthetic rasters, with ML imports blocked.
Run: QT_QPA_PLATFORM=offscreen /usr/bin/python3 tests/smoke_inventory.py
"""
import csv
import importlib
import importlib.abc
import sys
import tempfile
import types
import unittest
from pathlib import Path
from collections import Counter
from unittest.mock import patch

class BlockMachineLearning(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'torch','torchvision','PIL','tensorflow','onnxruntime'}:
            raise AssertionError('Forbidden dependency requested: '+fullname)

sys.meta_path.insert(0, BlockMachineLearning())
import numpy as np
from osgeo import gdal
from qgis.core import QgsApplication, QgsProject, QgsCoordinateReferenceSystem, QgsRasterLayer, QgsPointXY, QgsVectorLayer
from qgis.PyQt.QtCore import QItemSelectionModel
from qgis.PyQt.QtWidgets import QMainWindow
from qgis.gui import QgsMapCanvas
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT.parent))
app=QgsApplication([],False)
app.initQgis()
plugin=importlib.import_module(ROOT.name)
from fazenda_classifier.outputs import mark_owned_output, find_owned_output

class NativeInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.folder=Path(self.tmp.name)
        self.project=QgsProject.instance(); self.project.clear()
        self.crs=QgsCoordinateReferenceSystem('EPSG:31982'); self.project.setCrs(self.crs)
        self.parent=QMainWindow(); self.canvas=QgsMapCanvas(self.parent); self.canvas.setDestinationCrs(self.crs)
        self.iface=types.SimpleNamespace(mainWindow=lambda:self.parent,mapCanvas=lambda:self.canvas)
        self.messages=[]
        self.patchers=[patch.object(plugin.QMessageBox,'warning',side_effect=lambda *a:self.messages.append(a[-1])),
            patch.object(plugin.QMessageBox,'information',return_value=None),
            patch.object(plugin.QMessageBox,'question',return_value=plugin.QMessageBox.StandardButton.Yes)]
        for p in self.patchers:p.start()
        self.mds=self.raster('MDS',120);self.mdt=self.raster('MDT',100);self.rgb=self.raster('RGB',50,bands=3)
        self.window=plugin.MainWindow(str(ROOT),self.iface)
        self.window.get_temp_folder=lambda:str(self.folder)
        for combo,layer in ((self.window.mdsComboBox,self.mds),(self.window.mdtComboBox,self.mdt),(self.window.orthoComboBox,self.rgb)):
            combo.setCurrentIndex(combo.findData(layer.id()))

    def tearDown(self):
        self.window._tree_batch.clear();self.window._tree_record=None;self.window.capture_points=[]
        self.window.close();self.window.deleteLater();self.parent.close();self.canvas.deleteLater()
        app.processEvents();self.project.clear()
        for p in reversed(self.patchers):p.stop()
        self.tmp.cleanup()

    def raster(self,name,value,bands=1):
        path=self.folder/(name+'.tif')
        ds=gdal.GetDriverByName('GTiff').Create(str(path),400,400,bands,gdal.GDT_Float32 if bands==1 else gdal.GDT_Byte)
        ds.SetGeoTransform((542000,.5,0,7192200,0,-.5));ds.SetProjection(self.crs.toWkt())
        for band in range(1,bands+1):
            ds.GetRasterBand(band).WriteArray(np.full((400,400),value+band-1))
        ds=None
        layer=QgsRasterLayer(str(path),name,'gdal');self.assertTrue(layer.isValid());self.project.addMapLayer(layer)
        return layer

    def test_real_ui_tree_measurement_native_tiff_finalize_export_without_ml(self):
        w=self.window
        self.assertEqual(w.workflowTabs.count(),2)
        self.assertEqual(w.treeListTable.columnCount(),4)
        self.assertFalse(hasattr(w,'classifyAllSpeciesButton'))
        w.select_area(QgsPointXY(542100,7192100))
        self.assertEqual(w._tree_record.height,20)
        w.treeIdLineEdit.setText('0001');w.treeUaLineEdit.setText('001')
        w.start_polygon_capture()
        for x,y in [(542096,7192097),(542104,7192097),(542104,7192103),(542096,7192103)]:
            w.add_point_to_polygon(QgsPointXY(x,y))
        w.finish_polygon_capture()
        self.assertEqual(w._tree_record.area,48)
        self.assertEqual(w._tree_record.diameter,10)
        output=Path(w._tree_record.crown_tiff_path);self.assertTrue(output.is_file(),self.messages)
        native=gdal.Open(str(output));self.assertEqual(native.GetGeoTransform()[1],.5);native=None
        w.select_area(QgsPointXY(542120,7192120))
        self.assertEqual(w._tree_record.x,542100) # cannot discard completed crown
        w.finalize_tree_list();self.assertEqual(len(w._tree_batch),1)
        self.assertEqual(w.treeListTable.item(0,0).text(),'0001')
        path=self.folder/'tree.csv'
        with patch.object(plugin.QFileDialog,'getSaveFileName',return_value=(str(path),'Relatório completo das árvores (*.csv)')):
            w.export_to_csv()
        self.assertTrue(path.is_file(),self.messages)
        with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        self.assertEqual(rows[0]['arvore_id'],'0001');self.assertEqual(float(rows[0]['altura']),20)
        self.assertEqual(float(rows[0]['area_copa']),48);self.assertNotIn('confidence',rows[0])
        self.assertFalse(self.messages,self.messages)

    def test_rotated_parcel_100_windows_colocated_heights_csv(self):
        w=self.window
        w.create_m37_conglomerate(QgsPointXY(542100,7192100),self.mds,self.mdt,azimuth=30)
        parcels=w.get_vector_layer_by_name('conglomerados_M37');subs=w.get_vector_layer_by_name('subparcelas_1x10_M37');points=w.get_vector_layer_by_name('pontos_altura_M37')
        self.assertEqual(parcels.featureCount(),1);self.assertEqual(subs.featureCount(),100);self.assertEqual(points.featureCount(),100)
        self.assertAlmostEqual(next(parcels.getFeatures()).geometry().area(),10000,places=5)
        for p in points.getFeatures():self.assertEqual(p['status'],'valido');self.assertEqual(p['altura_m'],20)
        path=self.folder/'parcels.csv'
        with patch.object(plugin.QFileDialog,'getSaveFileName',return_value=(str(path),'Fazenda ECO — Parcelas (*.csv)')):
            w.export_m37_points_to_csv()
        with path.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f,delimiter=';'))
        self.assertEqual(len(rows),100);self.assertEqual(rows[0]['unidade_registro'],'ponto_amostral_raster')
        self.assertFalse(self.messages,self.messages)

    def test_placement_move_rotate_fix_and_cancel(self):
        w=self.window
        w.activate_m37_tool()
        w.handle_m37_click(QgsPointXY(542095,7192095),plugin.Qt.MouseButton.LeftButton)
        w._set_m37_mode('move');w.handle_m37_move(QgsPointXY(542100,7192100))
        self.assertEqual(w._m37_center.x(),542100)
        w._set_m37_mode('rotate');w.handle_m37_move(QgsPointXY(542110,7192110))
        self.assertAlmostEqual(w.m37AzimuthSpin.value(),45)
        self.assertIsNone(w.get_vector_layer_by_name('conglomerados_M37'))
        w.confirm_m37_placement()
        parcels=w.get_vector_layer_by_name('conglomerados_M37')
        self.assertEqual(parcels.featureCount(),1)
        self.assertEqual(next(parcels.getFeatures())['azimute_graus'],45)
        w.activate_m37_tool();w.handle_m37_click(QgsPointXY(542100,7192100),plugin.Qt.MouseButton.LeftButton)
        w.cancel_m37_placement()
        self.assertEqual(parcels.featureCount(),1)
        self.assertFalse(self.messages,self.messages)

    def place_parcel(self, width, length, x, y, azimuth):
        w = self.window
        w.m37WidthSpin.setValue(width)
        w.m37LengthSpin.setValue(length)
        w.generateM37Button.click()
        w.handle_m37_click(QgsPointXY(x, y), plugin.Qt.MouseButton.LeftButton)
        w.m37AzimuthSpin.setValue(azimuth)
        preview = w._m37_preview.asGeometry()
        self.assertAlmostEqual(preview.area(), width * length, places=5)
        w.fixM37Button.click()
        self.assertFalse(self.messages, self.messages)
        return preview

    def test_configurable_parcels_rotated_geometry_heights_and_mixed_ua_csv(self):
        w = self.window
        self.assertEqual((w.m37WidthSpin.value(), w.m37LengthSpin.value()), (100, 100))
        previews = {
            'CG_001': self.place_parcel(50, 50, 542055, 7192150, 0),
            'CG_002': self.place_parcel(25, 50, 542125, 7192075, 37),
        }
        areas = {'CG_001': 2500, 'CG_002': 1250}
        counts = {'CG_001': 25, 'CG_002': 13}
        parcels = {f['UA']: f for f in w.get_vector_layer_by_name('conglomerados_M37').getFeatures()}
        self.assertEqual(set(parcels), set(areas))
        for ua, parcel in parcels.items():
            self.assertEqual(parcel['area_m2'], areas[ua])
            self.assertAlmostEqual(parcel['area_ha'], areas[ua] / 10000)
            self.assertAlmostEqual(previews[ua].symDifference(parcel.geometry()).area(), 0, places=6)
        self.assertEqual(parcels['CG_002']['azimute_graus'], 37)
        self.assertEqual(parcels['CG_002']['largura_m'], 25)
        self.assertEqual(parcels['CG_002']['comprimento_m'], 50)
        self.assertEqual(parcels['CG_002']['n_janelas'], 13)

        windows = {}
        for feature in w.get_vector_layer_by_name('subparcelas_1x10_M37').getFeatures():
            ua = feature['UA']
            window = feature.geometry()
            self.assertAlmostEqual(window.area(), 10, places=6)
            self.assertLess(window.difference(parcels[ua].geometry()).area(), 1e-6)
            windows[(ua, feature['subparcela_id'])] = window
        self.assertEqual(Counter(ua for ua, _ in windows), counts)

        points = list(w.get_vector_layer_by_name('pontos_altura_M37').getFeatures())
        self.assertEqual(Counter(p['UA'] for p in points), counts)
        for p in points:
            window = windows[(p['UA'], p['subparcela_id'])]
            self.assertLess(window.centroid().distance(p.geometry()), 1e-6)
            maximum_xy = QgsPointXY(p['x_mds_max'], p['y_mds_max'])
            self.assertTrue(window.buffer(1e-7, 4).contains(maximum_xy))
            self.assertEqual((p['status'], p['altura_m']), ('valido', 20))

        path = self.folder / 'mixed.csv'
        with patch.object(plugin.QFileDialog, 'getSaveFileName', return_value=(str(path), 'Fazenda ECO — Parcelas (*.csv)')):
            w.exportM37CsvButton.click()
        self.assertFalse(self.messages, self.messages)
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream, delimiter=';'))
        self.assertEqual(Counter(row['UA'] for row in rows), counts)
        for ua, count in counts.items():
            ids = sorted(int(row['ponto_id']) for row in rows if row['UA'] == ua)
            self.assertEqual(ids, list(range(1, count + 1)))

    def test_resize_preview_and_cancel_sampling_keeps_existing_ua(self):
        w = self.window
        self.place_parcel(20, 50, 542100, 7192100, 18)
        w.generateM37Button.click()
        w.handle_m37_click(QgsPointXY(542100, 7192100), plugin.Qt.MouseButton.LeftButton)
        w.m37WidthSpin.setValue(5)
        w.m37LengthSpin.setValue(5)
        self.assertFalse(w.fixM37Button.isEnabled())
        w.m37LengthSpin.setValue(80)
        self.assertEqual(w.m37CountLabel.text(), '4')
        self.assertFalse(w.fixM37Button.isEnabled())
        w.m37LengthSpin.setValue(100)
        self.assertTrue(w.fixM37Button.isEnabled())
        self.assertAlmostEqual(w._m37_preview.asGeometry().area(), 500, places=5)
        with patch.object(plugin, 'QProgressDialog') as dialog:
            dialog.return_value.wasCanceled.side_effect = [False, True]
            w.fixM37Button.click()
        self.assertIn('cancelada', w.m37StatusLabel.text())
        self.assertEqual(w.last_ua_id, 'CG_001')
        for name, count in [('conglomerados_M37', 1), ('subparcelas_1x10_M37', 10), ('pontos_altura_M37', 10)]:
            self.assertEqual(w.get_vector_layer_by_name(name).featureCount(), count)

    def test_short_parcel_requires_five_windows_and_orients_them_to_fit(self):
        w = self.window
        w.m37WidthSpin.setValue(50)
        w.m37LengthSpin.setValue(5)
        self.assertEqual(w.m37CountLabel.text(), '3')
        self.assertFalse(w.generateM37Button.isEnabled())
        preview = self.place_parcel(100, 5, 542100, 7192100, 0)
        windows = {f['subparcela_id']: f.geometry() for f in
                   w.get_vector_layer_by_name('subparcelas_1x10_M37').getFeatures()}
        self.assertEqual(len(windows), 5)
        for p in w.get_vector_layer_by_name('pontos_altura_M37').getFeatures():
            window = windows[p['subparcela_id']]
            self.assertAlmostEqual(window.boundingBox().width(), 10)
            self.assertAlmostEqual(window.boundingBox().height(), 1)
            self.assertLess(window.difference(preview).area(), 1e-6)
            self.assertTrue(window.contains(QgsPointXY(p['x_mds_max'], p['y_mds_max'])))
            self.assertEqual(p['altura_m'], 20)
        path = self.folder / 'short.csv'
        with patch.object(plugin.QFileDialog, 'getSaveFileName', return_value=(str(path), 'Fazenda ECO — Parcelas (*.csv)')):
            w.exportM37CsvButton.click()
        self.assertFalse(self.messages, self.messages)
        with path.open(encoding='utf-8-sig', newline='') as stream:
            self.assertEqual(len(list(csv.DictReader(stream, delimiter=';'))), 5)

    def test_raster_boundary_four_valid_heights_rejected_five_accepted(self):
        w = self.window
        self.place_parcel(10, 60, 542100, 7192100, 0)
        roles = ('conglomerados_M37', 'subparcelas_1x10_M37', 'pontos_altura_M37')
        layers = [w.get_vector_layer_by_name(role) for role in roles]

        # The rasters end at northing 7192200. Two of the six windows fall outside.
        w.generateM37Button.click()
        w.handle_m37_click(QgsPointXY(542100, 7192190), plugin.Qt.MouseButton.LeftButton)
        w.fixM37Button.click()
        self.assertEqual([layer.featureCount() for layer in layers], [1, 6, 6])
        self.assertEqual(w.last_ua_id, 'CG_001')
        self.assertIn('4', ' '.join([w.m37StatusLabel.text(), *self.messages]))
        self.messages.clear()

        # Moving 10 m south brings one more window inside. The missing height
        # is retained for inspection in the second parcel's six exported rows.
        self.place_parcel(10, 60, 542100, 7192180, 0)
        self.assertEqual(w.last_ua_id, 'CG_002')
        self.assertEqual([layer.featureCount() for layer in layers], [2, 12, 12])
        statuses = [point['status'] for point in layers[-1].getFeatures() if point['UA'] == 'CG_002']
        self.assertEqual(statuses.count('valido'), 5)
        path = self.folder / 'accepted.csv'
        with patch.object(plugin.QFileDialog, 'getSaveFileName', return_value=(str(path), 'Fazenda ECO — Parcelas (*.csv)')):
            w.exportM37CsvButton.click()
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream, delimiter=';'))
        self.assertEqual(Counter(row['UA'] for row in rows), {'CG_001': 6, 'CG_002': 6})

    def test_removing_selected_legacy_parcels_restores_export(self):
        w = self.window
        roles = ('conglomerados_M37', 'subparcelas_1x10_M37', 'pontos_altura_M37')
        for easting in (542040, 542080, 542120, 542160):
            self.place_parcel(10, 50, easting, 7192100, 0)
        layers = [w.get_vector_layer_by_name(role) for role in roles]
        points = layers[-1]

        # Recreate two UAs saved with insufficient valid heights by an earlier version.
        legacy_limits = {'CG_002': 3, 'CG_003': 2}
        status_index = points.fields().indexFromName('status')
        height_index = points.fields().indexFromName('altura_m')
        updates = {p.id(): {status_index: 'sem_valor_mds_janela', height_index: None}
                   for p in points.getFeatures()
                   if p['UA'] in legacy_limits and p['ponto_id'] > legacy_limits[p['UA']]}
        self.assertTrue(points.dataProvider().changeAttributeValues(updates))
        w._refresh_m37_parcel_list()
        table = w.m37ParcelTable
        counts = {table.item(i, 0).text(): (table.item(i, 1).text(), table.item(i, 2).text())
                  for i in range(table.rowCount())}
        self.assertEqual(counts['CG_002'], ('5', '3'))
        self.assertEqual(counts['CG_003'], ('5', '2'))

        path = self.folder / 'remaining.csv'
        with patch.object(plugin.QFileDialog, 'getSaveFileName', return_value=(str(path), 'Fazenda ECO — Parcelas (*.csv)')):
            w.exportM37CsvButton.click()
        self.assertFalse(path.exists())
        self.assertTrue(self.messages)
        self.messages.clear()

        def select_legacy_rows():
            table.clearSelection()
            for row in range(table.rowCount()):
                if table.item(row, 0).text() in legacy_limits:
                    table.selectionModel().select(table.model().index(row, 0),
                        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)

        select_legacy_rows()
        with patch.object(plugin.QMessageBox, 'question', return_value=plugin.QMessageBox.StandardButton.No) as confirm:
            w.deleteM37ParcelsButton.click()
            confirm.assert_called_once()
        self.assertEqual([layer.featureCount() for layer in layers], [4, 20, 20])

        select_legacy_rows()
        w.deleteM37ParcelsButton.click()
        self.assertFalse(self.messages, self.messages)
        for layer, expected_count in zip(layers, [1, 5, 5]):
            ids = Counter(feature['UA'] for feature in layer.getFeatures())
            self.assertEqual(ids, {'CG_001': expected_count, 'CG_004': expected_count})
        self.assertEqual({table.item(i, 0).text() for i in range(table.rowCount())}, {'CG_001', 'CG_004'})

        with patch.object(plugin.QFileDialog, 'getSaveFileName', return_value=(str(path), 'Fazenda ECO — Parcelas (*.csv)')):
            w.exportM37CsvButton.click()
        with path.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.DictReader(stream, delimiter=';'))
        self.assertEqual(Counter(row['UA'] for row in rows), {'CG_001': 5, 'CG_004': 5})
        self.place_parcel(10, 50, 542090, 7192110, 0)
        self.assertEqual(len({p['UA'] for p in layers[0].getFeatures()}), 3)

    def test_partial_write_cleans_only_new_ua(self):
        w = self.window
        self.place_parcel(10, 50, 542100, 7192100, 0)
        roles = ('conglomerados_M37', 'subparcelas_1x10_M37', 'pontos_altura_M37')
        layers = [w.get_vector_layer_by_name(role) for role in roles]
        provider = layers[1].dataProvider()
        add = provider.addFeatures

        def add_only_first(features):
            success, written = add(features[:1])
            self.assertTrue(success)
            return False, written

        w.generateM37Button.click()
        w.handle_m37_click(QgsPointXY(542125, 7192100), plugin.Qt.MouseButton.LeftButton)
        with patch.object(provider, 'addFeatures', side_effect=add_only_first):
            w.fixM37Button.click()
        self.assertEqual([layer.featureCount() for layer in layers], [1, 5, 5])
        for layer in layers:
            self.assertEqual({f['UA'] for f in layer.getFeatures()}, {'CG_001'})
        self.assertEqual(w.last_ua_id, 'CG_001')
        self.assertIn('Falha ao gravar', self.messages[-1])

    def test_failed_delete_restores_selected_parcel_and_its_windows(self):
        w = self.window
        self.place_parcel(10, 50, 542100, 7192100, 0)
        self.place_parcel(10, 50, 542125, 7192100, 0)
        roles = ('conglomerados_M37', 'subparcelas_1x10_M37', 'pontos_altura_M37')
        layers = [w.get_vector_layer_by_name(role) for role in roles]

        def contents():
            return [sorted((f['UA'], f.geometry().asWkt(), str(f.attributes()))
                           for f in layer.getFeatures()) for layer in layers]

        before = contents()
        window_provider = layers[1].dataProvider()
        provider_class = type(window_provider)
        delete = provider_class.deleteFeatures

        def fail_in_windows(provider, ids):
            if provider == window_provider:
                # Fail after a partial delete in the second layer.
                self.assertTrue(delete(provider, list(ids)[:1]))
                return False
            return delete(provider, ids)

        w.m37ParcelTable.selectRow(0)
        with patch.object(provider_class, 'deleteFeatures', fail_in_windows):
            w.deleteM37ParcelsButton.click()
        self.assertTrue(self.messages)
        self.assertEqual(contents(), before)

    def test_no_rgb_or_height_keeps_crown_and_allows_report(self):
        w=self.window
        for combo in (w.orthoComboBox,w.mdsComboBox,w.mdtComboBox):combo.setCurrentIndex(-1)
        w.select_area(QgsPointXY(542100,7192100))
        self.assertIsNone(w._tree_record.height)
        w.start_polygon_capture()
        for x,y in [(542096,7192097),(542104,7192097),(542104,7192103),(542096,7192103)]:
            w.add_point_to_polygon(QgsPointXY(x,y))
        w.finish_polygon_capture()
        self.assertEqual(w._tree_record.area,48)
        self.assertEqual(w._tree_record.crown_tiff_path,'')
        self.assertEqual(len(self.messages),1)
        w.finalize_tree_list()
        self.assertTrue(w.exportButton.isEnabled())
        self.assertIsNone(w._tree_batch.records[0].as_csv_row()['altura'])

    def test_output_ownership_does_not_adopt_unmarked_layers(self):
        layer=QgsVectorLayer('Point?crs=EPSG:31982','pontos_altura_M37','memory');self.project.addMapLayer(layer)
        self.assertIsNone(find_owned_output(self.project,'pontos_altura_M37'))
        mark_owned_output(layer,'pontos_altura_M37')
        self.assertEqual(find_owned_output(self.project,'pontos_altura_M37'),layer)
        second=QgsVectorLayer('Point?crs=EPSG:31982','another','memory');self.project.addMapLayer(second);mark_owned_output(second,'pontos_altura_M37')
        with self.assertRaisesRegex(ValueError,'mais de uma'):find_owned_output(self.project,'pontos_altura_M37')

if __name__=='__main__':unittest.main()
