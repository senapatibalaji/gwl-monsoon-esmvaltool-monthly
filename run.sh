#!/bin/bash
# One command to run the workflow, on JASMIN or on any other machine.
#
#   ./run.sh --test                          quick test (2 members, 2.0 degC)
#   ./run.sh                                 full recipe
#   ./run.sh --config my_config --test       non-JASMIN: your own data config
#   ./run.sh --help                          all options
#
# Output goes to a new timestamped folder in the output directory; nothing
# existing is overwritten or deleted.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JASMIN_ESMVALTOOL=/apps/jasmin/community/esmvaltool/ESMValTool/.pixi/envs/default/bin
MIN_VERSION=2.14

usage() {
  cat <<EOF
Usage: ./run.sh [options]

Data (choose one; on JASMIN '--jasmin' is the default):
  --jasmin            CEDA archive on JASMIN (/badc/cmip6, /badc/cmip7)
  --jasmin-nemo       CMIP6 from /badc, CMIP7 from the 1-degree copies in the
                      'nemo' group workspace (gws_nemo members only)
  --config DIR        your own folder with data*.yml files
                      (start from config/local/data.yml.example)

What to run:
  --test              run recipes/recipe_test.yml (a few minutes)
  --recipe FILE       run another recipe
                      (default: recipes/recipe_gwl_monthly_climatology.yml)

Settings:
  --output DIR        where results go (default: ./output). The full recipe
                      needs ~40 GB of temporary space while running.
  --max-tasks N       tasks to run in parallel (default: 4; 1 in Slurm jobs
                      with 1 CPU is fine)
  --keep-preproc      keep the preprocessed files (deleted by default)
  -h, --help          show this help
EOF
}

die() { echo "ERROR: $*" >&2; exit 1; }

on_jasmin() { [[ -d /badc/cmip6/data && -d /apps/jasmin ]]; }

DATA_MODE=""
CONFIG_SRC=""
RECIPE="recipes/recipe_gwl_monthly_climatology.yml"
OUTPUT="$REPO/output"
MAX_TASKS=4
REMOVE_PREPROC=true

while [[ $# -gt 0 ]]; do
  case "$1" in
    --jasmin) DATA_MODE=jasmin ;;
    --jasmin-nemo) DATA_MODE=jasmin-nemo ;;
    --config) [[ $# -ge 2 ]] || die "--config needs a folder"; DATA_MODE=custom; CONFIG_SRC="$2"; shift ;;
    --test) RECIPE="recipes/recipe_test.yml" ;;
    --recipe) [[ $# -ge 2 ]] || die "--recipe needs a file"; RECIPE="$2"; shift ;;
    --output) [[ $# -ge 2 ]] || die "--output needs a folder"; OUTPUT="$2"; shift ;;
    --max-tasks) [[ $# -ge 2 ]] || die "--max-tasks needs a number"; MAX_TASKS="$2"; shift ;;
    --keep-preproc) REMOVE_PREPROC=false ;;
    -h|--help) usage; exit 0 ;;
    *) usage; die "unknown option: $1" ;;
  esac
  shift
done

# ---- 1. Data configuration ------------------------------------------------
if [[ -z "$DATA_MODE" ]]; then
  if on_jasmin; then
    DATA_MODE=jasmin
  else
    die "not on JASMIN, so tell me where the data are:
       mkdir my_config && cp config/local/data.yml.example my_config/data.yml
       (edit the rootpath lines), then: ./run.sh --config my_config --test"
  fi
fi
case "$DATA_MODE" in
  jasmin|jasmin-nemo)
    on_jasmin || die "--$DATA_MODE only works on JASMIN (no /badc here)." ;;
  custom)
    [[ -d "$CONFIG_SRC" ]] || die "config folder not found: $CONFIG_SRC"
    CONFIG_SRC="$(cd "$CONFIG_SRC" && pwd)"
    ls "$CONFIG_SRC"/*.yml >/dev/null 2>&1 \
      || die "no .yml files in $CONFIG_SRC (copy config/local/data.yml.example to $CONFIG_SRC/data.yml)" ;;
esac

# ---- 2. Find ESMValTool -----------------------------------------------------
if ! command -v esmvaltool >/dev/null 2>&1; then
  if on_jasmin && [[ -x "$JASMIN_ESMVALTOOL/esmvaltool" ]]; then
    export PATH="$JASMIN_ESMVALTOOL:$PATH"
  else
    die "esmvaltool not found. Install it with:
       mamba env create -f environment.yml && conda activate gwl-monsoon"
  fi
fi
CORE_VERSION="$(esmvaltool version 2>/dev/null | sed -n 's/^ESMValCore: *//p' | head -1)"
[[ -n "$CORE_VERSION" ]] || die "could not read the ESMValCore version from 'esmvaltool version'"
lowest="$(printf '%s\n%s\n' "$MIN_VERSION" "$CORE_VERSION" | sort -V | head -1)"
[[ "$lowest" == "$MIN_VERSION" ]] \
  || die "ESMValCore $CORE_VERSION found, but >= $MIN_VERSION is needed (CMIP7 support)."

# ---- 3. Build the config folder for this run ------------------------------
cd "$REPO"
[[ -f "$RECIPE" ]] || die "recipe not found: $RECIPE"
mkdir -p "$OUTPUT"
OUTPUT="$(cd "$OUTPUT" && pwd)"
STAMP="$(date +%Y%m%d_%H%M%S)"
CFG="$OUTPUT/.run_config/$STAMP"
mkdir -p "$CFG"
case "$DATA_MODE" in
  jasmin) cp config/jasmin/data.yml "$CFG/data-jasmin.yml" ;;
  jasmin-nemo) cp config/jasmin-nemo/data.yml "$CFG/data-jasmin-nemo.yml" ;;
  custom) cp "$CONFIG_SRC"/*.yml "$CFG/" ;;
esac
# 'complete': search every data source. This is needed when historical and
# scenario files sit in different data sources. With an ESGF download source,
# use 'quick' so ESGF is only asked for files that are not found locally.
SEARCH=complete
if grep -qs "ESGFDataSource" "$CFG"/*.yml; then SEARCH=quick; fi
cat > "$CFG/settings.yml" <<EOF
# Written by run.sh
output_dir: $OUTPUT
search_data: $SEARCH
max_parallel_tasks: $MAX_TASKS
remove_preproc_dir: $REMOVE_PREPROC
EOF

echo "ESMValCore $CORE_VERSION  ($(command -v esmvaltool))"
echo "Recipe:  $RECIPE"
echo "Data:    $DATA_MODE  (config: $CFG)"
echo "Output:  $OUTPUT"
echo

# ---- 4. Run (from the repository root, so the recipe's script paths work) --
# Datasets that are not available in the chosen data source are skipped with
# a warning instead of stopping the run.
exec esmvaltool run --config_dir="$CFG" --skip_nonexistent=True "$RECIPE"
