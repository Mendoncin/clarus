"""Private mutation probe: actual clean Git/installed-file evidence, one guard.

Executed with -I -B in disposable copies. JSON only; no received code execution.
"""

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
sys.path.insert(1, sys.argv[2])
from apps.documents.evaluation import scorer_identity as identity  # noqa: E402
from apps.documents.evaluation import scorer_identity_source as source  # noqa: E402

case = sys.argv[3]
payload = json.loads(Path(sys.argv[4]).read_text(encoding="utf-8"))
original = payload["identity"]
root = Path(payload["root"])
deps = Path(sys.argv[2])
components = original["provenance"]["components"]


def root_hash(manifest):
    return identity.fingerprint(manifest, original["provenance"])


if case in {"M03-02", "M03-05", "M03-06", "M03-07"}:
    changed = copy.deepcopy(original["manifest"])
    if case == "M03-02":
        next(
            c
            for c in changed["local_components"]
            if c["path"] == "backend/apps/documents/__init__.py"
        )["sha256"] = "0" * 64
    elif case == "M03-05":
        next(d for d in changed["external_dependencies"] if d["name"] == "lxml")[
            "version"
        ] = "0.0"
    else:
        field = "python_version" if case == "M03-06" else "unicode_version"
        changed["environment"][field] = "0.0 incompatible"
    assert root_hash(changed) != root_hash(original["manifest"]), (
        "FINGERPRINT_COMPONENT_OMITTED"
    )
elif case == "M03-04":
    claimed = copy.deepcopy(original)
    claimed["provenance"]["commit"] = payload["false_commit"]
    claimed["evidence_digest"] = identity.digest(
        {k: v for k, v in claimed.items() if k != "evidence_digest"}
    )
    result = identity.verify_identity(claimed, root, deps)
    assert result == {"status": "UNVERIFIED", "issues": ["git_source_mismatch"]}, (
        "GIT_CORROBORATION_BYPASSED"
    )
elif case == "M03-08":
    context = source.source_context(payload["dirty_root"])
    assert "code_dirty" in context["issues"], "DIRTY_GUARD_BYPASSED"
elif case == "M03-10":
    claimed = copy.deepcopy(original)
    claimed["fingerprint"] = "0" * 64
    claimed["evidence_digest"] = identity.digest(
        {k: v for k, v in claimed.items() if k != "evidence_digest"}
    )
    try:
        identity.validate_identity(claimed)
    except ValueError:
        pass
    else:
        raise AssertionError("ROOT_DIGEST_BYPASSED")
elif case == "M03-12":
    provenance = copy.deepcopy(original["provenance"])
    provenance["commit"] = payload["irrelevant_commit"]
    assert identity.fingerprint(original["manifest"], provenance) == root_hash(
        original["manifest"]
    ), "IRRELEVANT_COMMIT_INVALIDATES_SCORER"
elif case in {"M03-01", "M03-09"}:
    rows = copy.deepcopy(original["runtime_inventory"])
    if case == "M03-01":
        row = dict(payload["unknown_row"])
    else:
        row = dict(
            payload["unknown_row"],
            name="ef03_origin_unknown",
            origin="unknown/not-found.py",
            category="unknown",
        )
    _, ownership, dependency_issues = identity.external_dependencies(deps)
    assert dependency_issues == []
    assert identity.verify_inventory(rows, components, root, deps, ownership) == []
    row["execution_origins"] = [row["origin"]]
    row["category"] = identity.classify(row, ownership)
    rows.append(row)
    issues = identity.verify_inventory(rows, components, root, deps, ownership)
    assert issues == ["runtime_component_unknown"], "UNKNOWN_COMPONENT_ACCEPTED"
elif case in {"M03-03", "M03-11"}:
    # A genuine module executes, then is removed. The observer still holds the
    # module code and filename, like the actual-child control in the main suite.
    import importlib.util

    file = Path(payload["unknown_file"])
    spec = importlib.util.spec_from_file_location("ef03_transient", file)
    module = importlib.util.module_from_spec(spec)
    sys.modules["ef03_transient"] = module
    spec.loader.exec_module(module)
    assert module.EXERCISED == "EF03"
    del sys.modules["ef03_transient"]
    executed = {
        "ef03_transient": {
            "filename": str(file),
            "codes": {compile(file.read_bytes(), str(file), "exec")},
        }
    }
    rows = identity.runtime_inventory(root, deps, {"ef03_transient"}, executed, {}, {})
    assert any(
        r["name"] == "ef03_transient" and r["executed"] and not r["loaded"]
        for r in rows
    ), "TRANSIENT_EXECUTION_OMITTED"
elif case == "M03-13":
    # A verified stdlib name executing code that its source does not contain.
    rows = copy.deepcopy(original["runtime_inventory"])
    _, ownership, dependency_issues = identity.external_dependencies(deps)
    assert dependency_issues == []
    assert identity.verify_inventory(rows, components, root, deps, ownership) == []
    row = next(
        r
        for r in rows
        if r["category"] == "stdlib"
        and r["origin"].endswith(".py")
        and r["code_digests"]
    )
    foreign = identity.code_digest(compile("HIDDEN = 7\n", "<outside>", "exec"))
    row["code_digests"] = sorted([*row["code_digests"], foreign])
    issues = identity.verify_inventory(rows, components, root, deps, ownership)
    assert issues == ["runtime_stdlib_code_mismatch"], "STDLIB_CODE_UNBOUND"
elif case == "M03-14":
    # Same evidence twice; only the observer gap differs.
    def issues_for(unobserved):
        built = identity.build_identity(
            root,
            deps,
            source.source_context(root),
            "Synthetic insufficient answer A.",
            set(sys.modules),
            {},
            {},
            [0],
            unobserved,
        )
        return built["integrity"]["issues"]

    assert "runtime_execution_unobserved" not in issues_for(set())
    assert "runtime_execution_unobserved" in issues_for({"_thread.start_new_thread"}), (
        "UNOBSERVED_EXECUTION_ACCEPTED"
    )
elif case == "M03-15":
    # The real event a __code__ swap emits must reach the UNVERIFIED channel.
    from apps.documents.evaluation.scoring_process import replaces_code

    events = []
    sys.addaudithook(lambda event, args: events.append((event, args)))

    def swapped():
        return 1

    def replacement():
        return 7

    swapped.__code__ = replacement.__code__
    assert swapped() == 7
    assert not replaces_code("object.__setattr__", (swapped, "__qualname__", "x"))
    assert any(replaces_code(event, args) for event, args in events), (
        "CODE_REPLACEMENT_ACCEPTED"
    )
else:
    raise AssertionError("unknown probe")
print("LEGITIMATE_GUARD_PASSED:" + case)
