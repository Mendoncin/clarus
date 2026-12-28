"""Disjoint, per-file lots of the global suite and their CI job matrix.

Every ``backend/tests/test_*.py`` belongs to exactly one lot. New files join a
general lot automatically. ``consolidate.py`` proves the union afterwards.
"""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS = "backend/tests/"
DEV = "requirements-dev.lock"
P5 = "requirements-p5-test.lock"
# Seconds per file on the BK-024 P7 local run. Only used to balance the lots.
SECONDS = {
    "test_evaluation_phase_ef02.py": 492,
    "test_evaluation_phase_ef04_mutations.py": 362,
    "test_evaluation_phase_ef02_mutations.py": 309,
    "test_evaluation_phase_ef05_operation.py": 271,
    "test_evaluation_phase_ef04.py": 248,
    "test_bk024_capture_v2_contract.py": 48,
    "test_bk024_capture_v3_contract.py": 40,
    "test_production_http.py": 28,
}
DEFAULT_SECONDS = 5
GENERAL = tuple(f"general-{number}" for number in range(1, 6))
# These files skip in the global suite and run in the "postgres" lot, whose
# database name and cluster marker they require.
SPECIALIZED = (
    "test_evaluation_phase_c2_postgres.py",
    "test_evaluation_phase_c_hardening_postgres.py",
    "test_evaluation_phase_c_postgres.py",
)
# OP-02: the original C01 belongs to the formal R5.
DESELECTED = (
    TESTS + "test_f07_remediation.py"
    "::test_C01_real_pg_dump_restore_keeps_authority_current",
)
SUITES = {
    "global": (*GENERAL, "ef03", "f07", "moto"),
    "all": (*GENERAL, "ef03", "f07", "moto", "postgres"),
    "postgres": ("postgres",),
    "moto": ("moto",),
    "ef03": ("ef03",),
    "f07": ("f07",),
    # Jobs of their own, without lots.
    "browser": (),
    "valkey": (),
    "deploy": (),
}


def partition(names):
    """Map lot name to sorted test paths, covering every given file name once."""
    lots = {name: [] for name in SUITES["global"]}
    general = []
    for name in names:
        if name.startswith("test_evaluation_phase_ef03"):
            lots["ef03"].append(name)
        elif name.startswith("test_f07_"):
            lots["f07"].append(name)
        elif name in {
            "test_bk024_e3.py",
            "test_bk024_e4.py",
            "test_bk024_p5_storage.py",
        }:
            lots["moto"].append(name)
        else:
            general.append(name)
    load = dict.fromkeys(GENERAL, 0)
    for name in sorted(general, key=lambda n: (-SECONDS.get(n, DEFAULT_SECONDS), n)):
        lot = min(GENERAL, key=lambda key: (load[key], key))
        lots[lot].append(name)
        load[lot] += SECONDS.get(name, DEFAULT_SECONDS)
    return {
        lot: [TESTS + name for name in sorted(files)] for lot, files in lots.items()
    }


def files(lot):
    if lot == "postgres":
        return [TESTS + name for name in SPECIALIZED]
    names = [path.name for path in (ROOT / TESTS).glob("test_*.py")]
    return partition(names)[lot]


def matrix(suite):
    return {
        "include": [
            {"lot": lot, "lock": P5 if lot == "moto" else DEV} for lot in SUITES[suite]
        ]
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--matrix", choices=SUITES)
    group.add_argument("--files", choices=("postgres", *SUITES["global"]))
    args = parser.parse_args()
    if args.matrix:
        print(json.dumps(matrix(args.matrix)))
    else:
        print("\n".join(files(args.files)))
