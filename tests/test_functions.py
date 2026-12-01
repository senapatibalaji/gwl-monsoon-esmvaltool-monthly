"""Test the diagnostic functions on made-up data with known answers.

No climate data needed:  python tests/test_functions.py
"""
import sys
from pathlib import Path

import cf_units
import cftime
import iris
import iris.coords
import iris.cube
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "diag_scripts"))
import gwl_monthly_climatology as g  # noqa: E402

# Made-up monthly data, 2000-2100, on a 3 (lat) x 2 (lon) grid.
# Value = year + month/100, e.g. July 2043 -> 2043.07, so every mean is
# easy to work out by hand.
years = np.arange(2000, 2101)
dates = [cftime.DatetimeNoLeap(y, m, 15) for y in years for m in range(1, 13)]
units = "days since 1850-01-01"
time = iris.coords.DimCoord(
    cftime.date2num(dates, units, calendar="noleap"),
    standard_name="time", units=cf_units.Unit(units, calendar="noleap"))
lat = iris.coords.DimCoord([-30.0, 0.0, 30.0], standard_name="latitude",
                           units="degrees")
lon = iris.coords.DimCoord([0.0, 180.0], standard_name="longitude",
                           units="degrees")
values = np.array([d.year + d.month / 100 for d in dates])
data = np.broadcast_to(values[:, None, None], (len(dates), 3, 2)).copy()
cube = iris.cube.Cube(data, var_name="tas", units="K",
                      dim_coords_and_dims=[(time, 0), (lat, 1), (lon, 2)])

# 1. Window centred on 2043 with 21 years -> 2033-2053
assert g.window_years(2043, 21) == (2033, 2053)

# 2. Monthly climatology over that window
clim, start, end, n = g.gwl_monthly_climatology(cube, 2043, 21)
assert (start, end, n) == (2033, 2053, 21)
assert clim.shape == (12, 3, 2)
assert list(clim.coord("month_number").points) == list(range(1, 13))
# mean of years 2033..2053 is 2043, so July should be 2043.07
assert np.allclose(clim.data[6], 2043.07)
assert np.allclose(clim.data[0], 2043.01)

# 3. Window running past the end of the data -> warning, fewer years
_, _, _, n = g.gwl_monthly_climatology(cube, 2095, 21)
assert n == 16  # only 2085-2100 exist

# 4. Summer minus winter on a field where Jun-Sep are wet
c2 = clim.copy(data=np.zeros(clim.shape))
c2.data[4:9] = 10.0  # MJJAS = 10, NDJFM = 0
smw = g.summer_minus_winter(c2)
assert np.allclose(smw.data[2], 10.0)   # 30N: summer is MJJAS -> +10
assert np.allclose(smw.data[1], 10.0)   # equator counted as NH
assert np.allclose(smw.data[0], -10.0)  # 30S: summer is NDJFM -> -10

# 5. Multi-model mean / std
a = clim.copy(data=np.full(clim.shape, 1.0))
b = clim.copy(data=np.full(clim.shape, 3.0))
mean, std = g.stack_mean_std([a, b])
assert np.allclose(mean.data, 2.0)
assert np.allclose(std.data, np.sqrt(2.0))

print("All tests passed")
