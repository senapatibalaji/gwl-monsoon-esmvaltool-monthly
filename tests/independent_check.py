"""Check one member of a finished run against the raw files, WITHOUT ESMValTool.

Recomputes with plain xarray/pandas:
  1. the GWL exceedance year (global-mean tas, anomaly against 1850-1900,
     21-year centred running mean, first year above the GWL within 2000-2100)
  2. the July pr climatology in the 21-year window around that year
and compares them with the run's output.

If the raw data are already on the 1x1 degree output grid, the July maps are
compared point by point. Otherwise (native grid) the global means are compared:
ESMValTool's area-weighted regridding conserves the global mean, so they
should agree to a fraction of a percent.

Example (CMIP7 on JASMIN):
  D=/badc/cmip7/data/MIP-DRS7/CMIP7
  python tests/independent_check.py output/recipe_test_<date> \\
      --project CMIP7 --model UKCM2a-0-HH --member r1i1p1f1 \\
      --exp historical-scen7-h --gwl 2.0 \\
      --tas "$D/CMIP/*/UKCM2a-0-HH/historical/r1i1p1f1/glb/mon/tas/tavg-h2m-hxy-u/*/v*/*.nc" \\
            "$D/ScenarioMIP/*/UKCM2a-0-HH/scen7-h/r1i1p1f1/glb/mon/tas/tavg-h2m-hxy-u/*/v*/*.nc" \\
      --pr  "$D/CMIP/*/UKCM2a-0-HH/historical/r1i1p1f1/glb/mon/pr/tavg-u-hxy-u/*/v*/*.nc" \\
            "$D/ScenarioMIP/*/UKCM2a-0-HH/scen7-h/r1i1p1f1/glb/mon/pr/tavg-u-hxy-u/*/v*/*.nc"

Each of --tas and --pr takes two quoted glob patterns: historical, then
scenario. Use only one version folder per variable (e.g. 'latest' or a
specific v<date>).
"""
import argparse
import glob
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr


def open_files(pattern):
    files = sorted(glob.glob(pattern))
    if not files:
        raise SystemExit(f"No files match: {pattern}")
    try:  # newer xarray
        times = {"decode_times": xr.coders.CFDatetimeCoder(use_cftime=True)}
    except AttributeError:  # older xarray
        times = {"use_cftime": True}
    return xr.open_mfdataset(files, combine="by_coords", data_vars="minimal",
                             coords="minimal", compat="override", **times)


def load(var, hist_pattern, scen_pattern):
    """Join historical and scenario; where they overlap, keep the scenario."""
    hist = open_files(hist_pattern)[var]
    scen = open_files(scen_pattern)[var]
    first_scen_year = int(scen.time.dt.year.min())
    hist = hist.sel(time=hist.time.dt.year < first_scen_year)
    return xr.concat([hist, scen], dim="time")


def lat_name(da):
    return "lat" if "lat" in da.dims else "latitude"


def lon_name(da):
    return "lon" if "lon" in da.dims else "longitude"


def global_mean(da):
    lat, lon = lat_name(da), lon_name(da)
    return da.weighted(np.cos(np.deg2rad(da[lat]))).mean((lat, lon))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", help="the run folder (contains work/)")
    parser.add_argument("--project", required=True, choices=["CMIP6", "CMIP7"])
    parser.add_argument("--model", required=True)
    parser.add_argument("--member", required=True)
    parser.add_argument("--exp", required=True,
                        help="as in the output file names, e.g. historical-ssp585")
    parser.add_argument("--gwl", type=float, default=2.0)
    parser.add_argument("--tas", nargs=2, required=True, metavar=("HIST", "SCEN"))
    parser.add_argument("--pr", nargs=2, required=True, metavar=("HIST", "SCEN"))
    args = parser.parse_args()
    run = Path(args.run)

    # ---- 1. exceedance year ---------------------------------------------
    tas = load("tas", *args.tas)
    annual = global_mean(tas).groupby("time.year").mean()
    anom = annual - annual.sel(year=slice(1850, 1900)).mean()
    anom = anom.sel(year=slice(2000, 2100))
    smooth = pd.Series(anom.values, index=anom.year.values).rolling(
        21, center=True).mean()
    above = smooth[smooth > args.gwl]
    if above.empty:
        raise SystemExit(f"{args.model} {args.member} does not reach {args.gwl} degC")
    my_year = int(above.index[0])

    csv = pd.read_csv(run / "work/calculate_gwl_exceedance_years/"
                      "gwl_exceedance_calculation/GWL_exceedance_years.csv")
    row = csv[(csv.Model == args.model) & (csv.Ens == args.member)
              & np.isclose(csv.GWL, args.gwl)]
    tool_year = int(row.Exceedance_Year.iloc[0]) if len(row) else None
    print(f"Exceedance year at {args.gwl} degC: mine {my_year}, ESMValTool {tool_year}"
          f"  -> {'OK' if my_year == tool_year else 'DIFFERENT'}")

    # ---- 2. July pr climatology in the window -----------------------------
    pr = load("pr", *args.pr) * 86400.0  # kg m-2 s-1 -> mm/day
    years = pr.time.dt.year
    win = pr.sel(time=(years >= my_year - 10) & (years <= my_year + 10))
    july_mine = win.sel(time=win.time.dt.month == 7).mean("time").compute()

    name = (f"{args.project}_{args.model}_{args.member}_{args.exp}"
            f"_pr_monclim_GWL{args.gwl:.1f}.nc")
    out = xr.open_dataset(run / "work/gwl_monthly_clim_pr/monthly_climatology" / name)
    july_tool = out.pr.sel(month_number=7)

    gm_mine = float(global_mean(july_mine))
    gm_tool = float(global_mean(july_tool))
    rel = abs(gm_mine - gm_tool) / gm_tool * 100
    print(f"July pr global mean: mine {gm_mine:.4f}, ESMValTool {gm_tool:.4f} mm/day "
          f"({rel:.3f}% difference)  -> {'OK' if rel < 0.5 else 'CHECK'}")
    if july_mine.shape == july_tool.shape:
        diff = float(np.nanmax(np.abs(july_mine.values - july_tool.values)))
        print(f"Same grid: largest grid-point difference {diff:.2e} mm/day")
    else:
        print(f"Raw data on a different grid {july_mine.shape} from the 1x1 output "
              f"{july_tool.shape}, so only global means are compared.")


if __name__ == "__main__":
    main()
