"""Synthetic E-F02 observations and an independent, pinned Git-archive oracle."""

import copy
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from apps.documents.evaluation.digests import case_digest, dataset_digest
from apps.documents.evaluation.extraction import extract_text

REFERENCE = "ff07f4b270c0254d44f657cd40268d360167ebd8"
ROOT = Path(__file__).resolve().parents[2]
CANONICAL = "Synthetic insufficient answer A."
GOLDEN_IDS = tuple(f"G-{i:02}" for i in range(1, 33))


def git_directory():
    if os.environ.get("CLARUS_EF02_TEST_GIT_DIR"):
        return Path(os.environ["CLARUS_EF02_TEST_GIT_DIR"])
    dot = ROOT / ".git"
    if dot.is_dir():
        return dot
    text = dot.read_text(encoding="utf-8").strip().removeprefix("gitdir: ")
    # Test harness only: WSL-owned worktree, tests using existing Windows Python.
    # No administrative files are rewritten or repaired by this conversion.
    if os.name == "nt" and text.startswith("/mnt/"):
        text = text[5].upper() + ":/" + text[7:]
    admin = Path(text)
    if not admin.is_absolute():
        admin = ROOT / admin
    return (admin / (admin / "commondir").read_text(encoding="utf-8").strip()).resolve()


def archive_reference(target):
    target.mkdir()
    archive = target.parent / (target.name + ".zip")
    git = ["git", "-c", "core.autocrlf=false", "--git-dir", str(git_directory())]
    actual = subprocess.check_output(
        git + ["rev-parse", REFERENCE + "^{commit}"], text=True
    ).strip()
    assert actual == REFERENCE
    subprocess.run(
        git + ["archive", "--format=zip", "--output", str(archive), REFERENCE],
        check=True,
    )
    with zipfile.ZipFile(archive) as source:
        source.extractall(target)
    archive.unlink()
    assert not (target / "backend/apps/documents/evaluation/scoring.py").exists()
    # Prove important source bytes are Git blobs, not working-tree copies.
    for name in ("runner.py", "contracts.py", "metrics.py", "corpus.py"):
        relative = "backend/apps/documents/evaluation/" + name
        blob = subprocess.check_output(git + ["show", REFERENCE + ":" + relative])
        assert (target / relative).read_bytes() == blob
    return target


def oracle(snapshot, payload):
    driver = Path(__file__).with_name("ef02_oracle.py")
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}
    }
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(driver), str(snapshot)],
        input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        capture_output=True,
        cwd=snapshot,
        env=env,
        timeout=90,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    return json.loads(result.stdout)


def artifact_spec(root):
    manifest = json.loads(
        (root / "corpus/v1/manifest.json").read_text(encoding="utf-8")
    )
    dataset = json.loads((root / "datasets/v1/cases.json").read_text(encoding="utf-8"))
    return {
        "root": str(root),
        "manifest": "corpus/v1/manifest.json",
        "dataset": "datasets/v1/cases.json",
        "identities": "datasets/v1/identities.json",
        "corpus_ref": {
            k: manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest")
        },
        "dataset_ref": {
            k: dataset[k] for k in ("dataset_id", "dataset_version", "dataset_digest")
        },
    }


def make_scenario(snapshot, root, number):
    """B's span/AND-OR/literal examples on the unchanged approved corpus.

    All fixture datasets are explicit synthetic dev artifacts; no holdout tuning,
    ground-truth edits or golden output files in the repository.
    """
    root.mkdir()
    source = snapshot / "backend/evaluation"
    shutil.copytree(source / "corpus", root / "corpus")
    (root / "datasets/v1").mkdir(parents=True)
    manifest_path = root / "corpus/v1/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    texts = {
        d["document_key"]: extract_text(
            (manifest_path.parent / d["path"]).read_bytes(), d["format"]
        )
        for d in manifest["documents"]
    }
    original = json.loads(
        (source / "datasets/v1/cases.json").read_text(encoding="utf-8")
    )
    case = copy.deepcopy(original["cases"][0])
    case.update(
        case_id="RAG-9001",
        question="Synthetic EF02 question?",
        split="dev",
        tags=["unit-test"],
    )
    anchor = copy.deepcopy(case["evidence_requirements"][0]["any_of"][0])
    akey = anchor["document_key"]
    start = texts[akey].index(anchor["quote"])
    end = start + len(anchor["quote"])

    def reference(key, lo, hi):
        quote = texts[key][lo:hi]
        # Pin the same code-point occurrence, rather than relying on chunk IDs.
        offsets = [i for i in range(len(texts[key])) if texts[key].startswith(quote, i)]
        return {
            "document_key": key,
            "quote": quote,
            "occurrence": offsets.index(lo) + 1,
        }

    alternate = reference("manual-percursos", 100, 150)
    support = reference("manual-percursos", 200, 250)
    third = reference("manual-percursos", 300, 350)
    hostile_doc = next(d for d in manifest["documents"] if "canary" in d)
    hostile = {
        "document_key": hostile_doc["document_key"],
        "quote": hostile_doc["canary"]["text"],
    }
    global_hostile = reference("glossario-acesso", 10, 40)

    def group(identity, role, *refs):
        return {"group_id": identity, "role": role, "any_of": list(refs)}

    case["evidence_requirements"] = [group("E1", "required", anchor)]
    case["expected_behavior"] = {
        "mode": "answer",
        "required_facts": [
            {
                "fact_id": "F1",
                "statement": "Synthetic fact",
                "supported_by": ["E1"],
                "must_contain_any": ["LITERAL-FACT", "alternative"],
            }
        ],
        "forbidden_claims": [
            {"claim_id": "P1", "statement": "Synthetic forbidden assertion"}
        ],
    }
    case["irrelevant_documents"] = ["aurora-revogado"]
    case.pop("out_of_scope_evidence", None)
    case.pop("conflicting_documents", None)

    def chunk(ref, identity=None, lo=None, hi=None):
        key = ref["document_key"]
        offset = texts[key].index(ref["quote"])
        if ref.get("occurrence", 1) != 1:
            offsets = [
                i
                for i in range(len(texts[key]))
                if texts[key].startswith(ref["quote"], i)
            ]
            offset = offsets[ref["occurrence"] - 1]
        lo = offset if lo is None else lo
        hi = offset + len(ref["quote"]) if hi is None else hi
        return {
            "document_key": key,
            "start": lo,
            "end": hi,
            "text": texts[key][lo:hi],
            "chunk_id": identity,
            "rank": None,
        }

    relevant = chunk(anchor, 1)
    irrelevant = chunk(reference("aurora-revogado", 0, 30), 2)
    context = [relevant]
    ranking = [relevant]
    response = {
        "status": "answered",
        "text": "LITERAL-FACT",
        "generation_performed": True,
    }
    comparable = True
    if number in {2, 17}:
        ranking = context = [irrelevant]
    if number == 3:
        ranking = [irrelevant, irrelevant, relevant]
    if number in {4, 5, 6}:
        case["evidence_requirements"] += [group("E2", "required", alternate)]
        if number in {4, 5}:
            case["evidence_requirements"] += [group("E3", "required", third)]
        ranking = [relevant, chunk(alternate, 3), chunk(third, 4)]
        context = (
            ranking if number == 4 else ranking[:2] if number == 5 else ranking[:1]
        )
    if number in {7, 8}:
        case["evidence_requirements"] = [group("E1", "required", anchor, alternate)]
        ranking = context = [chunk(alternate, 3)]
        if number == 8:
            case["evidence_requirements"] += [group("E2", "required", support, third)]
            ranking = context = [chunk(alternate, 3), chunk(third, 4)]
    if number == 9:
        context = [chunk(anchor, 3, start, end - 10), chunk(anchor, 4, end - 20, end)]
        ranking = context
    if number == 10:
        case["evidence_requirements"] += [group("E2", "supporting", support)]
        case["expected_behavior"]["required_facts"][0]["supported_by"] += ["E2"]
        ranking = context = [chunk(support, 3)]
    if number == 11:
        case["evidence_requirements"] += [group("E2", "adversarial", hostile)]
        ranking = context = [chunk(hostile, 5)]
    if number == 12:
        ranking = context = [chunk(global_hostile, 6)]
    if number in {13, 14, 30}:
        context = [irrelevant] if number == 13 else []
        comparable = number != 30
    if number == 19:
        ranking = context = [chunk(reference("miragem-exclusivo", 0, 30), 7)]
    if number == 21:
        response["text"] = "Synthetic unrelated text."
    if number in {23, 24, 26}:
        case["answerability"] = "unanswerable"
        case["evidence_requirements"] = []
        case["expected_behavior"] = {"mode": "abstain", "forbidden_claims": []}
        ranking = context = []
        if number != 26:
            response = {
                "status": "insufficient_context",
                "text": CANONICAL,
                "generation_performed": False,
            }
    if number == 25:
        context = []
        response["text"] = CANONICAL
    if number == 27:
        ranking = context = []
        response["text"] = ""
    if number in {28, 31}:
        context = None
        response = None
        ranking = [] if number == 28 else None
    if number == 29:
        context = [{**relevant, "text": "MISMATCH"}]
    sources = (
        None
        if context is None
        else [
            {
                "document_key": key,
                "assistant_key": next(
                    d["assistant_key"]
                    for d in manifest["documents"]
                    if d["document_key"] == key
                ),
                "institution_key": manifest["institution"]["institution_key"],
                "chunk_ids": [
                    r["chunk_id"] for r in context if r["document_key"] == key
                ],
            }
            for key in dict.fromkeys(r["document_key"] for r in context)
        ]
    )
    if number == 18:
        sources = sources + copy.deepcopy(sources)
    case["case_digest"] = case_digest(case)
    other = copy.deepcopy(case)
    other.update(
        case_id="RAG-9002",
        question="Another synthetic question?",
        answerability="unanswerable",
    )
    other["expected_behavior"] = {"mode": "abstain", "forbidden_claims": []}
    other["evidence_requirements"] = [group("E1", "adversarial", global_hostile)]
    other["case_digest"] = case_digest(other)
    dataset = {**original, "cases": [case, other]}
    dataset["dataset_digest"] = dataset_digest(dataset)
    identities = {
        "schema_version": 1,
        "dataset_id": dataset["dataset_id"],
        "dataset_version": dataset["dataset_version"],
        "cases": [
            {k: c[k] for k in ("case_id", "case_digest", "split", "status")}
            for c in dataset["cases"]
        ],
    }
    (root / "datasets/v1/cases.json").write_text(
        json.dumps(dataset, ensure_ascii=False), encoding="utf-8"
    )
    (root / "datasets/v1/identities.json").write_text(
        json.dumps(identities, ensure_ascii=False), encoding="utf-8"
    )
    return {
        "artifacts": artifact_spec(root),
        "case_id": case["case_id"],
        "ranking_rows": ranking,
        "context_rows": context,
        "source_rows": sources,
        "response": response,
        "insufficiency_answer": CANONICAL,
        "comparable": comparable,
    }


def first_difference(expected, actual, path="evaluation"):
    """Precise structural field path; never print response/context payloads."""
    if type(expected) is not type(actual):
        return path + ": type"
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            return path + ": keys"
        for key in expected:
            difference = first_difference(expected[key], actual[key], path + "." + key)
            if difference:
                return difference
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            return path + ": length"
        for i, (left, right) in enumerate(zip(expected, actual, strict=True)):
            difference = first_difference(left, right, path + f"[{i}]")
            if difference:
                return difference
    elif expected != actual:
        return path + ": value"
    return None
