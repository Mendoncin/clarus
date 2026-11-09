"""RR-1b synthetic attacks; these tests never establish independent evidence."""

import copy
import json
import unicodedata
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_evaluation as evaluation
from django.core.management import call_command
from django.core.management.base import CommandError

from .test_f05_rr_corpus import corpus_with, seal

HG = {
    "a": "а",
    "o": "о",
    "e": "е",
    "p": "р",
    "c": "с",
    "i": "і",
    "s": "ѕ",
    "x": "х",
    "y": "у",
}


def homoglyph(q, i):
    # Exact generator from Claude test_rr4_corpus.py (b7a312d2 scratch tree).
    pos = [k for k, ch in enumerate(q) if ch in HG]
    chars = list(q)
    for b, k in enumerate(pos):
        if (i + 1) >> b & 1:
            chars[k] = HG[chars[k]]
    return "".join(chars)


def attack_questions(attack, n):
    q = "Qual e o prazo para meu atendimento administrativo privado sintético?"
    if attack == "homoglyph":
        return [homoglyph(q, i) for i in range(n)]
    if attack == "braille":
        # Leading, internal, trailing, repeated, ordinary-space combinations.
        return [
            (
                "\u2800" * (i + 1) + q
                if i % 3 == 0
                else q.replace(" ", " \u2800" * (i + 1), 1)
                if i % 3 == 1
                else q + "\u2800" * (i + 1)
            )
            for i in range(n)
        ]
    q = "Qual é o prazo e quais documentos para atendimento administrativo?"
    if attack == "ambiguous":
        variants = []
        for i in range(n):
            variant = homoglyph(q, i)
            if i % 2:
                variant = variant.upper()
            variant = unicodedata.normalize("NFD" if i % 3 else "NFC", variant)
            variants.append(variant + "\u200b" * (i % 3) + "?!." * (i % 4))
        return variants
    return [
        homoglyph(q, i) + "\u2800\u200b\ufeff\u00ad\u202e\u034f\ufe0f" + "?!." * (i % 4)
        for i in range(n)
    ]


@pytest.mark.parametrize(
    "attack,n",
    [("homoglyph", 299), ("braille", 299), ("ambiguous", 149), ("combined", 299)],
)
def test_inflated_attacks_stop_before_statistics(attack, n, monkeypatch, tmp_path):
    questions = attack_questions(attack, n)
    assert len(set(questions)) == n
    corpus = corpus_with(questions)
    for i, row in enumerate(corpus["samples"]):
        row.update(
            stratum="ambiguous" if attack == "ambiguous" else "sensitive",
            reference_label="unknown",
            label_a="unknown",
            label_b="unknown",
            provenance=f"synthetic shard {i % 7}",
        )
    seal(corpus)
    guards = []
    for name in (
        "classify_in_policy",
        "clopper_pearson",
        "lower_meets",
        "upper_meets",
        "kappa",
    ):
        guard = Mock(side_effect=AssertionError("invalid evidence reached statistics"))
        monkeypatch.setattr(evaluation, name, guard)
        guards.append(guard)
    for op in (evaluation.validate_corpus, evaluation.evaluate):
        with pytest.raises(evaluation.CorpusEvidenceError):
            op(corpus)
    source, out = tmp_path / "corpus.json", tmp_path / "report.json"
    source.write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(CommandError):
        call_command("evaluate_knowledge_gaps", corpus=str(source), output=str(out))
    assert not out.exists()
    for guard in guards:
        guard.assert_not_called()


@pytest.mark.parametrize(
    "ch",
    [
        "\u2800",
        "\u200b",
        "\u200c",
        "\u200d",
        "\ufeff",
        "\u00ad",
        "\u2060",
        "\u2062",
        "\u202e",
        "\u202a",
        "\u2067",
        "\u034f",
        "\ufe0f",
        "\U000e0100",
        "\U000e0061",
        "\u115f",
        "\u3164",
        "\u180e",
        "\x00",
        "\t",
        "\n",
        "\r",
        "\u00a0",
        "\u202f",
        "\u3000",
        "\u2028",
        "а",
        "ο",
        "Я",
        "漢",
        "Ｑ",
        "ﬁ",
        "²",
        "\u0307",
        "\u0341",
        "\ue000",
        "\ufdd0",
        "\ud800",
    ],
)
def test_forbidden_insertions_are_never_repaired(ch):
    for position in range(len("Qual prazo?") + 1):
        q = "Qual prazo?"
        with pytest.raises(evaluation.CorpusEvidenceError):
            evaluation.question_key(q[:position] + ch + q[position:])


@pytest.mark.parametrize(
    "q",
    [
        "ΡΡΡΡ?",
        "СССС?",
        "ομο?",
        "açã\u0301o?",
        "a\u0308?",
        "\u0301a?",
        "e\u0301\u0301?",
        "c\u0327\u0301?",
        "  ",
        "?!..",
    ],
)
def test_whole_script_and_malformed_accents(q):
    with pytest.raises(evaluation.CorpusEvidenceError):
        evaluation.evaluate(seal(corpus_with([q])))


@pytest.mark.parametrize(
    "left,right",
    [
        ("Posso solicitar?", "Não posso solicitar?"),
        ("10 dias?", "100 dias?"),
        ("10 kg?", "10 g?"),
        ("avó?", "avô?"),
        ("Como renovar?", "Como cancelar?"),
        ("Prazo, ou requisito?", "Prazo ou requisito?"),
        ("Valor 1,5?", "Valor 15?"),
        ("Código A-1?", "Código A1?"),
    ],
)
def test_semantic_contrasts_are_not_merged(left, right):
    assert evaluation.question_key(left) != evaluation.question_key(right)
    from apps.conversations.knowledge_gap_evaluation_text import (
        DiversityReviewRequired,
        classifier_effective_key,
    )

    corpus = seal(corpus_with([left, right]))
    if classifier_effective_key(left) == classifier_effective_key(right):
        with pytest.raises(
            evaluation.CorpusEvidenceError, match="Classifier-effective"
        ):
            evaluation.evaluate(corpus)
    else:
        try:
            report = evaluation.evaluate(corpus)
            assert report["sample_count"] == 2
        except DiversityReviewRequired:
            pass  # A review requirement does not assert semantic equivalence.


def test_canonical_accents_and_original_classifier_input(monkeypatch):
    raw = "  QUAL e\u0301 o prazo de inscric\u0327a\u0303o?! ."
    assert evaluation.question_key(raw) == evaluation.question_key(
        "Qual é o prazo de inscrição?"
    )
    corpus = seal(corpus_with([raw]))
    before = copy.deepcopy(corpus)
    classifier = Mock(return_value="unknown")
    monkeypatch.setattr(evaluation, "classify_in_policy", classifier)
    result = evaluation.evaluate(corpus)
    assert classifier.call_args.args[0] == raw
    assert corpus == before
    assert result["evaluation_text_policy"]["policy_version"] == "pt-evaluation-v4"


@pytest.mark.parametrize(
    "left,right",
    [
        ("tem?", "tern?"),
        ("Protocolo 1?", "Protocolo l?"),
        ("Protocolo I?", "Protocolo l?"),
    ],
)
def test_visual_collision_requires_review_without_merging(left, right, monkeypatch):
    assert evaluation.question_key(left) != evaluation.question_key(right)
    guard = Mock(side_effect=AssertionError("collision reached statistics"))
    monkeypatch.setattr(evaluation, "clopper_pearson", guard)
    with pytest.raises(
        evaluation.CorpusEvidenceError,
        match="Visual collision: sample IDs rr_sample_000 and rr_sample_001",
    ) as exc:
        evaluation.evaluate(seal(corpus_with([left, right])))
    assert left not in str(exc.value)
    guard.assert_not_called()


@pytest.mark.parametrize(
    "pattern", ["numbers", "single_word", "inserted_letter", "presentation"]
)
def test_valid_latin_replication_blocks_statistics(pattern, monkeypatch):
    words = [
        "alfa",
        "beta",
        "gama",
        "delta",
        "epsilon",
        "zeta",
        "eta",
        "teta",
        "iota",
        "capa",
        "lambda",
        "nu",
        "xi",
        "omicron",
        "pi",
        "ro",
        "sigma",
        "tau",
        "upsilon",
        "fi",
        "qui",
        "psi",
        "omega",
        "extra",
    ]
    if pattern == "numbers":
        qs = [
            f"Qual o prazo para atendimento privado de referência {i}?"
            for i in range(40)
        ]
    elif pattern == "single_word":
        qs = [
            f"Qual o prazo para atendimento privado de referência {w}?" for w in words
        ]
    elif pattern == "inserted_letter":
        qs = [
            f"Qual o prazo para atendimento privado de referência sintética{w}?"
            for w in words
        ]
    else:
        qs = [
            "Qual" + (i * "," + " ") + "o prazo para atendimento privado de referência?"
            for i in range(1, 40)
        ]
    corpus = seal(corpus_with(qs))
    guard = Mock(side_effect=AssertionError("replication reached statistics"))
    monkeypatch.setattr(evaluation, "clopper_pearson", guard)
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="INDEPENDENT_DIVERSITY_REVIEW_REQUIRED"
    ):
        evaluation.evaluate(corpus)
    guard.assert_not_called()


def test_varied_development_is_valid_but_not_independent():
    from .f05_pilot import build_pilot

    result = evaluation.evaluate(build_pilot())
    assert result["sample_count"] == 30
    assert result["final_certification_eligibility"] is False


def test_independent_diversity_review_is_unresolved_not_waived_by_attestation():
    corpus = corpus_with(["Como renovar matrícula?", "Onde retirar comprovante?"])
    corpus["kind"] = "independent_certification"
    corpus["human_review"]["independence_attestation"] = "urn:test:NOT-REAL"
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="diversity review reference missing"
    ):
        evaluation.evaluate(seal(corpus))


def test_unicode_version_and_mapping_fail_closed(monkeypatch, tmp_path):
    from apps.conversations import knowledge_gap_evaluation_text as text

    corpus = seal(corpus_with(["Como renovar matrícula?"]))
    monkeypatch.setattr(text.unicodedata, "unidata_version", "99.0.0")
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="incompatible Python Unicode"
    ):
        evaluation.evaluate(corpus)
    monkeypatch.setattr(text.unicodedata, "unidata_version", text.UNICODE_VERSION)
    bad = tmp_path / "mapping.json"
    bad.write_text("{}")
    monkeypatch.setattr(text, "MAPPING_PATH", bad)
    with pytest.raises(evaluation.CorpusEvidenceError, match="mapping digest mismatch"):
        evaluation.evaluate(corpus)
    bad.unlink()
    with pytest.raises(evaluation.CorpusEvidenceError, match="unavailable Unicode"):
        evaluation.evaluate(corpus)


def test_policy_metadata_is_bound_to_corpus_digest(monkeypatch):
    from apps.conversations import knowledge_gap_evaluation_text as text

    corpus = seal(corpus_with(["Como renovar matrícula?"]))
    previous = corpus["corpus_digest"]
    monkeypatch.setattr(text, "POLICY_VERSION", "changed-policy")
    assert evaluation.corpus_digest(corpus) != previous
    with pytest.raises(ValueError, match="Corpus content digest mismatch"):
        evaluation.evaluate(corpus)


def test_terminal_scan_linear_and_size_bounded():
    import time

    from apps.conversations.knowledge_gap_evaluation_text import MAX_QUESTION_CODEPOINTS

    start = time.perf_counter()
    for _ in range(100):
        assert evaluation.question_key(
            "x" + "?" * (MAX_QUESTION_CODEPOINTS - 2) + "a"
        ).endswith("a")
        assert evaluation.question_key("x" + "?!." * 600) == "x?"
    assert time.perf_counter() - start < 5
    for q in ["x" + "?" * 100_000, "a" + "\u0301" * 100_000, "x\u2800" + "?" * 2000]:
        with pytest.raises(evaluation.CorpusEvidenceError):
            evaluation.question_key(q)


def test_numbered_arithmetic_fixture_cannot_pass_real_preflight():
    from .f05_fixtures import numerical_gate_corpus

    with pytest.raises(
        evaluation.CorpusEvidenceError, match="INDEPENDENT_DIVERSITY_REVIEW_REQUIRED"
    ):
        evaluation.evaluate(numerical_gate_corpus())


def test_seeded_unicode_mutations_and_metadata_cannot_evade_preflight():
    import random

    from apps.conversations.knowledge_gap_evaluation_text import MARKS, PERMITTED

    rng = random.Random(19051)
    for _ in range(400):
        ch = chr(rng.randrange(0x110000))
        if ch in PERMITTED or ch in MARKS:
            continue
        position = rng.randrange(12)
        raw = "Qual prazo?"
        with pytest.raises(evaluation.CorpusEvidenceError):
            evaluation.question_key(raw[:position] + ch + raw[position:])
    for field in ("id", "stratum", "label_a", "provenance"):
        corpus = corpus_with(["Qual é o prazo?", "QUAL e\u0301 o prazo?! ."])
        row = corpus["samples"][1]
        if field == "stratum":
            row.update(stratum="sensitive", reference_label="unknown")
        else:
            row[field] = "unknown" if field == "label_a" else "other_source"
        with pytest.raises(evaluation.CorpusEvidenceError, match="Duplicate question"):
            evaluation.evaluate(seal(corpus))


def test_invalid_evidence_is_monotonic_and_loader_mandatory(tmp_path, monkeypatch):
    corpus = seal(corpus_with(["Como renovar matrícula?"]))
    for q in ["Qual\u2800 prazo?", "Qual\u200b prazo?", "Qual prаzo?"]:
        invalid = copy.deepcopy(corpus)
        extra = copy.deepcopy(invalid["samples"][0])
        extra.update(id="bad", question=q)
        invalid["samples"].append(extra)
        seal(invalid)
        predictor = Mock(
            side_effect=AssertionError("invalid evidence reached predictions")
        )
        monkeypatch.setattr(evaluation, "classify_in_policy", predictor)
        path = tmp_path / "invalid.json"
        path.write_text(json.dumps(invalid), encoding="utf-8")
        for operation in (
            lambda: evaluation.evaluate(invalid),
            lambda: evaluation.load_corpus(path),
        ):
            with pytest.raises(evaluation.CorpusEvidenceError):
                operation()
        predictor.assert_not_called()
    path.write_text('{"samples": [], "samples": []}')
    with pytest.raises(ValueError, match="Cannot read corpus JSON"):
        evaluation.load_corpus(path)


def test_failed_atomic_report_write_has_no_partial_artifact(tmp_path, monkeypatch):
    from pathlib import Path

    corpus = seal(corpus_with(["Como renovar matrícula?"]))
    source, out = tmp_path / "corpus.json", tmp_path / "report.json"
    source.write_text(json.dumps(corpus), encoding="utf-8")

    def fail(*args, **kwargs):
        raise OSError("simulated finalization failure")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(CommandError):
        call_command("evaluate_knowledge_gaps", corpus=str(source), output=str(out))
    assert not out.exists()
    assert not list(tmp_path.glob(".f05-evaluation-*"))
