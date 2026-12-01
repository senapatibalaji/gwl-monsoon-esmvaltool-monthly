# gwl-monsoon-esmvaltool-monthly

Monthly precipitation climatologies at **Global Warming Levels (GWLs)** for
**CMIP6 and CMIP7** models, made with [ESMValTool](https://esmvaltool.org).
They are the input for global monsoon analysis: monsoon domain and rainfall
from local summer minus winter precipitation (> 2.5 mm/day).

For every model, every ensemble member and each GWL (1.5, 2, 3, 4 °C) it gives
12 monthly maps (January–December) of precipitation:

- **at the GWL**: averaged over the 21 years centred on the year the member
  first reaches that warming
- **for 1850–1900**, the baseline
- **the change**, GWL minus baseline
- the **multi-model mean and spread** for CMIP6 and for CMIP7, with each model
  counted once (members are averaged first)

All on a common 1°×1° grid, in mm/day.

It extends Ranjini Swaminathan's ESMValTool GWL recipe
(`recipe_calculate_gwl_exceedance_stats.yml`, Swaminathan et al. 2022), which
gives annual means only, to monthly climatologies.

---

## Quick start on JASMIN

Everything needed is already on JASMIN: ESMValTool, and CMIP6/CMIP7 data in
the CEDA archive.

```bash
git clone https://github.com/senapatibalaji/gwl-monsoon-esmvaltool-monthly.git
cd gwl-monsoon-esmvaltool-monthly

./run.sh --test                     # 2 members, 2 °C only: a few minutes
```

Full run (all models and members). Use a group workspace or scratch for the
output, because about 40 GB of temporary space is needed while it runs:

```bash
sbatch --account=<your_account> slurm/run_jasmin.slurm --output /gws/<your_gws>/gwl_output
```

The output folder is printed at the end; see [Output](#output).

> **CMIP7 on JASMIN.** CEDA's `/badc/cmip7` currently holds only some CMIP7
> models (e.g. UKCM2a-0-HH). Models in the recipe that are not there are
> skipped with a warning, and are included automatically once CEDA has them.
> Members of the `nemo` group workspace can use `--jasmin-nemo` instead. It
> reads CMIP7 from 1° copies kept there, which include ACCESS-ESM1-6,
> CanESM6-0-MR, KACE-2-0-G and UKCM2a-0-HH.

---

## Quick start on any other machine

**1. Install ESMValTool** (once). This needs [conda/mamba](https://conda-forge.org/download/).

```bash
git clone https://github.com/senapatibalaji/gwl-monsoon-esmvaltool-monthly.git
cd gwl-monsoon-esmvaltool-monthly
mamba env create -f environment.yml      # or: conda env create -f environment.yml
conda activate gwl-monsoon
python tests/test_functions.py           # should end with "All tests passed"
```

**2. Get the data.** You need monthly `pr` and `tas`, historical + scenario,
in the standard CMIP folder structure, as produced by most ESGF download tools:

| | Scenario | Variables |
|---|---|---|
| CMIP6 | `ssp585` | `Amon/pr`, `Amon/tas` |
| CMIP7 | `scen7-h` | `pr` `tavg-u-hxy-u`, `tas` `tavg-h2m-hxy-u` (`glb`, `mon`) |

- **CMIP6:** ESMValTool can download the CMIP6 files itself. Copy
  `config/local/esgf-cmip6.yml.example` into your config folder (step 3).
- **CMIP7:** ESMValTool cannot download CMIP7 yet. Download it yourself from
  ESGF (e.g. with [esgpull](https://esgf.github.io/esgf-download/)).

**3. Tell the workflow where the data are:**

```bash
mkdir my_config
cp config/local/data.yml.example my_config/data.yml
# edit the two 'rootpath' lines in my_config/data.yml
```

**4. Run:**

```bash
./run.sh --config my_config --test       # quick test
./run.sh --config my_config              # full recipe
```

Datasets that are not in your data folder are skipped with a warning, so you
can run with a subset of models.

---

## `run.sh` options

```
./run.sh --help
  --jasmin | --jasmin-nemo | --config DIR    where the data are (JASMIN is auto-detected)
  --test | --recipe FILE                      what to run
  --output DIR                                where results go (default ./output)
  --max-tasks N                               parallel tasks (default 4)
  --keep-preproc                              keep preprocessed files
```

`run.sh` finds ESMValTool (your active environment, or JASMIN's central
install), checks the version (ESMValCore ≥ 2.14 is needed for CMIP7), writes a
small config folder for the run, and starts `esmvaltool run` from the
repository root. Every run makes a new timestamped folder; nothing is
overwritten.

---

## Output

In `<output>/recipe_gwl_monthly_climatology_<date>/`:

| Path | Contents |
|---|---|
| `work/calculate_gwl_exceedance_years/gwl_exceedance_calculation/GWL_exceedance_years.csv` | Exceedance year for each model, member and GWL |
| `work/gwl_monthly_clim_pr/monthly_climatology/` | The NetCDF files below, and `gwl_windows_used.csv` (the window actually used) |
| `plots/gwl_monthly_clim_pr/monthly_climatology/` | Quick-look maps of summer minus winter rain |
| `index.html` | ESMValTool's summary page with provenance |

NetCDF files, each `pr(month_number=12, lat=180, lon=360)` in mm/day:

```
<PROJECT>_<model>_<member>_<exp>_pr_monclim_baseline.nc          1850-1900
<PROJECT>_<model>_<member>_<exp>_pr_monclim_GWL<x>.nc            at GWL x
<PROJECT>_<model>_<member>_<exp>_pr_monclim_change_GWL<x>.nc     GWL x minus 1850-1900
<PROJECT>_mm_mean_monclim_GWL<x>.nc / _baseline_GWL<x>.nc / _change_GWL<x>.nc
<PROJECT>_mm_stdev_monclim_GWL<x>.nc / _change_GWL<x>.nc
```

The file attributes give the exceedance year, the window, and (for
multi-model files) the models used.

```python
import xarray as xr
ds = xr.open_dataset("CMIP7_mm_mean_monclim_GWL2.0.nc")
july = ds.pr.sel(month_number=7)
```

A one-page CMIP6 vs CMIP7 figure:
`python tools/plot_summary_figure.py <run folder> 2.0 summary.png`

---

## Method

1. **Exceedance year** (Ranjini Swaminathan's script, unchanged). Take the
   global-mean annual `tas` anomaly relative to 1850–1900 and its 21-year
   centred running mean. The first year the mean is above the GWL, searched
   over 2000–2100, is the exceedance year. It is computed for each member
   separately.
2. **Monthly climatology at the GWL.** Monthly `pr` is regridded to 1°×1°
   (area-weighted, conservative). Each calendar month is then averaged over
   the exceedance year ± 10 years.
3. **Baseline and change.** The same monthly climatology for 1850–1900, and
   GWL minus baseline.
4. **Multi-model statistics.** For each project and GWL, using only the models
   that reach that GWL. Members are averaged within each model first, so each
   model counts once.

Models and members are listed at the top of
[`recipes/recipe_gwl_monthly_climatology.yml`](recipes/recipe_gwl_monthly_climatology.yml),
with the reasons some CMIP7 models are left out. Step-by-step details:
[`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md).

**Known limitation (from the original method).** Because the search starts in
2000, the earliest possible exceedance year is 2010. A member already above a
GWL by 2010 gets 2010 as its year. With the current models this affects only
CanESM5 at 1.5 °C (14 of its 20 members).

---

## Adding models or members

```bash
python tools/list_members.py --jasmin --project CMIP7                # what is available?
python tools/list_members.py --config my_config --project CMIP6 --models MPI-ESM1-2-LR
```

The tool prints recipe lines for every member that has historical **and**
scenario data for both `pr` and `tas`, plus what is missing for the rest. Paste
the lines into `CMIP6_DATASETS` or `CMIP7_DATASETS` in the recipe and rerun.
A full rerun recomputes all models; it is needed anyway, because the
multi-model mean changes.

---

## Checks

| Check | Command |
|---|---|
| Diagnostic functions on made-up data with known answers | `python tests/test_functions.py` |
| One member recomputed from the raw files without ESMValTool | `python tests/independent_check.py --help` |

---

## Repository contents

```
run.sh                         the one command to run everything
recipes/                       full recipe and quick test recipe
diag_scripts/                  gwl_monthly_climatology.py (new),
                               calculate_gwl_exceedance_years.py (from ESMValTool, credited)
config/jasmin/                 data locations on JASMIN (CEDA archive)
config/jasmin-nemo/            optional: CMIP7 from the nemo group workspace (its members only)
config/local/                  examples for any other machine
slurm/run_jasmin.slurm         batch job for JASMIN
tools/                         list_members.py, plot_summary_figure.py
tests/                         test_functions.py, independent_check.py
docs/HOW_IT_WORKS.md           how the recipe and diagnostic work
environment.yml                conda environment (ESMValTool >= 2.14)
```

Tested with ESMValCore/ESMValTool 2.14 (JASMIN) and 2.15 (conda-forge).

---

## Credits and citation

- Workflow: Balaji Senapati, for the global monsoon at GWLs study with
  Chris Brierley and An Liu.
- GWL exceedance method and original recipe: Ranjini Swaminathan.
  `diag_scripts/calculate_gwl_exceedance_years.py` is copied from ESMValTool
  unchanged.

If you use this, please cite:

- Swaminathan, R., et al. (2022). The Physical Climate at Global Warming
  Thresholds as Seen in the U.K. Earth System Model. *J. Climate*, 35(1),
  29–48. https://doi.org/10.1175/JCLI-D-21-0234.1
- ESMValTool (see https://esmvaltool.org/references/), and the CMIP6/CMIP7
  datasets you use. ESMValTool writes the citations for each run next to the
  output files (`*_citation.bibtex`, `*_data_citation_info.txt`).
- This repository: see [`CITATION.cff`](CITATION.cff).

Licensed under the Apache License 2.0 (see [`LICENSE`](LICENSE)), the same as
ESMValTool.
