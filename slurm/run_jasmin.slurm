#!/bin/bash
# Run the workflow as a batch job on JASMIN (LOTUS2).
#
# Submit FROM THE REPOSITORY ROOT, with your own Slurm account. Anything after
# the script name is passed to run.sh:
#
#   sbatch --account=<your_account> slurm/run_jasmin.slurm --output /gws/.../output
#   sbatch --account=<your_account> slurm/run_jasmin.slurm --test
#
# Your accounts: sacctmgr -nP show assoc user=$USER format=account
# The full recipe (82 members) took about 45-75 min on 1 CPU.
#
#SBATCH --job-name=gwl_monclim
#SBATCH --partition=standard
#SBATCH --qos=standard
#SBATCH --time=24:00:00
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1          # the 'standard' QoS allows 1 CPU per job
#SBATCH --mem=64G
#SBATCH --output=slurm_gwl_monclim_%j.log

set -euo pipefail
cd "${SLURM_SUBMIT_DIR:?submit this script with sbatch}"
[[ -x ./run.sh ]] || { echo "Submit from the repository root (where run.sh is)." >&2; exit 1; }
echo "Host: $(hostname)  Start: $(date)"
# With 1 CPU, run 2 tasks at a time (one reads files while the other computes).
./run.sh --max-tasks 2 "$@"
echo "End: $(date)"
