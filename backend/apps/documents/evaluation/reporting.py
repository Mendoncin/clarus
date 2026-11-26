"""Private, atomic ad hoc reports. Existing reports are never adopted/overwritten."""

import json
import os
import subprocess
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from django.conf import settings

INFRA = {
    "infra_database_error",
    "infra_timeout",
    "infra_provider_unavailable",
    "infra_auth",
    "infra_rate_limited",
}
CONTRACT = {
    "isolation_violated",
    "index_integrity",
    "context_inconsistent",
    "invalid_span",
    "corpus_incompatible",
    "dataset_invalid",
}


def now():
    return datetime.now(UTC).isoformat()


def infrastructure_incomplete(selected, failed):
    return selected > 0 and 10 * failed > selected


def summarize(cases):
    counts = Counter(c["outcome"] for c in cases)
    selected = len(cases)
    infra = sum(
        c["outcome"] != "evaluated"
        and (
            c["outcome"] in INFRA
            or c.get("blocked_by") in INFRA
            or any(a.get("outcome") in INFRA for a in c.get("attempts", []))
        )
        for c in cases
    )
    dimensions = {}
    other_dimensions = {}
    for case in cases:
        if case["outcome"] != "evaluated":
            continue
        for name, metric in case["evaluation"]["retrieval"]["metrics"].items():
            item = dimensions.setdefault(name, {"statuses": Counter(), "values": []})
            item["statuses"][metric["status"]] += 1
            if metric["status"] == "computed":
                item["values"].append(metric["value"])
        evaluation = case["evaluation"]
        observations = {
            "doc_precision": evaluation["sources"]["doc_precision"],
            "groundedness_semantic": evaluation["groundedness"][
                "semantic_groundedness"
            ],
            "answerability_semantic": evaluation["answerability"]["semantic_behavior"],
            "system_abstention": evaluation["answerability"][
                "system_abstention_status"
            ],
        }
        for name, metric in observations.items():
            item = other_dimensions.setdefault(
                name, {"statuses": Counter(), "computed_values": []}
            )
            item["statuses"][metric["status"]] += 1
            if metric["status"] == "computed":
                item["computed_values"].append(metric["value"])
    for item in dimensions.values():
        values = item.pop("values")
        item.update(
            denominator=len(values), mean=sum(values) / len(values) if values else None
        )
        item["statuses"] = dict(item["statuses"])
    return {
        "selected": selected,
        "evaluated": counts["evaluated"],
        "not_evaluated": selected - counts["evaluated"],
        "skipped": counts["skipped"],
        "infrastructure_failures": infra,
        "contract_failures": sum(counts[k] for k in CONTRACT),
        "isolation_incidents": counts["isolation_violated"],
        "outcomes": dict(counts),
        "infrastructure_exceeds_ten_percent": infrastructure_incomplete(
            selected, infra
        ),
        "retrieval_aggregates": dimensions,
        "dimension_counts": other_dimensions,
    }


def code_identity():
    root = Path(settings.BASE_DIR).parent

    def git(*args):
        try:
            return subprocess.check_output(
                ["git", *args], cwd=root, text=True, stderr=subprocess.DEVNULL
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    status = git("status", "--porcelain")
    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": None if status is None else bool(status),
    }


class ReportWriter:
    def __init__(self, path=None, run_id=None):
        self.run_id = run_id or str(uuid4())
        self.path = (
            Path(path)
            if path
            else Path(tempfile.gettempdir())
            / "clarus-ai-evaluation"
            / f"{self.run_id}.json"
        )
        self.path = self.path.resolve()
        roots = [
            Path(settings.BASE_DIR).parent.resolve(),
            Path(settings.MEDIA_ROOT).resolve(),
        ]
        static = getattr(settings, "STATIC_ROOT", None)
        if static:
            roots.append(Path(static).resolve())
        if any(self.path.is_relative_to(root) for root in roots):
            raise ValueError(
                "Reports must be outside repository, media and static roots"
            )
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Exclusive ownership: subsequent replaces are only this writer's partials.
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(
                {
                    "report_schema": "clarus.ai-evaluation.run/1",
                    "run_id": self.run_id,
                    "status": "incomplete",
                    "termination": "initializing",
                },
                stream,
            )
            stream.flush()
            os.fsync(stream.fileno())

    def write(self, report):
        data = (
            json.dumps(
                report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n"
        )
        temporary = None
        try:
            fd, name = tempfile.mkstemp(
                dir=self.path.parent, prefix=".rag-evaluation-", suffix=".tmp"
            )
            temporary = Path(name)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            if os.name != "nt":
                directory = os.open(self.path.parent, os.O_RDONLY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
