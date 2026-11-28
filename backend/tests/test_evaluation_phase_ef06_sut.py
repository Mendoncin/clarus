"""Finite Git source invariance, dependency completeness and producer guards."""

import copy
import json

import pytest
from apps.documents.evaluation import reevaluation as r

from . import bk021_capture_contract as current
from . import ef06_support as h


@pytest.fixture(scope="module")
def historical_sources():
    return {commit: h.git_sources(commit) for commit in h.PRODUCERS}


def test_registered_source_invariance(historical_sources):
    assert set(r.PRODUCERS) == set(h.PRODUCERS)
    assert len(h.PINNED) == 40
    assert set(r.PRODUCER_FILES) < set(h.PINNED) | {h.COMMAND}
    capture_digests = {h.guard_sources(s) for s in historical_sources.values()}
    assert len(capture_digests) == 1
    for sources in historical_sources.values():
        # The contract is frozen independently of the production registry.
        assert set(r.PRODUCER_FILES) <= sources.keys()


def test_current_capture_inventory_still_matches():
    sources = {
        p.relative_to(h.ROOT).as_posix(): p.read_bytes().replace(b"\r\n", b"\n")
        for p in (h.ROOT / "backend").rglob("*.py")
    }
    # D-14: the current hardening has its own explicit static contract. The
    # registered-source test above still verifies all original BK-020 pins.
    assert current.guard_sources(sources) == {
        "version": current.VERSION,
        "sha256": current.CONTRACT_SHA256,
        "kind": "static-source-inventory",
    }


@pytest.mark.parametrize(
    "path",
    [
        "backend/apps/documents/indexing.py",
        "backend/apps/documents/embeddings.py",
        "backend/apps/documents/processing.py",
        "backend/apps/assistants/generation.py",
        "backend/config/settings/base.py",
        "backend/apps/documents/evaluation/contracts.py",
        h.COMMAND,
    ],
)
def test_relevant_blob_mutation_detected(historical_sources, path):
    sources = dict(historical_sources[h.PRODUCERS[0]])
    sources[path] += b"\n# adversarial content change\n"
    with pytest.raises(AssertionError, match="blob changed"):
        h.guard_sources(sources)


@pytest.mark.parametrize("path", [*h.PINNED, h.COMMAND])
def test_missing_protected_file_detected(historical_sources, path):
    sources = dict(historical_sources[h.PRODUCERS[0]])
    del sources[path]
    with pytest.raises(AssertionError, match="missing"):
        h.guard_sources(sources)


def test_new_dependency_cannot_be_silently_omitted(historical_sources, monkeypatch):
    sources = dict(historical_sources[h.PRODUCERS[0]])
    path = "backend/apps/documents/new_retrieval.py"
    sources[path] = b"LIMIT = 7\n"
    sources["backend/apps/documents/indexing.py"] += (
        b"\nfrom .new_retrieval import LIMIT\n"
    )
    # Discover the new edge independently, before the content guard rejects the
    # changed importer. Even updating just its blob pin would not hide the edge.
    assert path in h.closure(sources)
    assert h.closure(sources) != set(h.PINNED) | {h.COMMAND}
    with pytest.raises(AssertionError, match="blob changed"):
        h.guard_sources(sources)
    # Independently reach the completeness check even if someone updates the
    # importer's blob expectation without reviewing its new dependency.
    importer = "backend/apps/documents/indexing.py"
    monkeypatch.setitem(h.PINNED, importer, h.sha(sources[importer]))
    with pytest.raises(AssertionError, match="dependency inventory changed"):
        h.guard_sources(sources)


@pytest.mark.parametrize("operation", ["exclude", "shrink", "compare_branch"])
def test_unjustified_exclusion_detected(historical_sources, operation):
    sources = dict(historical_sources[h.PRODUCERS[1]])
    path = "backend/apps/documents/indexing.py"
    if operation == "exclude":
        with pytest.raises(AssertionError, match="exclusions"):
            h.guard_sources(sources, exclusions=(path,))
    elif operation == "shrink":
        with pytest.raises(AssertionError, match="inventory changed"):
            h.guard_sources(sources, protected=set(h.PINNED) - {path})
    else:
        # A capture change hidden inside the projected compare block must still
        # fail the full mixed-file blob check. No free-form excluded region.
        sources[h.COMMAND] = sources[h.COMMAND].replace(
            b'if options["operation"] == "compare":',
            b'if options["operation"] in {"compare", "run"}:',
        )
        with pytest.raises(AssertionError, match="mixed command blob changed"):
            h.guard_sources(sources)


@pytest.mark.parametrize(
    "commit",
    [
        "6b86603fc7e6ab1786535ca6a882cfc5503fec2a",
        "0be3f136b0b98b80e68d7ff3a82f4d3c8910a88d",
        "f" * 40,
    ],
)
def test_unknown_producer_not_admitted(commit):
    with pytest.raises(r.ReevaluationError, match="unknown_producer"):
        r.verify_producer({"commit": commit, "dirty": False}, h.ROOT)


@pytest.mark.parametrize("mutation", ["M06-02", "M06-03", "M06-04"])
def test_source_and_registry_mutations(historical_sources, mutation):
    if mutation == "M06-04":
        descendant = "6b86603fc7e6ab1786535ca6a882cfc5503fec2a"
        descendant_sources = h.git_sources(descendant)
        module = h.isolated_module(
            r, "commit in PRODUCERS", "commit in PRODUCERS or _ef06_descendant(commit)"
        )
        namespace = module.verify_producer.__globals__
        namespace["_ef06_descendant"] = lambda commit: (
            h.git("merge-base", "--is-ancestor", h.PRODUCERS[2], commit) == b""
        )
        # Both historical and descendant bytes come from their actual Git
        # objects. Only the read transport is supplied to this isolated mutant.
        namespace["blobs"] = lambda root, commit, paths: {
            p: (
                descendant_sources
                if commit == descendant
                else historical_sources[commit]
            )[p]
            for p in paths
        }
        with pytest.raises(AssertionError, match="D-N07 finite registry"):
            assert_unknown_rejected(module)
        assert_unknown_rejected(r)
        return
    path = "backend/apps/documents/indexing.py"
    old, new = (
        ("assert sha(blob) == expected_sha,", "assert True,")
        if mutation == "M06-02"
        else (
            "assert blob is not None,",
            "if blob is None:\n            continue\n        assert blob is not None,",
        )
    )
    mutant = h.isolated_module(h, old, new)
    sources = copy.deepcopy(historical_sources[h.PRODUCERS[0]])
    if mutation == "M06-02":
        sources[path] += b"\n# changed\n"
    else:
        del sources[path]

    def invariant(module):
        try:
            module.verify_blobs(sources)
        except AssertionError as error:
            assert ("changed" if mutation == "M06-02" else "missing") in str(error)
        else:
            raise AssertionError("required blob obligation bypassed")

    invariant(h)
    with pytest.raises(AssertionError, match="required blob obligation bypassed"):
        invariant(mutant)
    invariant(h)


def assert_unknown_rejected(module):
    try:
        module.verify_producer(
            {"commit": "6b86603fc7e6ab1786535ca6a882cfc5503fec2a", "dirty": False},
            h.ROOT,
        )
    except r.ReevaluationError as error:
        assert str(error) == "unknown_producer", "D-N07 finite registry"
    else:
        raise AssertionError("D-N07 finite registry")


def test_inventory_and_projection_policy_are_frozen():
    policy = {"roots": h.ROOTS, "pins": h.PINNED, "command_blobs": h.COMMAND_BLOBS}
    assert (
        h.sha(json.dumps(policy, sort_keys=True).encode())
        == "89cb18c36465abc51770e95de5de1609043b21fc00c6a646fd59e763c90f328a"
    )
