"""Run the pinned Trivy checks and reconcile them with approved exceptions.

The raw report is never filtered. An exception covers one rule on one resource of
one environment while that resource keeps the configuration that was approved.
"""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from iac_plan import declared, fingerprint, instances

ROOT = Path(__file__).resolve().parents[2]
ENVIRONMENTS = ("production", "staging")
KEY = ("environment", "rule", "severity", "file", "resource")
FIELDS = {
    "id",
    *KEY,
    "occurrences",
    "configuration",
    "decision",
    "justification",
    "residual_risk",
    "reassessment",
}
RESOURCE = re.compile(
    r"^module\.stack(?:\.module\.[a-z]+)*\.aws_[a-z0-9_]+\.[a-z][a-z0-9_]*$"
)


def load_exceptions(path):
    problems = []
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))["exceptions"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [], [("INVALID_EXCEPTION", f"unreadable register: {error}")]
    accepted = []
    seen = set()
    for entry in entries:
        label = entry.get("id", "unnamed") if isinstance(entry, dict) else "unnamed"
        valid = (
            isinstance(entry, dict)
            and set(entry) == FIELDS
            and all(
                isinstance(entry[name], str) and entry[name].strip()
                for name in FIELDS - {"occurrences", "configuration"}
            )
            and type(entry["occurrences"]) is int
            and entry["occurrences"] > 0
            and isinstance(entry["configuration"], dict)
            and set(entry["configuration"]) == {"instances", "declared"}
            and bool(entry["configuration"]["instances"])
            and bool(entry["configuration"]["declared"])
            and entry["environment"] in ENVIRONMENTS
            and RESOURCE.fullmatch(entry["resource"])
        )
        if not valid:
            problems.append(("INVALID_EXCEPTION", label))
            continue
        keys = {entry["id"], tuple(entry[name] for name in KEY)}
        if keys & seen:
            problems.append(("INVALID_EXCEPTION", f"{label}: repeated"))
            continue
        seen |= keys
        accepted.append(entry)
    return accepted, problems


def locate(infra, target, line):
    """Translate a reported source line to its enclosing resource block."""
    module = re.fullmatch(r"modules/([a-z]+)/[a-z-]+\.tf", target)
    if not module or not line:
        return "unknown"
    prefix = "module.stack."
    if module[1] != "stack":
        prefix += f"module.{module[1]}."
    current = "unknown"
    for number, text in enumerate((infra / target).read_text().splitlines(), 1):
        block = re.match(r'resource\s+"([^"]+)"\s+"([^"]+)"', text)
        if block:
            current = f"{prefix}{block[1]}.{block[2]}"
        if number == line:
            return current
        if text.startswith("}"):
            current = "unknown"
    return "unknown"


def reconcile(environment, findings, exceptions, plan):
    """Return accepted findings and every reason to reject the result."""
    counts = Counter(tuple(finding[name] for name in KEY) for finding in findings)
    accepted, problems = [], []
    blocks = declared(plan)
    for entry in exceptions:
        if entry["environment"] != environment:
            continue
        key = tuple(entry[name] for name in KEY)
        found = counts.pop(key, 0)
        actual = {
            "instances": instances(plan, entry["resource"]),
            "declared": {
                name: value
                for name, value in blocks.get(entry["resource"], {}).items()
                if name != "description"
            },
        }
        if found == 0:
            problems.append(("STALE_EXCEPTION", f"{entry['id']}: finding not reported"))
        elif found != entry["occurrences"]:
            problems.append(("CHANGED_EXCEPTION", f"{entry['id']}: {found} findings"))
        elif actual != entry["configuration"]:
            problems.append(
                (
                    "CHANGED_EXCEPTION",
                    f"{entry['id']}: configuration needs reassessment",
                )
            )
        else:
            accepted.append(
                {
                    **{name: entry[name] for name in KEY},
                    "exception": entry["id"],
                    "decision": entry["decision"],
                    "occurrences": found,
                }
            )
    for key, count in sorted(counts.items()):
        problems.append(("UNAUTHORIZED_FINDING", f"{' '.join(key)} x{count}"))
    return accepted, problems


def scan(source, environment, report):
    with tempfile.TemporaryDirectory(prefix="clarus-iac-scanner-") as tmp:
        infra = Path(tmp) / "infra"
        shutil.copytree(
            source,
            infra,
            ignore=shutil.ignore_patterns(
                ".terraform", "*.tfstate*", "*.tfplan", "*.tfvars*", "*.tfbackend"
            ),
        )
        other = "staging" if environment == "production" else "production"
        shutil.rmtree(infra / "envs" / other)
        fixture = {
            "account_id": "000000000000",
            "ami_id": "ami-00000000000000000",
            "bucket_suffix": "fixture",
            "docker_package_version": "99.0.0-fixture",
            "compose_package_version": "99.0.0-fixture",
            "domain": (
                "clarus.example.invalid"
                if environment == "production"
                else "staging.clarus.example.invalid"
            ),
            "zone_id": "Z000000000000000",
        }
        inputs = Path(tmp) / "validation.tfvars"
        inputs.write_text(
            "".join(f"{key} = {json.dumps(value)}\n" for key, value in fixture.items()),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                "trivy",
                "config",
                "--config",
                "",
                "--ignorefile",
                "",
                "--skip-check-update",
                "--skip-version-check",
                "--disable-telemetry",
                "--severity",
                "HIGH,CRITICAL",
                "--include-non-failures",
                "--exit-code",
                "1",
                "--tf-vars",
                str(inputs),
                "--format",
                "json",
                "--output",
                str(report),
                str(infra),
            ],
            cwd=tmp,
        )
        if not report.is_file():
            raise RuntimeError(f"{environment}: Trivy did not produce a report")
        data = json.loads(report.read_text(encoding="utf-8"))
        findings = []
        for item in data.get("Results", []):
            for finding in item.get("Misconfigurations", []):
                if finding.get("Status") == "FAIL":
                    line = finding.get("CauseMetadata", {}).get("StartLine")
                    findings.append(
                        {
                            "environment": environment,
                            "rule": finding["ID"],
                            "severity": finding["Severity"],
                            "file": item["Target"],
                            "resource": locate(infra, item["Target"], line),
                            "line": line,
                        }
                    )
    if not any(
        item["Target"] == f"envs/{environment}" and item.get("MisconfSummary")
        for item in data.get("Results", [])
    ):
        raise RuntimeError(f"{environment}: Trivy report lacks a scanned root")
    if result.returncode != (1 if findings else 0):
        raise RuntimeError(f"{environment}: Trivy exited with {result.returncode}")
    checks = sum(
        item["MisconfSummary"]["Successes"]
        for item in data["Results"]
        if item.get("MisconfSummary")
    )
    print(f"{environment}: raw {checks} checks passed, {len(findings)} high/critical")
    return findings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("reports", type=Path)
    parser.add_argument("--plans", type=Path, required=True)
    parser.add_argument("--infra", type=Path, default=ROOT / "infra")
    parser.add_argument("--environment", action="append", choices=ENVIRONMENTS)
    args = parser.parse_args()
    infra = args.infra.resolve()
    reports = args.reports.resolve()
    reports.mkdir(parents=True, exist_ok=True)
    exceptions, problems = load_exceptions(infra / "scanner-exceptions.json")
    summary = {"raw": [], "accepted": [], "rejected": []}
    for environment in args.environment or ENVIRONMENTS:
        plan = json.loads((args.plans / f"{environment}.json").read_text())
        if (plan["environment"], plan["infra_sha256"]) != (
            environment,
            fingerprint(infra),
        ):
            raise RuntimeError(f"{environment}: simulated plan is not from this tree")
        findings = scan(infra, environment, reports / f"{environment}.json")
        accepted, rejected = reconcile(environment, findings, exceptions, plan["plan"])
        summary["raw"] += findings
        summary["accepted"] += accepted
        problems += rejected
    for item in summary["accepted"]:
        print(
            f"ACCEPTED {item['exception']} ({item['decision']}): "
            f"{item['severity']} {item['rule']} {item['resource']}"
        )
    for code, detail in problems:
        print(f"{code}: {detail}")
    summary["rejected"] = [{"code": code, "detail": text} for code, text in problems]
    summary["verdict"] = "REJECTED" if problems else "ONLY_APPROVED_EXCEPTIONS"
    (reports / "consolidated.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(
        f"consolidated: {len(summary['raw'])} raw high/critical, "
        f"{sum(item['occurrences'] for item in summary['accepted'])} accepted, "
        f"{len(problems)} rejected: {summary['verdict']}"
    )
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
