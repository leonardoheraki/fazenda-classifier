"""Systematic plot sampling in local, unrotated metre coordinates."""
from decimal import Decimal, ROUND_HALF_UP
import math


class ParcelGrid:
    """Distribute one full 1 × 10 m window per 100 m², rounded per plot."""

    def __init__(self, width=100.0, length=100.0):
        self.width = float(width)
        self.length = float(length)
        self.area = self.width * self.length
        if not math.isfinite(self.area) or self.width <= 0 or self.length <= 0:
            raise ValueError("Informe largura e comprimento positivos e finitos, em metros.")

        # Use the decimal values entered in the UI for half-window rounding.
        target = Decimal(str(self.width)) * Decimal(str(self.length)) / 100
        self.count = max(1, int(target.to_integral_value(rounding=ROUND_HALF_UP)))

        # Prefer windows parallel to the plot length, as in the original layout.
        # A narrow plot can fit a full window along its width instead.
        for offset, window_width, window_length in ((0, 1, 10), (90, 10, 1)):
            capacity_east = math.floor(self.width / window_width)
            capacity_north = math.floor(self.length / window_length)
            if capacity_east * capacity_north >= self.count:
                self.window_azimuth_offset = offset
                break
        else:
            raise ValueError("Para alinhar as janelas aos lados da parcela, um lado precisa ter pelo menos 10 m e o outro, 1 m.")

        # Start near the historical 10 m spacing. Each column must contain at
        # least one window, and the busiest column must fit along the north axis.
        min_columns = (self.count + capacity_north - 1) // capacity_north
        max_columns = min(self.count, capacity_east)
        preferred = math.floor(self.width / 10 + 0.5)
        self._columns = max(min_columns, min(preferred, max_columns))

    def cells(self):
        """Yield (east index, north index, east offset, north offset) in ID order."""
        columns = self._columns
        spacing_east = self.width / columns
        previous = 0
        for column in range(1, columns + 1):
            # Round the cumulative quota so extra windows are spread throughout
            # the plot. Consecutive columns differ by at most one window.
            cumulative = (column * self.count + columns // 2) // columns
            rows = cumulative - previous
            previous = cumulative
            east = (column - 0.5) * spacing_east - self.width / 2
            spacing_north = self.length / rows
            for row in range(1, rows + 1):
                north = (row - 0.5) * spacing_north - self.length / 2
                yield column, row, east, north
