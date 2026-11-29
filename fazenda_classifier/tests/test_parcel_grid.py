"""Plot sampling geometry and rounding, independent of the QGIS runtime."""
from collections import Counter
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest


spec = spec_from_file_location("parcel_grid", Path(__file__).parents[1] / "parcel_grid.py")
module = module_from_spec(spec)
spec.loader.exec_module(module)
ParcelGrid = module.ParcelGrid


class ParcelGridTests(unittest.TestCase):
    def test_default_preserves_every_legacy_center_and_id_order(self):
        grid = ParcelGrid(100, 100)
        expected = [(i + 1, j + 1, (i + 0.5) * 10 - 50, (j + 0.5) * 10 - 50)
                    for i in range(10) for j in range(10)]
        self.assertEqual(list(grid.cells()), expected)
        self.assertEqual(grid.window_azimuth_offset, 0)
        self.assertEqual(grid.area, 10000)

    def test_density_containment_and_separation(self):
        for width, length, expected in [
            (50, 50, 25), (20, 50, 10), (100, 50, 50), (200, 100, 200),
            (25, 25, 6), (15, 10, 2), (14.99, 10, 1), (8, 18.75, 2),
            (6.25, 40, 3), (10, 1, 1), (1, 10, 1), (5, 100, 5),
            (100, 5, 5), (1999.9, 1.5, 30), (1.5, 1999.9, 30)
        ]:
            with self.subTest(width=width, length=length):
                grid = ParcelGrid(width, length)
                cells = list(grid.cells())
                self.assertEqual(grid.count, expected)
                self.assertEqual(len(cells), expected)
                rows_per_column = Counter(column for column, *_ in cells).values()
                self.assertLessEqual(max(rows_per_column) - min(rows_per_column), 1)
                window_x, window_y = (10, 1) if grid.window_azimuth_offset else (1, 10)
                for i, (_, _, x, y) in enumerate(cells):
                    self.assertLessEqual(abs(x) + window_x / 2, width / 2 + 1e-10)
                    self.assertLessEqual(abs(y) + window_y / 2, length / 2 + 1e-10)
                    for _, _, other_x, other_y in cells[:i]:
                        self.assertTrue(abs(other_x - x) >= window_x - 1e-10 or
                                        abs(other_y - y) >= window_y - 1e-10)

    def test_window_direction_on_narrow_plots(self):
        self.assertEqual(ParcelGrid(5, 100).window_azimuth_offset, 0)
        self.assertEqual(ParcelGrid(100, 5).window_azimuth_offset, 90)

    def test_invalid_or_too_small(self):
        for width, length in [(0, 10), (-20, 100), (50, 0.5), (9.99, 9.99),
                              (float("inf"), 10), (10, float("nan"))]:
            with self.subTest(width=width, length=length), self.assertRaises(ValueError):
                ParcelGrid(width, length)


if __name__ == "__main__":
    unittest.main()
