# How it works

This page explains each piece, so you can check it or change it.

```
./run.sh
  1. finds ESMValTool, writes a config folder for this run (data locations, output dir)
  2. esmvaltool run recipes/<recipe>.yml   (started from the repository root)
       a. finds the input files for every dataset in the recipe
       b. preprocessing (built-in ESMValCore functions, no code from this repo)
       c. diagnostic 1: diag_scripts/calculate_gwl_exceedance_years.py
            -> GWL_exceedance_years.csv
       d. diagnostic 2: diag_scripts/gwl_monthly_climatology.py
            -> monthly climatology NetCDF files + quick-look plots
```

## 1. Finding the data

ESMValTool fills the values of each dataset line in the recipe (`dataset`,
`exp`, `ensemble`, ...) into the `{...}` placeholders of `dirname_template`
and `filename_template` in the data config:

- `config/jasmin/data.yml`
- `config/jasmin-nemo/data.yml`
- your own `my_config/data.yml`

`exp: [historical, ssp585]` joins the two experiments into one 1850–2100 time
series. Where they overlap, ESMValTool keeps one copy of each time step.

For CMIP7, the recipe also gives `branding_suffix`, `region` and
`frequency`, which CMIP6 does not have. That is why CMIP6 and CMIP7 are in
separate variable groups. The two `*` in the CMIP7 folder template stand for
activity (`CMIP` / `ScenarioMIP`) and institute. Wildcards are used because
setting them in the recipe would split historical and scenario into two
separate runs.

To see what will be found: `python tools/list_members.py --help`.

## 2. Preprocessing (in the recipe)

| Variable group | Preprocessor | Steps |
|---|---|---|
| `tas_anomaly_cmip6/7` | `calculate_anomalies` | global mean → annual mean → anomaly against 1850–1900 → keep 2000–2100 |
| `pr_cmip6/7` | `monthly_future_1deg` | keep 2000–2100 → regrid to 1°×1° (area-weighted) |
| `pr_cmip6/7_baseline` | `monthly_baseline_1deg` | keep 1850–1900 → regrid to 1°×1° (area-weighted) |

The only differences from the original recipe (Swaminathan et al. 2022):

1. `annual_statistics` is removed from the `pr` preprocessor, so monthly
   values reach the diagnostic.
2. The regridding is area-weighted (conservative) instead of linear, which
   conserves rainfall totals.
3. A baseline (1850–1900) group is added, used for the change.

`keep_group_coordinates: true` is needed from ESMValCore 2.14 on; without it
the `year` coordinate that the exceedance script reads is dropped.

## 3. Diagnostic 1: exceedance years

`calculate_gwl_exceedance_years.py` is copied unchanged from ESMValTool.
For each member it takes the annual global-mean anomaly series (2000–2100) and
a 21-year centred running mean. For each GWL, the first year the running mean
is above the GWL is the exceedance year. Because the running mean needs 10
years on each side, the earliest possible year is 2010 and the latest 2090.

## 4. Diagnostic 2: monthly climatologies

`gwl_monthly_climatology.py`. ESMValTool gives it a `settings.yml` listing:
- the preprocessed files with their metadata
- the folder with the exceedance CSV
- the recipe options `window_size`, `gwls`, `pattern` and `quicklook_plots`

For each model and member:

1. **Pairing.** Groups whose name ends in `_baseline` hold 1850–1900. Each
   2000–2100 file is paired with the baseline file of the same project, model,
   member and experiment.
2. **Baseline.** All Januaries are averaged, then all Februaries, and so on
   (`iris aggregated_by month_number`). Result: 12 maps.
3. **For each GWL the member reaches.** The window is the exceedance year ± 10
   years (21 years). The same 12-month averaging is applied, then the change is
   GWL − baseline. Each file records the exceedance year and window in its
   attributes, and every window is checked to be complete.
4. **Multi-model statistics, for each project and GWL.**
   - Members are averaged within each model, so each model counts once.
   - Then the mean and standard deviation across models are taken (sample
     standard deviation; none if only one model).
   - The baseline mean uses only the models that reach that GWL.
5. **Quick-look plot.** Local summer minus winter rain is mapped (MJJAS − NDJFM
   north of the equator, NDJFM − MJJAS south of it) with the 2.5 mm/day contour.
   It is a sanity check only.

Precipitation is converted from kg m⁻² s⁻¹ to mm/day (× 86400).

## 5. Checks

- `tests/test_functions.py` runs the functions on made-up data where every
  answer is known by hand. For example, the value for July of year Y is
  Y + 0.07, so the July mean over 2033–2053 must be exactly 2043.07.
- `tests/independent_check.py` recomputes one member from the raw files with
  plain xarray/pandas: the exceedance year and the July climatology. When the
  raw data are on another grid, it compares global means. Conservative
  regridding keeps these (agreement found: within 0.002%).

## Known limitations

- The exceedance search starts in 2000, so a member already above a GWL by
  2010 gets 2010. With the current models this affects only CanESM5 at
  1.5 °C. To change it, start `extract_time` earlier in `calculate_anomalies`
  and `monthly_future_1deg`.
- Some CMIP7 models cannot be used yet; the reasons are at the top of the
  recipe.
