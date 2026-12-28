"""Append the JUnit totals and failed cases under a directory to the job summary."""

import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def summarize(title, root):
    lines = [f"### {title}", ""]
    reports = sorted(root.rglob("*.xml")) if root.is_dir() else []
    if not reports:
        return "\n".join([*lines, "No JUnit report was produced.", ""])
    lines += [
        "| Report | Tests | Failures | Errors | Skipped | Seconds |",
        "|---" * 6 + "|",
    ]
    failed = []
    for path in reports:
        name = path.relative_to(root)
        try:
            cases = list(ET.parse(path).iter("testcase"))
        except ET.ParseError:
            lines.append(f"| {name} | unreadable | | | | |")
            continue
        totals = {k: 0 for k in ("failure", "error", "skipped")}
        for case in cases:
            for kind in totals:
                if case.find(kind) is not None:
                    totals[kind] += 1
                    if kind != "skipped":
                        label = f"{case.get('classname') or ''} {case.get('name')}"
                        failed.append(f"- {kind}: `{label.strip()[:200]}`")
        seconds = sum(float(case.get("time") or 0) for case in cases)
        cells = (name, len(cases), *totals.values(), f"{seconds:.0f}")
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join([*lines, "", *failed[:50], ""])


if __name__ == "__main__":
    text = summarize(sys.argv[1], Path(sys.argv[2]))
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text + "\n")
