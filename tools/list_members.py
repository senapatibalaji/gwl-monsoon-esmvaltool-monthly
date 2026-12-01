"""List which members can be used: historical AND scenario, for pr AND tas.

Uses the same data configuration as the run, so it shows exactly what
ESMValTool will find. Useful before adding models or members to the recipe.

  python tools/list_members.py --jasmin --project CMIP7 --models UKCM2a-0-HH UKESM1-3-LL
  python tools/list_members.py --config my_config --project CMIP6 --models MIROC6
  python tools/list_members.py --jasmin --project CMIP7          # all CMIP7 models found

The printed 'ensemble' lines can be pasted into the recipe's dataset lists.
"""
import argparse
import re
import sys
from pathlib import Path

from esmvalcore.config import CFG
from esmvalcore.dataset import Dataset

REPO = Path(__file__).resolve().parents[1]

FACETS = {
    "CMIP6": {
        "scenario": "ssp585", "grid": "*",
        "vars": {"pr": {"mip": "Amon"}, "tas": {"mip": "Amon"}},
    },
    "CMIP7": {
        "scenario": "scen7-h", "grid": "*",
        "vars": {
            "pr": {"mip": "atmos", "branding_suffix": "tavg-u-hxy-u",
                   "region": "glb", "frequency": "mon"},
            "tas": {"mip": "atmos", "branding_suffix": "tavg-h2m-hxy-u",
                    "region": "glb", "frequency": "mon"},
        },
    },
}


def members(project, dataset, exp, short_name):
    """Set of (dataset, ensemble) with files for one experiment and variable."""
    spec = FACETS[project]
    facets = dict(project=project, dataset=dataset, exp=exp, ensemble="*",
                  grid=spec["grid"], short_name=short_name,
                  **spec["vars"][short_name])
    found = set()
    for ds in Dataset(**facets).from_files():
        if "*" not in str(ds.facets["ensemble"]):
            found.add((ds.facets["dataset"], ds.facets["ensemble"]))
    return found


def compact(ensembles):
    """['r1i1p1f1','r2i1p1f1','r3i1p1f1','r7i1p1f1'] -> ['r(1:3)i1p1f1', 'r7i1p1f1']."""
    groups = {}
    for ens in ensembles:
        m = re.fullmatch(r"r(\d+)(i\d+p\d+f\d+)", ens)
        if m:
            groups.setdefault(m.group(2), []).append(int(m.group(1)))
        else:
            groups.setdefault(ens, [])
    out = []
    for suffix, nums in sorted(groups.items()):
        if not nums:
            out.append(suffix)
            continue
        nums = sorted(nums)
        start = prev = nums[0]
        for n in nums[1:] + [None]:
            if n is not None and n == prev + 1:
                prev = n
                continue
            out.append(f"r{start}{suffix}" if start == prev
                       else f"r({start}:{prev}){suffix}")
            if n is not None:
                start = prev = n
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--jasmin", action="store_true", help="use config/jasmin")
    where.add_argument("--jasmin-nemo", action="store_true",
                       help="use config/jasmin-nemo")
    where.add_argument("--config", help="your own config folder")
    parser.add_argument("--project", required=True, choices=FACETS)
    parser.add_argument("--models", nargs="+", default=["*"],
                        help="model names (default: all found; slow for CMIP6 on JASMIN)")
    args = parser.parse_args()

    if args.config:
        config_dir = args.config
    elif args.jasmin_nemo:
        config_dir = str(REPO / "config/jasmin-nemo")
    else:
        config_dir = str(REPO / "config/jasmin")
    CFG.load_from_dirs([config_dir])
    CFG["search_data"] = "complete"

    spec = FACETS[args.project]
    for model in args.models:
        sets = {}
        for exp in ("historical", spec["scenario"]):
            for var in ("pr", "tas"):
                sets[(exp, var)] = members(args.project, model, exp, var)
        usable = set.intersection(*sets.values())
        everything = set.union(*sets.values())
        for dataset in sorted({d for d, _ in everything}):
            ok = sorted(e for d, e in usable if d == dataset)
            print(f"\n{args.project} {dataset}: {len(ok)} usable member(s)")
            for ens in compact(ok):
                print(f"  - {{project: {args.project}, dataset: {dataset}, "
                      f"exp: [historical, {spec['scenario']}], ensemble: \"{ens}\", "
                      f"grid: '*'}}")
            for (exp, var), found in sorted(sets.items()):
                missing = sorted(e for d, e in everything
                                 if d == dataset and (d, e) not in found)
                if missing:
                    print(f"    no {exp} {var} for: {', '.join(missing)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
