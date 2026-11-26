"""One isolated mutation at a time, with property-specific failure oracles."""

import json
import subprocess
import sys

import pytest
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation import comparison_schema as cs

from . import ef06_support as h
from .test_evaluation_phase_d2 import assert_generation_suppressed
from .test_evaluation_phase_ef06 import (
    assert_g10,
    assert_positive,
    compare,
    invalid_report,
    sides,
)

SAME = (
    "same_code = bool(commits) and all(commits) and (len(set(commits)) == 1) and clean"
)


@pytest.mark.parametrize("mutation", ["M06-01", "M06-06", "M06-07", "M06-08"])
def test_comparator_mutations_detect_promotion(mutation):
    evidence = {"M06-06": "legacy", "M06-08": "h4"}.get(mutation)
    if mutation == "M06-07":
        module = h.isolated_module(
            cm, "if baseline_runs < minimum or candidate_runs < minimum:", "if False:"
        )

        def invariant(target):
            b, c = sides(counts=(2, 3))
            a = target.compare_runs(b, c, change_type="generation")["analysis"]
            assert a["comparability"]["status"] == "VALID_CONTROLLED"
            assert a["conclusion"]["blocking_conditions"] == [
                "insufficient_independent_repetitions"
            ]
            assert_generation_suppressed(a, "insufficient_independent_repetitions")

        failure = "ineligible generation T10 candidate"
    else:
        if mutation == "M06-01":
            replacement = "same_code = bool(commits) and all(commits) and clean"
        else:
            condition = (
                "all(r.get('evaluator', {}).get('fingerprint') == runs[0].get('evaluator', {}).get('fingerprint') for r in runs)"
                if mutation == "M06-06"
                else "all(r.get('evaluator_uniformity', {}).get('status') == 'uniform_reproduction_established' for r in runs)"
            )
            replacement = (
                SAME + "\n    same_code = same_code or (clean and " + condition + ")"
            )
        module = h.isolated_module(cm, SAME, replacement)

        def invariant(target):
            assert_g10(compare(target, different=True, evidence=evidence))

        failure = "G10 must not promote different commits"
    # Same oracle passes legitimate code, fails the targeted mutation, then
    # passes again. No disk edits or production monkeypatches survive the probe.
    assert_positive(compare())
    invariant(cm)
    with pytest.raises(AssertionError, match=failure):
        invariant(module)
    invariant(cm)


def test_M06_05_schema_unknown_enum_mutation():
    module = h.isolated_module(
        cs,
        "if 'enum' in contract and (not any((type(value) is type(v) and value == v for v in contract['enum']))):",
        "if False:",
    )

    def invariant(target):
        try:
            target.validate(invalid_report("enum"))
        except cm.ComparisonError as error:
            assert "enum" in str(error)
        else:
            raise AssertionError("comparison/1 accepted unknown enum")

    invariant(cs)
    with pytest.raises(AssertionError, match="accepted unknown enum"):
        invariant(module)
    invariant(cs)


IMPORT_PROBE = r"""
import builtins, importlib.util, json, sys
sys.path.insert(0, sys.argv[1])
allowed = {'comparison', 'comparison_io', 'comparison_schema', 'digests'}
original = builtins.__import__
seen = set()
def guarded(name, globals=None, locals=None, fromlist=(), level=0):
    base = importlib.util.resolve_name('.' * level + name, globals['__package__']) if level else name
    names = [base, *(base + '.' + item for item in (fromlist or ()))]
    for full in names:
        if full.startswith('apps.documents.evaluation.'):
            component = full.split('.')[3]
            if component not in allowed:
                raise AssertionError('H4_IMPORT_BLOCKED:' + component)
            seen.add(component)
    return original(name, globals, locals, fromlist, level)
builtins.__import__ = guarded
from apps.documents.evaluation import comparison as cm
from apps.documents.evaluation.comparison_io import envelope, validate_comparison, write_comparison
b, c = json.loads(sys.stdin.read())
r = envelope(cm.compare_runs(b, c, change_type='generation'))
validate_comparison(r)
# The writer also imports its validator transitively and performs real I/O.
p = write_comparison(r, sys.argv[2])
assert json.loads(p.read_bytes()) == r
assert seen == allowed, seen
print('COMPARISON_PATH_EXERCISED')
"""


@pytest.mark.parametrize("coupling", [None, "direct", "indirect", "lazy"])
def test_comparator_import_independence_and_real_coupling(coupling, tmp_path):
    package = tmp_path / "copy/backend/apps/documents/evaluation"
    package.mkdir(parents=True)
    for parent in (package, *list(package.parents)[:3]):
        (parent / "__init__.py").touch()
    origin = h.ROOT / "backend/apps/documents/evaluation"
    for name in ("comparison", "comparison_io", "comparison_schema", "digests"):
        data = (origin / (name + ".py")).read_text(encoding="utf-8")
        if (coupling == "direct" and name == "comparison") or (
            coupling == "indirect" and name == "digests"
        ):
            data += "\nfrom . import reevaluation\n"
        elif coupling == "lazy" and name == "comparison":
            old = '    technical_status = technical["status"]'
            assert data.count(old) == 1
            data = data.replace(old, "    from . import evaluator_uniformity\n" + old)
        (package / (name + ".py")).write_text(data, encoding="utf-8")
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-c",
            IMPORT_PROBE,
            str(tmp_path / "copy/backend"),
            str(tmp_path / "private/output.json"),
        ],
        input=json.dumps(sides()).encode(),
        capture_output=True,
        timeout=30,
    )
    if coupling is None:
        assert result.returncode == 0, result.stderr.decode(errors="replace")
        assert b"COMPARISON_PATH_EXERCISED" in result.stdout
    else:
        assert result.returncode != 0
        assert b"H4_IMPORT_BLOCKED:" in result.stderr, result.stderr.decode(
            errors="replace"
        )
        assert not (tmp_path / "private/output.json").exists()
