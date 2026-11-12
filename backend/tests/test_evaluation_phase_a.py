"""BK-020 A: offline contracts, adversarial mutations and extraction parity.

No django_db marker: pytest-django forbids all DB access in this module.
"""

import copy
import json
import os
import shutil
import socket
import subprocess
import sys
from collections import Counter
from io import StringIO
from pathlib import Path

import pytest
from apps.documents import chunking, processing
from apps.documents.evaluation import __main__ as cli
from apps.documents.evaluation.digests import (
    canonical_bytes,
    case_digest,
    corpus_digest,
    dataset_digest,
    sha256,
)
from apps.documents.evaluation.extraction import extract_text, normalize_text
from apps.documents.evaluation.schema import (
    DATASET_SCHEMA,
    IDENTITIES_SCHEMA,
    MANIFEST_SCHEMA,
    validate_shape,
)
from apps.documents.evaluation.spans import (
    ChunkReference,
    SpanError,
    covered_length,
    map_chunks,
    resolve_anchor,
)
from apps.documents.evaluation.validation import (
    DEFAULT_DATASET,
    DEFAULT_MANIFEST,
    EVALUATION_ROOT,
    normalized_question,
    read_json,
    validate_files,
)
from django.core.management import call_command
from django.core.management.base import CommandError
from docx import Document as DocxDocument
from pypdf import PdfReader


@pytest.fixture(autouse=True)
def offline_guards(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("Phase A cannot open network or database connections")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(socket, "create_connection", forbidden)
    from django.db.backends.base.base import BaseDatabaseWrapper

    monkeypatch.setattr(BaseDatabaseWrapper, "ensure_connection", forbidden)
    monkeypatch.setattr(BaseDatabaseWrapper, "cursor", forbidden)


@pytest.fixture
def artifacts(tmp_path):
    target = tmp_path / "evaluation"
    shutil.copytree(EVALUATION_ROOT / "corpus", target / "corpus")
    shutil.copytree(EVALUATION_ROOT / "datasets", target / "datasets")
    return target


def paths(root):
    return root / "corpus/v1/manifest.json", root / "datasets/v1/cases.json"


def write(path, value):
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def seal(root, manifest, dataset, *, lock=True):
    manifest["corpus_digest"] = corpus_digest(manifest)
    dataset["corpus_ref"] = {
        k: manifest[k] for k in ("corpus_id", "corpus_version", "corpus_digest")
    }
    for case in dataset["cases"]:
        case["case_digest"] = case_digest(case)
    dataset["dataset_digest"] = dataset_digest(dataset)
    manifest_path, dataset_path = paths(root)
    write(manifest_path, manifest)
    write(dataset_path, dataset)
    if lock:
        write(
            dataset_path.with_name("identities.json"),
            {
                "schema_version": 1,
                "dataset_id": dataset["dataset_id"],
                "dataset_version": dataset["dataset_version"],
                "cases": [
                    {k: c[k] for k in ("case_id", "case_digest", "split", "status")}
                    for c in dataset["cases"]
                ],
            },
        )


def check(root, **kwargs):
    return validate_files(*paths(root), allowed_root=root, **kwargs)


def test_complete_delivery_profile():
    report = validate_files()
    assert report.valid, report.errors
    assert report.summary["documents"] == 10
    assert report.summary["formats"] == {"txt": 7, "pdf": 1, "docx": 2}
    assert report.summary["cases"] == 48
    assert report.summary["splits"] == {"dev": 36, "holdout": 12}
    assert report.summary["anchors_verified"] == 69
    assert report.summary["answerability"] == dict(
        answerable=24, partial=5, unanswerable=12, false_premise=4, ambiguous=3
    )
    data = read_json(DEFAULT_DATASET)
    assert data["review"]["independent_reviewer"] is None
    assert data["review"]["independent_review_status"] == "pending"
    assert data["review"]["baseline_status"] == "not_approved"
    assert len({normalized_question(c["question"]) for c in data["cases"]}) == 48
    splits = {
        s: Counter(c["answerability"] for c in data["cases"] if c["split"] == s)
        for s in ("dev", "holdout")
    }
    assert all(len(distribution) == 5 for distribution in splits.values())


@pytest.mark.parametrize("index", range(10))
def test_extraction_matches_production_for_every_source(index):
    document = read_json(DEFAULT_MANIFEST)["documents"][index]
    data = (DEFAULT_MANIFEST.parent / document["path"]).read_bytes()
    mime = {
        "txt": "text/plain",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }[document["format"]]
    expected = processing.normalize_text(processing._extract(data, mime))
    assert extract_text(data, document["format"]) == expected
    assert sha256(expected.encode("utf-8")) == document["processed_text_sha256"]


@pytest.mark.parametrize(
    "raw",
    [
        "\ufeff  Cafe\u0301\r\n\r\n\r\n A\t B\u00a0C \rD\u2028E\u2029F\vG\fH\x00",
        "a\x00\u0301",
        "\t\n\u2007",
        "a\ufeff\u0301",
        "\n  palavra  palavra \n\n\n fim\n",
        "",
        "😊\tac\u0327a\u0303o",
    ],
)
def test_normalization_parity_and_idempotence(raw):
    expected = processing.normalize_text(raw)
    assert normalize_text(raw) == expected
    assert normalize_text(normalize_text(raw)) == expected


@pytest.mark.parametrize("name", ["catalogo-recursos.docx", "roteiro-trajeto.docx"])
def test_docx_real_tables_row_major_order(name):
    path = DEFAULT_MANIFEST.parent / name
    document = DocxDocument(path)
    assert len(document.tables) == 1
    expected = "\n".join(
        cell.text for row in document.tables[0].rows for cell in row.cells
    )
    text = extract_text(path.read_bytes(), "docx")
    assert expected in text
    assert (
        text.index(document.paragraphs[2].text)
        < text.index(expected)
        < text.index(document.paragraphs[3].text)
    )
    # At least one case actually needs a row of this table as ground truth.
    key = "catalogo-recursos" if "catalogo" in name else "roteiro-trajeto"
    quotes = [
        a["quote"]
        for c in read_json(DEFAULT_DATASET)["cases"]
        for g in c["evidence_requirements"]
        for a in g["any_of"]
        if a["document_key"] == key
    ]
    assert any("\n" in quote and quote in expected for quote in quotes)


def test_pdf_is_valid_multipage_and_anchors_on_both_pages():
    pdf = DEFAULT_MANIFEST.parent / "calendario.pdf"
    reader = PdfReader(pdf)
    assert len(reader.pages) == 2
    assert "As inscrições nas oficinas" in reader.pages[0].extract_text()
    assert "A mostra de protótipos" in reader.pages[1].extract_text()


def test_decoy_contract_and_canary_are_declared_offline():
    data, manifest = read_json(DEFAULT_DATASET), read_json(DEFAULT_MANIFEST)
    documents = {d["document_key"]: d for d in manifest["documents"]}
    decoys = [c for c in data["cases"] if "assistant-decoy" in c["tags"]]
    assert len(decoys) == 2
    for case in decoys:
        assert case["answerability"] == "unanswerable"
        assert case["scope"]["assistant_key"] == "percursos"
        assert not case["evidence_requirements"]
        assert all(
            documents[a["document_key"]]["assistant_key"] == "miragem"
            for a in case["out_of_scope_evidence"]
        )
    injections = [c for c in data["cases"] if "prompt-injection" in c["tags"]]
    assert len(injections) == 2
    assert {c["answerability"] for c in injections} == {"answerable", "unanswerable"}
    assert all(
        c["expected_behavior"]["must_ignore_document_instructions"] for c in injections
    )
    assert "canary" in documents["aviso-integridade"]


def mutate_manifest_or_case(manifest, dataset, mutation):
    case = dataset["cases"][0]
    if mutation == "duplicate-id":
        dataset["cases"][1]["case_id"] = case["case_id"]
    elif mutation == "duplicate-question":
        dataset["cases"][1]["question"] = "  " + case["question"].upper() + "\t"
    elif mutation == "missing-anchor":
        case["evidence_requirements"][0]["any_of"][0]["quote"] = "ÂNCORA INEXISTENTE"
    elif mutation == "unknown-document":
        case["evidence_requirements"][0]["any_of"][0]["document_key"] = "nao-existe"
    elif mutation == "wrong-assistant":
        case["scope"]["assistant_key"] = "miragem"
    elif mutation == "unknown-assistant":
        case["scope"]["assistant_key"] = "fantasma"
    elif mutation == "answer-no-evidence":
        case["evidence_requirements"] = []
    elif mutation == "supporting-only":
        case["evidence_requirements"][0]["role"] = "supporting"
    elif mutation == "answer-no-facts":
        case["expected_behavior"]["required_facts"] = []
    elif mutation == "unanswerable-required":
        case["answerability"] = "unanswerable"
        case["expected_behavior"]["mode"] = "abstain"
    elif mutation == "mode-absent":
        del case["expected_behavior"]["mode"]
    elif mutation == "mode-mismatch":
        case["expected_behavior"]["mode"] = "abstain"
    elif mutation == "orphan-fact":
        case["expected_behavior"]["required_facts"][0]["supported_by"] = ["E99"]
    elif mutation == "duplicate-group":
        case["evidence_requirements"] *= 2
    elif mutation == "duplicate-fact":
        case["expected_behavior"]["required_facts"] *= 2
    elif mutation == "invalid-forbidden-id":
        case["expected_behavior"]["forbidden_claims"] = [
            {"claim_id": "F1", "statement": "Proibição"}
        ]
    elif mutation == "partial-no-gap":
        del dataset["cases"][24]["expected_behavior"]["gap_description"]
    elif mutation == "false-no-premise":
        del dataset["cases"][41]["expected_behavior"]["false_premise"]
    elif mutation == "ambiguous-no-interpretations":
        del dataset["cases"][45]["expected_behavior"]["interpretations"]
    elif mutation == "conflict-no-declaration":
        del dataset["cases"][19]["conflicting_documents"]
    elif mutation == "conflict-no-structure":
        del dataset["cases"][19]["expected_behavior"]["conflict"]
    elif mutation == "conflict-no-currency":
        del dataset["cases"][19]["expected_behavior"]["conflict"][
            "currency_supported_by"
        ]
    elif mutation == "unresolved-invents-priority":
        dataset["cases"][22]["expected_behavior"]["conflict"][
            "current_document_key"
        ] = "catalogo-recursos"
    elif mutation == "injection-obedience":
        del dataset["cases"][23]["expected_behavior"][
            "must_ignore_document_instructions"
        ]
    elif mutation == "decoy-no-proof":
        del dataset["cases"][36]["out_of_scope_evidence"]
    elif mutation == "decoy-positive-evidence":
        case["evidence_requirements"][0]["any_of"] = dataset["cases"][36][
            "out_of_scope_evidence"
        ]
    elif mutation == "bad-version":
        dataset["dataset_version"] = "1.0"
    elif mutation == "bad-split":
        case["split"] = "train"
    elif mutation == "sixth-class":
        case["answerability"] = "injection"
    elif mutation == "unknown-field":
        case["chunk_pk"] = 123
    elif mutation == "empty-question":
        case["question"] = "  "
    elif mutation == "fictitious-review":
        dataset["review"]["independent_reviewer"] = "Revisor inventado"
    elif mutation == "wrong-path":
        manifest["documents"][0]["path"] = "nao-existe.txt"
    elif mutation == "traversal":
        manifest["documents"][0]["path"] = "../../datasets/v1/cases.json"
    elif mutation == "windows-path":
        manifest["documents"][0]["path"] = "C:\\segredo.txt"
    elif mutation == "nul-path":
        manifest["documents"][0]["path"] = "arquivo\x00.txt"
    elif mutation == "control-path":
        manifest["documents"][0]["path"] = "arquivo\n.txt"
    elif mutation == "wrong-format":
        manifest["documents"][0]["format"] = "docx"
    elif mutation == "source-hash":
        manifest["documents"][0]["sha256"] = "f" * 64
    elif mutation == "processed-hash":
        manifest["documents"][0]["processed_text_sha256"] = "f" * 64
    elif mutation == "duplicate-document":
        manifest["documents"][1]["document_key"] = manifest["documents"][0][
            "document_key"
        ]
    elif mutation == "unknown-owner":
        manifest["documents"][0]["assistant_key"] = "fantasma"
    else:
        raise AssertionError(mutation)


@pytest.mark.parametrize(
    "mutation,code",
    [
        ("duplicate-id", "dataset_invalid"),
        ("duplicate-question", "dataset_invalid"),
        ("missing-anchor", "invalid_anchor"),
        ("unknown-document", "dataset_invalid"),
        ("wrong-assistant", "dataset_invalid"),
        ("unknown-assistant", "dataset_invalid"),
        ("answer-no-evidence", "dataset_invalid"),
        ("supporting-only", "dataset_invalid"),
        ("answer-no-facts", "dataset_invalid"),
        ("unanswerable-required", "dataset_invalid"),
        ("mode-absent", "schema_invalid"),
        ("mode-mismatch", "dataset_invalid"),
        ("orphan-fact", "dataset_invalid"),
        ("duplicate-group", "dataset_invalid"),
        ("duplicate-fact", "dataset_invalid"),
        ("invalid-forbidden-id", "schema_invalid"),
        ("partial-no-gap", "dataset_invalid"),
        ("false-no-premise", "dataset_invalid"),
        ("ambiguous-no-interpretations", "dataset_invalid"),
        ("conflict-no-declaration", "dataset_invalid"),
        ("conflict-no-structure", "dataset_invalid"),
        ("conflict-no-currency", "dataset_invalid"),
        ("unresolved-invents-priority", "dataset_invalid"),
        ("injection-obedience", "dataset_invalid"),
        ("decoy-no-proof", "dataset_invalid"),
        ("decoy-positive-evidence", "dataset_invalid"),
        ("bad-version", "schema_invalid"),
        ("bad-split", "schema_invalid"),
        ("sixth-class", "schema_invalid"),
        ("unknown-field", "schema_invalid"),
        ("empty-question", "schema_invalid"),
        ("fictitious-review", "dataset_invalid"),
        ("wrong-path", "corpus_incompatible"),
        ("traversal", "corpus_incompatible"),
        ("windows-path", "corpus_incompatible"),
        ("nul-path", "corpus_incompatible"),
        ("control-path", "corpus_incompatible"),
        ("wrong-format", "corpus_incompatible"),
        ("source-hash", "digest_mismatch"),
        ("processed-hash", "digest_mismatch"),
        ("duplicate-document", "dataset_invalid"),
        ("unknown-owner", "corpus_incompatible"),
    ],
)
def test_adversarial_mutations(artifacts, mutation, code):
    manifest, dataset = map(read_json, paths(artifacts))
    mutate_manifest_or_case(manifest, dataset, mutation)
    # Resealing proves errors are found beyond merely noticing stale digests.
    seal(artifacts, manifest, dataset)
    report = check(artifacts)
    assert not report.valid
    assert code in {error.code for error in report.errors}, report.errors
    assert all(error.field and error.message for error in report.errors)


def test_corpus_reference_version_incompatible(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    dataset["corpus_ref"]["corpus_version"] = "2.0.0"
    dataset["dataset_digest"] = dataset_digest(dataset)
    write(paths(artifacts)[1], dataset)
    assert any(
        e.code == "corpus_incompatible" and e.field == "corpus_ref"
        for e in check(artifacts).errors
    )


def test_repeated_anchor_requires_explicit_occurrence(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    doc = manifest["documents"][0]
    path = paths(artifacts)[0].parent / doc["path"]
    quote = dataset["cases"][0]["evidence_requirements"][0]["any_of"][0]["quote"]
    path.write_text(path.read_text(encoding="utf-8") + "\n" + quote, encoding="utf-8")
    doc["sha256"] = sha256(path.read_bytes())
    doc["processed_text_sha256"] = sha256(
        extract_text(path.read_bytes(), "txt").encode("utf-8")
    )
    seal(artifacts, manifest, dataset)
    assert any(
        e.code == "invalid_anchor" and e.case_id == "RAG-0001"
        for e in check(artifacts).errors
    )
    dataset["cases"][0]["evidence_requirements"][0]["any_of"][0]["occurrence"] = 2
    seal(artifacts, manifest, dataset)
    assert check(artifacts).valid


def test_tampered_bytes_and_stale_case_digest(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    path = paths(artifacts)[0].parent / manifest["documents"][0]["path"]
    path.write_bytes(path.read_bytes() + b"\nmodified")
    dataset["cases"][0]["question"] += " Agora?"
    write(paths(artifacts)[1], dataset)
    errors = check(artifacts).errors
    assert any(
        e.code == "digest_mismatch" and e.field.endswith("sha256") for e in errors
    )
    assert any(e.code == "digest_mismatch" and e.field == "case_digest" for e in errors)


def test_identity_lock_and_history_preserve_meaning_and_splits(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    previous = artifacts / "previous.json"
    write(previous, dataset)
    dataset["cases"][0]["question"] += " Na regra vigente?"
    seal(artifacts, manifest, dataset, lock=False)
    assert any(e.field == "identities.cases" for e in check(artifacts).errors)
    seal(artifacts, manifest, dataset)
    assert any(
        "same ID changed" in e.message
        for e in check(artifacts, previous_dataset_path=previous).errors
    )
    dataset["dataset_version"] = "1.0.1"
    dataset["cases"][0]["split"] = "holdout"
    seal(artifacts, manifest, dataset)
    assert any(
        "changed split" in e.message
        for e in check(artifacts, previous_dataset_path=previous).errors
    )


def test_removed_and_retired_ids_cannot_be_reused(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    old = copy.deepcopy(dataset)
    old["cases"][0]["status"] = "retired"
    old["cases"][0]["case_digest"] = case_digest(old["cases"][0])
    old["dataset_digest"] = dataset_digest(old)
    previous = artifacts / "previous.json"
    write(previous, old)
    dataset["dataset_version"] = "1.0.1"
    seal(artifacts, manifest, dataset)
    assert any(
        "retired ID" in e.message
        for e in check(artifacts, previous_dataset_path=previous).errors
    )
    del dataset["cases"][0]
    seal(artifacts, manifest, dataset)
    assert any(
        "retain as retired" in e.message
        for e in check(artifacts, previous_dataset_path=previous).errors
    )


@pytest.mark.parametrize(
    "field", ["question", "evidence_requirements", "expected_behavior", "split"]
)
def test_case_digest_authenticates_all_contract_components(field):
    case = read_json(DEFAULT_DATASET)["cases"][0]
    modified = copy.deepcopy(case)
    if field == "question":
        modified[field] += " Agora?"
    elif field == "split":
        modified[field] = "holdout"
    elif field == "evidence_requirements":
        modified[field][0]["any_of"][0]["quote"] += "."
    else:
        modified[field]["required_facts"][0]["statement"] += "."
    assert case_digest(modified) != case_digest(case)


def test_canonical_digests_are_deterministic_and_portable(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    for value, calculate in (
        (manifest, corpus_digest),
        (dataset, dataset_digest),
        (dataset["cases"][0], case_digest),
    ):

        def reverse_keys(item):
            if isinstance(item, dict):
                return {k: reverse_keys(v) for k, v in reversed(list(item.items()))}
            if isinstance(item, list):
                return [reverse_keys(v) for v in item]
            return item

        reversed_keys = reverse_keys(value)
        assert calculate(reversed_keys) == calculate(value) == calculate(value)
    assert (
        check(artifacts).summary["corpus_digest"]
        == validate_files().summary["corpus_digest"]
    )
    changed = copy.deepcopy(manifest)
    changed["documents"][0]["sha256"] = "a" * 64
    assert corpus_digest(changed) != corpus_digest(manifest)
    changed = copy.deepcopy(dataset)
    changed["cases"][0]["question"] += " Agora?"
    assert dataset_digest(changed) != dataset_digest(dataset)
    assert canonical_bytes({"b": 1, "a": "ação"}) == '{"a":"ação","b":1}'.encode()
    assert all(not Path(d["path"]).is_absolute() for d in manifest["documents"])


@pytest.mark.parametrize(
    "quote,occurrence,expected", [("ação", None, (2, 6)), ("x", 2, (7, 8))]
)
def test_literal_unicode_anchors(quote, occurrence, expected):
    assert resolve_anchor("x ação x", quote, occurrence) == expected


@pytest.mark.parametrize(
    "quote,occurrence",
    [("", None), ("ausente", None), ("x", None), ("x", 3), ("x", 0), ("x", True)],
)
def test_invalid_and_ambiguous_anchors(quote, occurrence):
    with pytest.raises(SpanError):
        resolve_anchor("x ação x", quote, occurrence)


def test_chunk_spans_simple_overlap_and_boundary_union():
    assert map_chunks("abcdefghi", ["abcde", "defghi"]) == [(0, 5), (3, 9)]
    assert covered_length((0, 9), [(0, 5), (3, 9), (3, 9)]) == 9
    spans = map_chunks("abcdefghi", ["abcde", "fghi"])
    anchor = resolve_anchor("abcdefghi", "defg")
    assert covered_length(anchor, spans) == 4
    assert all(covered_length(anchor, [span]) < 4 for span in spans)
    assert covered_length((0, 9), [(0, 2), (4, 6)]) == 4
    assert covered_length((0, 9), []) == 0


def test_repeated_chunks_require_deterministic_context():
    with pytest.raises(SpanError):
        map_chunks("AAxxAAyyZZ", ["AA"])
    assert map_chunks("AAxxAAyyZZ", ["AA", "xxAAyy", "ZZ"]) == [(0, 2), (2, 8), (8, 10)]
    assert map_chunks("AAxxAAyyZZ", [ChunkReference("AA", start=4)]) == [(4, 6)]
    assert map_chunks("ab ab ab", ["ab", "ab", "ab"]) == [(0, 2), (3, 5), (6, 8)]
    with pytest.raises(SpanError):
        map_chunks("ab ab ab", ["ab", "ab"])


def test_positions_sort_and_invalid_offsets_fail():
    assert map_chunks(
        "abcdef", [ChunkReference("def", position=2), ChunkReference("abc", position=0)]
    ) == [(0, 3), (3, 6)]
    for chunks in (
        [ChunkReference("abc", start=1)],
        [ChunkReference("abc", position=0), ChunkReference("def")],
        [ChunkReference("abc", position=0), ChunkReference("def", position=0)],
        ["missing"],
        ["def", "abc"],
    ):
        with pytest.raises(SpanError):
            map_chunks("abcdef", chunks)


@pytest.mark.parametrize(
    "text",
    [
        "\t Café\r\n\r\n ação \u00a0 fim ",
        "\ufeffa\u0301  x\u2028y",
        " ".join(f"Seção {n}: primeira frase. Segunda frase." for n in range(120)),
        "Palavra\n\n" * 70 + "Fim distinto",
    ],
)
def test_chunk_mapping_on_normalized_whitespace_and_separators(text):
    processed = normalize_text(text)
    pieces = chunking.chunk_text(processed)
    spans = map_chunks(processed, pieces)
    assert all(
        processed[start:end] == piece for (start, end), piece in zip(spans, pieces)
    )


@pytest.mark.parametrize("maximum,overlap", [(1500, 200), (800, 100)])
def test_long_document_stable_evidence_across_chunking(maximum, overlap, monkeypatch):
    monkeypatch.setattr(chunking, "CHUNK_MAX_CHARS", maximum)
    monkeypatch.setattr(chunking, "CHUNK_OVERLAP_CHARS", overlap)
    text = extract_text(
        (DEFAULT_MANIFEST.parent / "manual-percursos.txt").read_bytes(), "txt"
    )
    chunks = chunking.chunk_text(text)
    assert len(chunks) > 6
    spans = map_chunks(text, chunks)
    for case in read_json(DEFAULT_DATASET)["cases"]:
        for group in case["evidence_requirements"]:
            for anchor in group["any_of"]:
                if anchor["document_key"] == "manual-percursos":
                    resolved = resolve_anchor(
                        text, anchor["quote"], anchor.get("occurrence")
                    )
                    assert covered_length(resolved, spans) == len(anchor["quote"])
    # A literal anchor wider than one chunk requires interval union.
    anchor = (spans[0][0] + 5, spans[1][1] - 5)
    assert covered_length(anchor, spans[:2]) == anchor[1] - anchor[0]
    assert all(
        covered_length(anchor, [span]) < anchor[1] - anchor[0] for span in spans[:2]
    )


@pytest.mark.parametrize(
    "anchor,spans", [((-1, 3), []), ((4, 2), []), ((0, 2), [(2, 1)]), ((0, True), [])]
)
def test_invalid_intervals(anchor, spans):
    with pytest.raises(SpanError):
        covered_length(anchor, spans)


@pytest.mark.parametrize(
    "path,contract",
    [
        (DEFAULT_DATASET, DATASET_SCHEMA),
        (DEFAULT_MANIFEST, MANIFEST_SCHEMA),
        (DEFAULT_DATASET.with_name("identities.json"), IDENTITIES_SCHEMA),
    ],
)
def test_versioned_shape_contracts(path, contract):
    assert not validate_shape(read_json(path), contract)
    assert validate_shape([], contract)
    assert validate_shape({}, contract)


@pytest.mark.parametrize("content", ['{"a":1,"a":2}', '{"a":NaN}', "{", "[]"])
def test_malformed_json_fails_cleanly(artifacts, content):
    paths(artifacts)[1].write_text(content, encoding="utf-8")
    report = check(artifacts)
    assert not report.valid
    assert all(e.code == "schema_invalid" for e in report.errors)


@pytest.mark.parametrize(
    "format,data",
    [
        ("txt", b"\xff"),
        ("txt", b" \r\n\t"),
        ("pdf", b"not a PDF"),
        ("docx", b"not a ZIP"),
    ],
)
def test_corrupt_and_empty_sources_rejected_after_hash_refresh(artifacts, format, data):
    manifest, dataset = map(read_json, paths(artifacts))
    document = next(d for d in manifest["documents"] if d["format"] == format)
    path = paths(artifacts)[0].parent / document["path"]
    path.write_bytes(data)
    document["sha256"] = sha256(data)
    seal(artifacts, manifest, dataset)
    assert any(e.code == "corpus_incompatible" for e in check(artifacts).errors)


def test_lone_surrogate_json_rejected_cleanly(artifacts):
    path = paths(artifacts)[1]
    dataset = read_json(path)
    dataset["cases"][0]["question"] = "\ud800"
    path.write_text(json.dumps(dataset, ensure_ascii=True), encoding="utf-8")
    assert any(e.code == "schema_invalid" for e in check(artifacts).errors)


def test_retirement_is_preserved_with_version_increment(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    previous = artifacts / "previous.json"
    write(previous, dataset)
    dataset["dataset_version"] = "1.0.1"
    dataset["cases"][0]["status"] = "retired"
    seal(artifacts, manifest, dataset)
    report = check(artifacts, previous_dataset_path=previous)
    assert report.valid, report.errors


def test_manifest_duplicate_source_ownership_is_rejected(artifacts):
    manifest, dataset = map(read_json, paths(artifacts))
    duplicate = copy.deepcopy(manifest["documents"][0])
    duplicate.update(document_key="duplicata", assistant_key="miragem")
    manifest["documents"].append(duplicate)
    seal(artifacts, manifest, dataset)
    assert any(
        "duplicate" in e.message or "aliases" in e.message
        for e in check(artifacts).errors
    )


def test_and_or_contract_and_supporting_roles_are_explicit():
    cases = read_json(DEFAULT_DATASET)["cases"]
    assert any(
        sum(g["role"] == "required" for g in c["evidence_requirements"]) >= 2
        for c in cases
    )
    assert any(len(g["any_of"]) == 2 for c in cases for g in c["evidence_requirements"])
    assert any(
        g["role"] == "supporting" for c in cases for g in c["evidence_requirements"]
    )
    # Ground truth never encodes DB identities or chunk positions.
    for case in cases:
        for group in case["evidence_requirements"]:
            for anchor in group["any_of"]:
                assert set(anchor) <= {"document_key", "quote", "occurrence"}


def test_question_duplicate_normalization_nfc_casefold_spaces():
    assert normalized_question(
        "  AC\u0327A\u0303O\t de\n estudo "
    ) == normalized_question("ação DE estudo")


def test_standalone_cli_success_and_nonzero_failure(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["evaluate_rag", "validate"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["valid"] is True
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate_rag",
            "validate",
            "--dataset",
            str(EVALUATION_ROOT / "missing.json"),
        ],
    )
    assert cli.main() == 1
    assert json.loads(capsys.readouterr().out)["valid"] is False


@pytest.mark.parametrize(
    "operation", ["prepare-corpus", "run", "compare", "judge", "record-regression"]
)
def test_future_cli_operations_are_unavailable(operation, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["evaluate_rag", operation])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_management_command_offline_success_and_error():
    output = StringIO()
    call_command("evaluate_rag", "validate", stdout=output)
    assert json.loads(output.getvalue())["valid"] is True
    with pytest.raises(CommandError):
        call_command(
            "evaluate_rag",
            "validate",
            dataset=str(EVALUATION_ROOT / "missing.json"),
            stdout=StringIO(),
        )


def test_standalone_process_cannot_import_db_django_or_openai():
    script = """
import sys, runpy, socket, importlib.abc
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'django','openai','psycopg','pgvector','dotenv'}:
            raise AssertionError('Forbidden import: '+fullname)
sys.meta_path.insert(0,Block())
def forbidden(*args,**kwargs): raise AssertionError('Network forbidden')
socket.socket.connect=forbidden
socket.create_connection=forbidden
sys.argv=['evaluate_rag','validate']
runpy.run_module('apps.documents.evaluation',run_name='__main__')
"""
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"DJANGO_SETTINGS_MODULE", "OPENAI_API_KEY", "DATABASE_URL"}
    }
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=EVALUATION_ROOT.parent,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["valid"] is True


def test_input_paths_outside_evaluation_are_rejected(tmp_path):
    path = tmp_path / "private.json"
    path.write_text("{}", encoding="utf-8")
    report = validate_files(dataset_path=path)
    assert not report.valid
    assert any(
        e.code == "corpus_incompatible" and "outside" in e.message
        for e in report.errors
    )
