"""One-page summary figure: CMIP6 vs CMIP7 summer-minus-winter rain at a GWL.

  python tools/plot_summary_figure.py <run folder> 2.0 figure.png
"""
import sys

import cartopy.crs as ccrs
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr

RUN = sys.argv[1]
GWL = sys.argv[2] if len(sys.argv) > 2 else "2.0"
OUT = sys.argv[3]
W = f"{RUN}/work/gwl_monthly_clim_pr/monthly_climatology"
NH_S, NH_W = [5, 6, 7, 8, 9], [11, 12, 1, 2, 3]


def smw(pr):
    """Local summer minus winter (MJJAS-NDJFM north, reverse south)."""
    d = pr.sel(month_number=NH_S).mean("month_number") - pr.sel(month_number=NH_W).mean("month_number")
    return d * xr.where(d.lat >= 0, 1, -1)


fig, axes = plt.subplots(2, 3, figsize=(15, 6.2),
                         subplot_kw={"projection": ccrs.Robinson(central_longitude=150)})
for row, proj in enumerate(["CMIP6", "CMIP7"]):
    base = xr.open_dataset(f"{W}/{proj}_mm_mean_monclim_baseline_GWL{GWL}.nc")
    gwl = xr.open_dataset(f"{W}/{proj}_mm_mean_monclim_GWL{GWL}.nc")
    n = gwl.pr.attrs.get("n_models", "?")
    models = gwl.pr.attrs.get("models", "")
    b, g = smw(base.pr), smw(gwl.pr)
    panels = [(b, "1850–1900", "Blues", np.arange(0, 15, 1), "max"),
              (g, f"{GWL} °C warming", "Blues", np.arange(0, 15, 1), "max"),
              (g - b, f"Change ({GWL} °C minus 1850–1900)", "BrBG", np.arange(-2.5, 2.75, 0.5), "both")]
    for col, (f, title, cmap, lev, ext) in enumerate(panels):
        ax = axes[row, col]
        m = ax.contourf(f.lon, f.lat, f, levels=lev, cmap=cmap, extend=ext, transform=ccrs.PlateCarree())
        if col in (0, 2):
            ax.contour(b.lon, b.lat, b, levels=[2.5], colors="k", linewidths=0.8, linestyles="--", transform=ccrs.PlateCarree())
        if col in (1, 2):
            ax.contour(g.lon, g.lat, g, levels=[2.5], colors="k", linewidths=0.9, transform=ccrs.PlateCarree())
        ax.coastlines(linewidth=0.4, color="0.4")
        ax.set_title(f"{proj}: {title}", fontsize=10)
        if col == 0:
            ax.text(-0.03, 0.5, f"{proj}\n({n} models)", transform=ax.transAxes, rotation=90,
                    ha="right", va="center", fontsize=10)
        if row == 1:
            fig.colorbar(m, ax=axes[:, col], orientation="horizontal", shrink=0.7, pad=0.04,
                         label="mm day$^{-1}$")
    print(proj, n, models)
# Say whether this run used one member per model or several.
win = pd.read_csv(f"{W}/gwl_windows_used.csv")
win = win[win.GWL.round(1) == float(GWL)]
n_mem = win.groupby("Project").size().to_dict()
members = ("r1 member" if win.groupby(["Project", "Model"]).size().max() == 1
           else "all members, averaged per model ("
           + ", ".join(f"{p}: {k}" for p, k in n_mem.items()) + " members)")
fig.suptitle("Local summer minus winter precipitation (MJJAS–NDJFM in NH, NDJFM–MJJAS in SH), multi-model mean\n"
             "Black contour: 2.5 mm/day monsoon threshold (dashed: 1850–1900, solid: warming level). "
             f"CMIP6: historical+ssp585; CMIP7: historical+scen7-h; {members}; 21-yr window", fontsize=10)
fig.savefig(OUT, dpi=130, bbox_inches="tight")
print(OUT)
