"""Bounded JSON input and exclusive atomic output for the offline comparator."""

import json
import os
import stat
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from .comparison import (
    COMPARISON_SCHEMA,
    ComparisonError,
    digest,
    metric_interpretation_allowed,
    validate_run,
)
from .comparison_schema import validate as validate_shape

MAX_RUN_BYTES = 32 * 1024 * 1024
REPOSITORY = Path(__file__).resolve().parents[4]


def load_run(path):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ComparisonError("Duplicate JSON key")
            result[key] = value
        return result

    def constant(_):
        raise ComparisonError("Nonfinite JSON constant")

    try:
        p = Path(path).resolve(strict=True)
        if not stat.S_ISREG(p.stat().st_mode):
            raise ComparisonError("Run input must be a regular file")
        with p.open("rb") as stream:
            data = stream.read(MAX_RUN_BYTES + 1)
        if len(data) > MAX_RUN_BYTES:
            raise ComparisonError("Run input exceeds size limit")
        run = json.loads(
            data.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant
        )
        return validate_run(run)
    except ComparisonError:
        # Comparator errors contain only code-owned diagnostics, including the
        # invalid metric path; preserve them instead of hiding a domain failure.
        raise
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError):
        raise ComparisonError("Invalid or unreadable run input") from None


def load_sides(baseline, candidate):
    paths = [Path(p).resolve() for p in baseline + candidate]
    if len(set(paths)) != len(paths):
        raise ComparisonError("Repeated input paths are not independent runs")
    # Different paths with one run_id remain in received/excluded metadata.
    return [load_run(p) for p in baseline], [load_run(p) for p in candidate]


def envelope(comparison):
    return {
        **comparison,
        "comparison_id": comparison["analysis_digest"],
        "created_at": datetime.now(UTC).isoformat(),
    }


def validate_comparison(report):
    """Check comparison/1 identity and material review invariants before writing.

    The accompanying JSON Schema defines the structural interchange contract.
    This validation also guards accidental automatic confirmation/severity.
    """
    validate_shape(report)
    if (
        not isinstance(report, dict)
        or report.get("report_schema") != COMPARISON_SCHEMA
        or set(report)
        != {
            "report_schema",
            "analysis_digest",
            "analysis",
            "comparison_id",
            "created_at",
        }
    ):
        raise ComparisonError("Invalid comparison envelope")
    analysis = report["analysis"]
    if (
        digest(analysis) != report["analysis_digest"]
        or report["comparison_id"] != report["analysis_digest"]
    ):
        raise ComparisonError("Comparison analytical identity mismatch")
    if not isinstance(analysis, dict) or analysis.get("conclusion", {}).get(
        "status"
    ) not in {"inconclusive", "descriptive_only"}:
        raise ComparisonError("Invalid comparison conclusion")
    if (
        analysis["conclusion"].get("confirmed_regressions") != []
        or analysis["conclusion"].get("quality_approval") is not None
    ):
        raise ComparisonError("Automatic approval or regression confirmation forbidden")
    for record in analysis.get("regression_candidates", []):
        if (
            record.get("severity") is not None
            or record.get("reviewer") is not None
            or record.get("confirmed_regression") is not False
            or record.get("review_status") != "pending"
            or record.get("requires_human_review") is not True
        ):
            raise ComparisonError("Automatic material classification forbidden")
    # Older comparison/1 artifacts may lack this optional diagnostic. New
    # artifacts must not contradict the policy decision on any serialized path.
    denied = set()
    for metric in analysis["metrics"]:
        eligibility = metric_interpretation_allowed(
            analysis["declared_change_type"],
            metric["dimension"],
            analysis["comparability"],
            baseline_runs=analysis["repetitions"]["baseline"],
            candidate_runs=analysis["repetitions"]["candidate"],
            required_runs=analysis["repetitions"]["required_per_side"],
            blocking_conditions=[
                r
                for r in analysis["conclusion"]["blocking_conditions"]
                if r != "isolation_incidents_require_review"
            ],
        )
        if not metric["case_count"]:
            eligibility = {
                **eligibility,
                "allowed": False,
                "reasons": sorted(
                    set(eligibility["reasons"]) | {"missing_observation"}
                ),
            }
        if metric.get("interpretation_eligibility", eligibility) != eligibility:
            raise ComparisonError("Ineligible interpretation disagrees with policy")
        if eligibility is not None and eligibility["allowed"] == bool(
            eligibility["reasons"]
        ):
            raise ComparisonError("Ineligible interpretation decision is inconsistent")
        if eligibility is not None and not eligibility["allowed"]:
            denied.add(metric["metric"])
            if metric["direction"] in {"favorable", "unfavorable"}:
                raise ComparisonError("Ineligible aggregate interpretation")
        for case in metric["cases"]:
            decision = case.get("interpretation_eligibility", eligibility)
            if eligibility is not None and decision != eligibility:
                raise ComparisonError(
                    "Ineligible case and aggregate decisions disagree"
                )
            if (
                decision is not None
                and not decision["allowed"]
                and case["direction"] in {"favorable", "unfavorable"}
            ):
                raise ComparisonError("Ineligible case interpretation")
    for record in analysis["regression_candidates"] + analysis["improvements"]:
        if record["dimension"] != "isolation" and record["metric"] in denied:
            raise ComparisonError("Ineligible metric candidate or improvement")
    for record in analysis["observed_changes"]:
        if record["metric"] in denied and record["direction"] in {
            "favorable",
            "unfavorable",
        }:
            raise ComparisonError("Ineligible observed interpretation")
    return report


def write_comparison(report, destination=None, *, inputs=(), forbidden_roots=()):
    """Publish a complete private file atomically; never replace an existing path."""
    validate_comparison(report)
    path = (
        Path(destination)
        if destination
        else Path(tempfile.gettempdir())
        / "clarus-ai-comparisons"
        / (report["comparison_id"] + ".json")
    )
    resolved = path.resolve()
    roots = [REPOSITORY, *(Path(p).resolve() for p in forbidden_roots if p)]
    if resolved in {Path(p).resolve() for p in inputs} or any(
        resolved.is_relative_to(root) for root in roots
    ):
        raise ComparisonError("Unsafe comparison destination")
    if any(
        part.lower()
        in {
            "media",
            "public",
            "static",
            "staticfiles",
            "www",
            "wwwroot",
            "htdocs",
            "html",
        }
        for part in resolved.parts
    ):
        raise ComparisonError("Public comparison destination forbidden")
    if (
        path.is_symlink()
        or resolved.exists()
        or any(parent.is_symlink() for parent in path.parents)
    ):
        raise ComparisonError("Existing or symlink destination forbidden")
    temporary = None
    published = False
    try:
        data = (
            json.dumps(
                report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False
            )
            + "\n"
        )
        resolved.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, name = tempfile.mkstemp(
            dir=resolved.parent, prefix=".rag-comparison-", suffix=".tmp"
        )
        temporary = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # link is atomic and fails if ANY destination appeared meanwhile.
        os.link(temporary, resolved)
        published = True
        if os.name != "nt":
            fd = os.open(resolved.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    except (OSError, ValueError, TypeError):
        if published:
            resolved.unlink(missing_ok=True)
        raise ComparisonError("Cannot write private comparison artifact") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return resolved
