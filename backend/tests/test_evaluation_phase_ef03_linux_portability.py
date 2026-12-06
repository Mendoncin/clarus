"""Linux scorer provenance with the real isolated child and its verifier."""

import copy
import shutil
import sys
import sysconfig
from pathlib import Path

import pytest
from apps.documents.evaluation import scorer_identity as identity
from apps.documents.evaluation.uniformity import assess_uniformity

from .ef03_support import (
    DEPENDENCIES,
    clean_source,
    clone,
    commit,
    payload_fixture,
    run_at,
)
from .test_evaluation_phase_ef03 import reseal
from .test_evaluation_phase_ef05 import evidence

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux stdlib layout")


@pytest.fixture(scope="module")
def linux_scorer(tmp_path_factory):
    directory = tmp_path_factory.mktemp("scorer-linux")
    root = clean_source(directory / "clean")
    payload, _ = payload_fixture(directory)
    return root, payload


@pytest.fixture(scope="module")
def linux_identity(linux_scorer):
    root, payload = linux_scorer
    with pytest.MonkeyPatch.context() as patch:
        return run_at(root, payload, patch)["identity"]


@pytest.fixture(params=("dataclasses", "sysconfigdata"), scope="module")
def shadowed_identity(request, linux_scorer, tmp_path_factory):
    root, payload = linux_scorer
    name = request.param
    if name == "sysconfigdata":
        name = sysconfig._get_sysconfigdata_name()
    shadow = clone(root, tmp_path_factory.mktemp("scorer-shadow") / "source")
    shutil.copyfile(
        Path(sysconfig.get_path("stdlib")) / f"{name}.py",
        shadow / "backend" / f"{name}.py",
    )
    commit(shadow, f"Shadow stdlib module {name} with identical bytes")
    with pytest.MonkeyPatch.context() as patch:
        return name, run_at(shadow, payload, patch)["identity"]


def test_linux_scorer_verifies_real_stdlib_and_dataclass_code(
    linux_scorer, linux_identity
):
    root, _ = linux_scorer
    verified = {"status": "VERIFIED", "issues": []}
    assert linux_identity["integrity"] == verified
    assert identity.verify_identity(linux_identity, root, DEPENDENCIES) == verified

    rows = {row["name"]: row for row in linux_identity["runtime_inventory"]}
    stdlib = Path(sysconfig.get_path("stdlib")).relative_to(sys.base_prefix)
    for name in ("dataclasses", sysconfig._get_sysconfigdata_name()):
        assert rows[name]["category"] == "stdlib"
        assert rows[name]["origin"] == f"python/{stdlib.as_posix()}/{name}.py"
    assert any(
        generated["factory"] == "dataclasses"
        for row in rows.values()
        for generated in row["generated_code"]
    )


def test_identical_stdlib_bytes_from_backend_are_unverified(shadowed_identity):
    name, observed = shadowed_identity
    row = next(row for row in observed["runtime_inventory"] if row["name"] == name)
    assert row["origin"] == f"local/backend/{name}.py"
    assert row["category"] == "unknown"
    assert observed["integrity"]["status"] == "UNVERIFIED"
    assert "runtime_component_unknown" in observed["integrity"]["issues"]


def test_other_sysconfigdata_name_cannot_claim_stdlib(linux_scorer, linux_identity):
    root, _ = linux_scorer
    altered = copy.deepcopy(linux_identity)
    expected = sysconfig._get_sysconfigdata_name()
    row = next(row for row in altered["runtime_inventory"] if row["name"] == expected)
    other = f"{expected}_other"
    row["name"] = other
    row["origin"] = row["origin"].replace(expected, other)
    row["execution_origins"] = [row["origin"] for _ in row["execution_origins"]]

    result = identity.verify_identity(reseal(altered), root, DEPENDENCIES)
    assert result["status"] == "UNVERIFIED"
    assert "runtime_component_unknown" in result["issues"]


def test_ef05_refuses_report_with_unverified_linux_identity(
    linux_identity, shadowed_identity
):
    baseline, candidate, bindings, operation = evidence()
    for report in baseline + candidate:
        for case in report["cases"]:
            case["identity"] = linux_identity
    assert (
        assess_uniformity(baseline, candidate, bindings, operation=operation)["status"]
        == "uniform_reproduction_established"
    )

    _, unverified = shadowed_identity
    candidate[0]["cases"][0].update(
        identity=unverified, identity_status=unverified["integrity"]["status"]
    )
    result = assess_uniformity(baseline, candidate, bindings, operation=operation)
    assert result["status"] == "not_established"
    assert "identity_unverified" in result["reasons"]
    assert result["methodological_comparability"] == "not_assessed"


@pytest.mark.parametrize(
    ("alteration", "issue"),
    [
        ("unknown_generation", "runtime_component_unknown"),
        ("missing_native_extension", "native_generator_unverified"),
    ],
)
def test_native_generated_code_requires_exact_name_and_extension(
    linux_scorer, linux_identity, alteration, issue
):
    root, _ = linux_scorer
    altered = copy.deepcopy(linux_identity)
    inventory = altered["runtime_inventory"]
    rows = {row["name"]: row for row in inventory}
    assert rows["cython_runtime"]["category"] == "native-generated"
    assert rows["_cython_3_2_9"]["category"] == "native-generated"
    assert rows["lxml.etree"]["category"] == "external"
    assert rows["lxml.etree"]["sha256"]
    if alteration == "unknown_generation":
        rows["_cython_3_2_9"]["name"] = "_cython_3_3_2"
    else:
        inventory.remove(rows["lxml.etree"])

    result = identity.verify_identity(reseal(altered), root, DEPENDENCIES)
    assert result["status"] == "UNVERIFIED"
    assert issue in result["issues"]
