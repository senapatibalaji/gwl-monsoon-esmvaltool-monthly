"""Monthly climatology of a variable at Global Warming Levels (GWLs).

Option (b) for the CMIP6/CMIP7 global-monsoon-at-GWLs study.

Based on ``gwls/plot_gwl_exceedance_mm_stats.py`` by R. Swaminathan. That
script averages *all* months in the GWL window into one annual-mean map. Here
the months are averaged separately (all Januaries, all Februaries, ...), which
keeps the seasonal cycle needed for monsoon diagnostics.

For every model/member and every GWL it reached, this writes:

* the monthly climatology (12 maps) in the ``window_size``-year window centred
  on the GWL exceedance year (from ``calculate_gwl_exceedance_years.py``),
* the monthly climatology over the baseline period (variable group
  ``<var>_baseline``, e.g. 1850-1900),
* the change: GWL minus baseline.

It also writes, for each project and GWL, the multi-model mean and standard
deviation. Ensemble members are averaged first, so each model counts once.
Precipitation is converted to mm/day.
"""

import ast
import logging
import os
from pathlib import Path

import cartopy.crs as ccrs
import iris
import iris.coord_categorisation
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from esmvalcore.preprocessor import extract_time

from esmvaltool.diag_scripts.shared import (
    ProvenanceLogger,
    group_metadata,
    io,
    run_diagnostic,
)

logger = logging.getLogger(Path(__file__).stem)

# Northern-hemisphere summer / winter months; swapped south of the equator.
NH_SUMMER = [5, 6, 7, 8, 9]  # MJJAS
NH_WINTER = [11, 12, 1, 2, 3]  # NDJFM


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------
def exp_to_str(exp):
    """Make 'exp' comparable whether it is a list, a str(list) or a str."""
    if isinstance(exp, (list, tuple)):
        return "-".join(str(e) for e in exp)
    exp = str(exp)
    if exp.startswith("["):
        return "-".join(ast.literal_eval(exp))
    return exp


def gwl_label(gwl):
    """Return e.g. 'GWL2.0'."""
    return f"GWL{float(gwl):.1f}"


def log_provenance(cfg, filename, caption, ancestors, plot_type=None):
    """Write a provenance record."""
    record = {
        "caption": caption,
        "ancestors": ancestors,
        "authors": ["swaminathan_ranjini"],
        "references": ["swaminathan22jclim"],
        "projects": ["ukesm"],
        "domains": ["global"],
    }
    if plot_type:
        record["plot_types"] = [plot_type]
    with ProvenanceLogger(cfg) as provenance_logger:
        provenance_logger.log(filename, record)


def load_cube(filename):
    """Load a preprocessed cube; precipitation is converted to mm/day."""
    cube = iris.load_cube(filename)
    if cube.var_name == "pr":
        cube.convert_units("kg m-2 day-1")
        cube.units = "mm day-1"
    return cube


# --------------------------------------------------------------------------
# Core calculation
# --------------------------------------------------------------------------
def monthly_climatology(cube):
    """Average each calendar month over the whole cube -> (12, lat, lon).

    The result has a single dimension coordinate ``month_number`` (1..12)
    and no time coordinate, so cubes from different models/periods can be
    compared or combined directly.
    """
    if not cube.coords("month_number"):
        iris.coord_categorisation.add_month_number(cube, "time")
    clim = cube.aggregated_by("month_number", iris.analysis.MEAN)

    # Keep only the month coordinate on the time axis, sorted 1..12.
    time_dim = clim.coord_dims("time")[0]
    for coord in clim.coords(dimensions=time_dim):
        if coord.name() != "month_number":
            clim.remove_coord(coord)
    iris.util.promote_aux_coord_to_dim_coord(clim, "month_number")
    order = np.argsort(clim.coord("month_number").points)
    clim = clim[order]
    if clim.shape[0] != 12:
        raise ValueError(f"Expected 12 months, got {clim.shape[0]}")
    for attr in ("history", "creation_date", "tracking_id"):
        clim.attributes.pop(attr, None)
    return clim


def year_range(cube):
    """Sorted list of distinct years in a cube's time coordinate."""
    return sorted({cell.point.year for cell in cube.coord("time").cells()})


def window_years(exceedance_year, window_size):
    """Start/end year of the window centred on the exceedance year."""
    half = (window_size - 1) // 2
    return int(exceedance_year) - half, int(exceedance_year) + half


def gwl_monthly_climatology(cube, exceedance_year, window_size):
    """Monthly climatology in the GWL window; also returns window info."""
    start_year, end_year = window_years(exceedance_year, window_size)
    window = extract_time(cube, start_year, 1, 1, end_year, 12, 31)
    n_years = len(year_range(window))
    if n_years < window_size:
        logger.warning(
            "Only %d of %d years available in window %d-%d",
            n_years, window_size, start_year, end_year,
        )
    return monthly_climatology(window), start_year, end_year, n_years


def stack_mean_std(cubes):
    """Mean and standard deviation across cubes that share one grid."""
    data = np.ma.stack([c.data for c in cubes])
    mean = cubes[0].copy(data=data.mean(axis=0))
    std = cubes[0].copy(data=data.std(axis=0, ddof=1)) if len(cubes) > 1 \
        else None
    for cube in (mean, std):
        if cube is None:
            continue
        for key in ("dataset", "ensemble", "exceedance_year",
                    "window_start_year", "window_end_year", "n_window_years",
                    "source_file"):
            cube.attributes.pop(key, None)
    return mean, std


def summer_minus_winter(clim):
    """Local summer minus winter rain (MJJAS-NDJFM in NH, reverse in SH)."""
    months = clim.coord("month_number").points
    summer = clim[np.isin(months, NH_SUMMER)].collapsed(
        "month_number", iris.analysis.MEAN)
    winter = clim[np.isin(months, NH_WINTER)].collapsed(
        "month_number", iris.analysis.MEAN)
    diff = summer - winter
    lat = diff.coord("latitude").points
    sign = np.where(lat >= 0, 1.0, -1.0)
    lat_dim = diff.coord_dims("latitude")[0]
    shape = [1] * diff.ndim
    shape[lat_dim] = len(lat)
    diff.data = diff.data * sign.reshape(shape)
    return diff


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
def save(cube, cfg, name, caption, ancestors):
    """Save a cube to the work directory with provenance."""
    path = os.path.join(cfg["work_dir"], name + ".nc")
    iris.save(cube, path)
    log_provenance(cfg, path, caption, ancestors)
    return path


def quicklook_plot(cfg, project, gwl, base_mean, gwl_mean, n_models,
                   ancestors):
    """Three maps: summer-minus-winter rain at baseline and GWL, and change.

    The thick contour is 2.5 mm/day (the monsoon-domain threshold). This is
    a sanity check only; the monsoon analysis itself is done on the files.
    """
    base = summer_minus_winter(base_mean)
    fut = summer_minus_winter(gwl_mean)
    change = fut - base
    lon = base.coord("longitude").points
    lat = base.coord("latitude").points

    fig, axes = plt.subplots(
        3, 1, figsize=(8, 11),
        subplot_kw={"projection": ccrs.Robinson(central_longitude=150)},
    )
    panels = [
        (base, "Baseline", "YlGnBu", np.arange(0, 16, 1), "max"),
        (fut, gwl_label(gwl), "YlGnBu", np.arange(0, 16, 1), "max"),
        (change, f"{gwl_label(gwl)} minus baseline", "BrBG",
         np.arange(-3, 3.25, 0.5), "both"),
    ]
    for ax, (cube, title, cmap, levels, extend) in zip(axes, panels):
        mesh = ax.contourf(lon, lat, cube.data, levels=levels, cmap=cmap,
                           extend=extend, transform=ccrs.PlateCarree())
        for field, style in ((base, "--"), (fut, "-")):
            if title.startswith("Baseline") and style == "-":
                continue
            if title == gwl_label(gwl) and style == "--":
                continue
            ax.contour(lon, lat, field.data, levels=[2.5], colors="k",
                       linewidths=1.0, linestyles=style,
                       transform=ccrs.PlateCarree())
        ax.coastlines(linewidth=0.5)
        ax.set_title(title)
        fig.colorbar(mesh, ax=ax, orientation="vertical", shrink=0.8,
                     label="mm day$^{-1}$")
    fig.suptitle(
        f"{project}: local summer minus winter precipitation "
        f"(multi-model mean, {n_models} models)\n"
        "black contour = 2.5 mm/day (dashed: baseline, solid: GWL)",
        fontsize=10,
    )
    name = f"{project}_quicklook_summer_minus_winter_{gwl_label(gwl)}"
    path = os.path.join(cfg["plot_dir"], name + "." + cfg["output_file_type"])
    fig.savefig(path, bbox_inches="tight", dpi=120)
    plt.close(fig)
    log_provenance(
        cfg, path,
        f"{project} multi-model mean local summer minus winter "
        f"precipitation at baseline and {gwl_label(gwl)}",
        ancestors, plot_type="geo",
    )


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main(cfg):
    """Compute monthly climatologies at GWLs."""
    window_size = int(cfg["window_size"])
    gwls = [float(g) for g in cfg["gwls"]]
    gwl_file = io.get_ancestor_file(cfg, cfg["pattern"])
    gwl_df = pd.read_csv(gwl_file)
    gwl_df["Exp"] = gwl_df["Exp"].map(exp_to_str)
    gwl_df["GWL"] = gwl_df["GWL"].astype(float)
    logger.info("GWL exceedance years from %s", gwl_file)

    # Variable groups ending in '_baseline' hold the baseline period; every
    # other group holds the future period. They are paired per dataset.
    input_data = list(cfg["input_data"].values())

    def is_baseline(meta):
        return meta["variable_group"].endswith("_baseline")

    def key(meta):
        return (meta["project"], meta["dataset"], meta["ensemble"],
                exp_to_str(meta["exp"]), meta["short_name"])

    baseline_meta = {key(d): d for d in input_data if is_baseline(d)}
    if not baseline_meta:
        raise ValueError("Need at least one '<group>_baseline' variable group")

    summary = []
    # per (project, gwl) -> {dataset: [member cubes]}
    collected = {}
    short_names = set()

    for meta in input_data:
        if is_baseline(meta):
            continue
        short_names.add(meta["short_name"])
        project, dataset, ensemble, exp, _ = key(meta)
        tag = f"{project}_{dataset}_{ensemble}_{exp}"
        if key(meta) not in baseline_meta:
            logger.warning("No baseline data for %s, skipping", tag)
            continue
        rows = gwl_df[(gwl_df["Project"] == project)
                      & (gwl_df["Model"] == dataset)
                      & (gwl_df["Ens"] == ensemble)
                      & (gwl_df["Exp"] == exp)]
        if rows.empty:
            logger.info("%s reaches none of the GWLs", tag)
            continue

        base_meta = baseline_meta[key(meta)]
        base_cube = load_cube(base_meta["filename"])
        base_years = year_range(base_cube)
        base_start, base_end = base_years[0], base_years[-1]
        base_clim = monthly_climatology(base_cube)
        cube = load_cube(meta["filename"])
        short_name = meta["short_name"]
        base_clim.attributes.update({
            "baseline_period": f"{base_start}-{base_end}",
            "dataset": dataset, "ensemble": ensemble,
        })
        base_name = f"{tag}_{short_name}_monclim_baseline"
        base_path = save(
            base_clim, cfg, base_name,
            f"{short_name} monthly climatology {base_start}-{base_end}, "
            f"{dataset} {ensemble}",
            [base_meta["filename"]],
        )

        for gwl in gwls:
            match = rows[np.isclose(rows["GWL"], gwl)]
            if match.empty:
                continue
            year = int(match["Exceedance_Year"].values[0])
            clim, start, end, n_years = gwl_monthly_climatology(
                cube, year, window_size)
            clim.attributes.update({
                "gwl_degC": gwl,
                "exceedance_year": year,
                "window_start_year": start,
                "window_end_year": end,
                "n_window_years": n_years,
                "dataset": dataset, "ensemble": ensemble,
            })
            change = clim - base_clim
            change.attributes.update(clim.attributes)
            change.attributes["baseline_period"] = f"{base_start}-{base_end}"
            change.var_name = short_name
            label = gwl_label(gwl)
            gwl_path = save(
                clim, cfg, f"{tag}_{short_name}_monclim_{label}",
                f"{short_name} monthly climatology at {label} "
                f"({start}-{end}), {dataset} {ensemble}",
                [meta["filename"], gwl_file],
            )
            save(
                change, cfg, f"{tag}_{short_name}_monclim_change_{label}",
                f"{short_name} monthly climatology change, {label} minus "
                f"{base_start}-{base_end}, {dataset} {ensemble}",
                [gwl_path, base_path],
            )
            collected.setdefault((project, gwl), {}).setdefault(
                dataset, []).append((clim, base_clim))
            summary.append({
                "Project": project, "Model": dataset, "Ens": ensemble,
                "Exp": exp, "GWL": gwl, "Exceedance_Year": year,
                "Window_Start": start, "Window_End": end,
                "N_Window_Years": n_years,
                "Baseline": f"{base_start}-{base_end}",
            })

    if not summary:
        logger.warning("No model reached any GWL; nothing written")
        return
    summary_df = pd.DataFrame(summary)
    summary_path = os.path.join(cfg["work_dir"], "gwl_windows_used.csv")
    summary_df.to_csv(summary_path, index=False)
    log_provenance(cfg, summary_path,
                   "Models, members and windows used per GWL", [gwl_file])

    # Multi-model statistics, one model = one vote.
    for (project, gwl), per_model in sorted(collected.items()):
        label = gwl_label(gwl)
        model_gwl, model_base = [], []
        for members in per_model.values():
            gwl_mean, _ = stack_mean_std([m[0] for m in members])
            base_mean, _ = stack_mean_std([m[1] for m in members])
            model_gwl.append(gwl_mean)
            model_base.append(base_mean)
        n_models = len(model_gwl)
        mm_gwl, sd_gwl = stack_mean_std(model_gwl)
        mm_base, sd_base = stack_mean_std(model_base)
        # Cube subtraction drops the variable name (it became 'unknown' in
        # the files), so copy the metadata back from the GWL cube.
        model_change = []
        for g, b in zip(model_gwl, model_base):
            diff = g - b
            diff.metadata = g.metadata
            diff.data = diff.data.astype(g.dtype)
            model_change.append(diff)
        mm_change, sd_change = stack_mean_std(model_change)
        for cube in (mm_gwl, sd_gwl, mm_base, sd_base, mm_change, sd_change):
            if cube is not None:
                cube.attributes["models"] = ", ".join(sorted(per_model))
                cube.attributes["n_models"] = n_models
                cube.attributes["gwl_degC"] = gwl
        caption = (f"{project} multi-model %s of monthly climatology "
                   f"%s at {label} ({n_models} models)")
        anc = [summary_path]
        save(mm_gwl, cfg, f"{project}_mm_mean_monclim_{label}",
             caption % ("mean", ""), anc)
        save(mm_base, cfg, f"{project}_mm_mean_monclim_baseline_{label}",
             caption % ("mean", "(baseline, same models)"), anc)
        save(mm_change, cfg, f"{project}_mm_mean_monclim_change_{label}",
             caption % ("mean", "change"), anc)
        if sd_gwl is not None:
            save(sd_gwl, cfg, f"{project}_mm_stdev_monclim_{label}",
                 caption % ("std. dev.", ""), anc)
            save(sd_change, cfg, f"{project}_mm_stdev_monclim_change_{label}",
                 caption % ("std. dev.", "change"), anc)
        if cfg.get("quicklook_plots", True) and short_names == {"pr"}:
            quicklook_plot(cfg, project, gwl, mm_base, mm_gwl, n_models, anc)
        logger.info("%s %s: %d models", project, label, n_models)


if __name__ == "__main__":
    with run_diagnostic() as config:
        main(config)
