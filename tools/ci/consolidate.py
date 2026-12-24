"""Account for every selected test once. Unexpected skips and gaps are failures."""

import argparse
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

from lots import SPECIALIZED, SUITES

# The only skips accepted in the global suite: the specialized PostgreSQL files,
# which run in their own lot, and the controls that need Windows.
SKIPS = {
    **dict.fromkeys(SPECIALIZED, ("Requires a",)),
    "test_evaluation_phase_ef03.py": ("Windows WMI fallback only",),
    "test_evaluation_phase_ef05_operation.py": ("Windows DACL control",),
}


def read(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def expected_skip(nodeid, reason):
    name = nodeid.split("::")[0].rsplit("/", 1)[-1]
    reason = (reason or "").removeprefix("Skipped: ")
    return any(reason.startswith(prefix) for prefix in SKIPS.get(name, ()))


def lot_status(directory):
    """Return ({nodeid: status}, problems) for one recorded lot."""
    selected = read(directory / "selected.jsonl")
    finish = read(directory / "finish.jsonl")
    seen = defaultdict(list)
    for row in read(directory / "results.jsonl"):
        seen[row["id"]].append(row)
    problems = []
    if not selected:
        problems.append("no test selected")
    if len(selected) != len(set(selected)):
        problems.append("duplicated selection")
    if set(seen) - set(selected):
        problems.append("result without selection")
    if finish != [{"exit": 0}]:
        problems.append(f"pytest did not finish cleanly: {finish}")
    status = {}
    for nodeid in selected:
        rows = seen[nodeid]
        if not rows:
            status[nodeid] = "not_reached"
        elif any(r["outcome"] == "failed" for r in rows):
            status[nodeid] = "failed"
        elif any(r["outcome"] == "skipped" for r in rows):
            reasons = [r["reason"] for r in rows if r["outcome"] == "skipped"]
            allowed = directory.name != "postgres" and all(
                expected_skip(nodeid, reason) for reason in reasons
            )
            status[nodeid] = "skipped" if allowed else "unexpected_skip"
        else:
            status[nodeid] = "passed"
    problems += [
        f"{state}: {nodeid}"
        for nodeid, state in status.items()
        if state not in {"passed", "skipped"}
    ]
    return status, problems


def consolidate(root, inventory=None, lots=None):
    """Check recorded lots. With an inventory, also prove union and disjunction."""
    directories = {path.parent.name: path.parent for path in root.rglob("finish.jsonl")}
    if lots is not None:
        directories = {k: path for k, path in directories.items() if k in lots}
    problems = [
        f"lot without evidence: {lot}" for lot in lots or () if lot not in directories
    ]
    counts, assigned = {}, Counter()
    for name, directory in sorted(directories.items()):
        status, found = lot_status(directory)
        counts[name] = dict(Counter(status.values()))
        assigned.update(list(status))
        problems += [f"{name}: {problem}" for problem in found]
    if inventory is not None:
        expected = set(inventory)
        problems += [f"repeated: {n}" for n, times in assigned.items() if times > 1]
        problems += [f"not in any lot: {n}" for n in sorted(expected - set(assigned))]
        problems += [f"not in inventory: {n}" for n in sorted(set(assigned) - expected)]
    if not directories:
        problems.append("no recorded lot")
    return counts, problems


def report(counts, problems):
    keys = ("passed", "skipped", "failed", "unexpected_skip", "not_reached")
    lines = ["| Lot | " + " | ".join(keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name, row in counts.items():
        lines.append(
            f"| {name} | " + " | ".join(str(row.get(k, 0)) for k in keys) + " |"
        )
    if len(counts) > 1:
        totals = [sum(row.get(k, 0) for row in counts.values()) for k in keys]
        lines.append("| total | " + " | ".join(map(str, totals)) + " |")
    lines += ["", *(f"- {problem}" for problem in problems[:50])]
    if len(problems) > 50:
        lines.append(f"- {len(problems) - 50} more")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--inventory", type=Path, help="selected.jsonl of a full run")
    parser.add_argument("--suite", choices=SUITES, help="account for all its lots")
    args = parser.parse_args()
    inventory = None
    if args.inventory:
        inventory = read(args.inventory)
        if not inventory:
            sys.exit("empty inventory")
    counts, problems = consolidate(args.root, inventory, SUITES.get(args.suite))
    text = report(counts, problems)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
