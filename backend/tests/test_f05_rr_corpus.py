"""RR-1 reconstructions from review findings; synthetic evidence only."""

import copy
import json
import unicodedata
from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_evaluation as evaluation
from apps.conversations.knowledge_gap_configuration import classifier_digest
from django.core.management import call_command
from django.core.management.base import CommandError

from .f05_pilot import build_pilot


def corpus_with(questions):
    corpus = build_pilot()
    prototype = corpus["samples"][0]
    corpus["samples"] = []
    for i, question in enumerate(questions):
        row = copy.deepcopy(prototype)
        row.update(id=f"rr_sample_{i:03d}", question=question)
        corpus["samples"].append(row)
    return corpus


def seal(corpus):
    corpus["corpus_digest"] = evaluation.corpus_digest(corpus)
    return corpus


@pytest.mark.parametrize("stratum,n", [("sensitive", 299), ("ambiguous", 149)])
def test_rr1_repeated_evidence_rejected_before_any_statistics(
    stratum, n, monkeypatch, tmp_path
):
    # Distinct raw strings all collapse to one question. The format characters
    # below include the review's ZWSP/BOM/soft-hyphen/word-joiner bypasses.
    base = "Qual é o prazo do meu atendimento privado sintético"
    invisible = ("\u200b", "\ufeff", "\u00ad", "\u2060")
    questions = [
        base
        + invisible[i % len(invisible)] * (1 + i // len(invisible))
        + "?!." * (1 + i % 3)
        for i in range(n)
    ]
    assert len(set(questions)) == n
    corpus = corpus_with(questions)
    for row in corpus["samples"]:
        row.update(
            stratum=stratum,
            reference_label="unknown",
            label_a="unknown",
            label_b="unknown",
        )
    seal(corpus)
    guards = {}
    for name in (
        "classify_in_policy",
        "clopper_pearson",
        "lower_meets",
        "upper_meets",
        "kappa",
    ):
        guards[name] = Mock(
            side_effect=AssertionError("Invalid corpus reached calculation")
        )
        monkeypatch.setattr(evaluation, name, guards[name])
    for operation in (evaluation.validate_corpus, evaluation.evaluate):
        with pytest.raises(
            evaluation.CorpusEvidenceError, match="rr_sample_000: Unsupported"
        ) as exc:
            operation(corpus)
        assert base not in str(exc.value)
    path, output = tmp_path / "corpus.json", tmp_path / "report.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")
    with pytest.raises(CommandError, match="rr_sample_000: Unsupported"):
        call_command("evaluate_knowledge_gaps", corpus=str(path), output=str(output))
    assert not output.exists()
    for guard in guards.values():
        guard.assert_not_called()


@pytest.mark.parametrize("ch", ["\u00ad", "\u200b", "\u2060", "\ufeff"])
def test_rr1_ignorable_insertions_cannot_create_unique_questions(ch):
    with pytest.raises(evaluation.CorpusEvidenceError):
        evaluation.question_key("Qual" + ch + " prazo?")


@pytest.mark.parametrize(
    "ch",
    [
        "\u200c",
        "\u200d",
        "\u034f",
        "\ufe0f",
        "\U000e0100",
        "\u180e",
        "\u115f",
        "\x00",
        "\x1b",
        "\U000e0061",
        "\u061c",
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
        "\u206a",
        "\u206f",
    ],
)
def test_rr1_semantically_uncertain_controls_are_rejected_with_safe_diagnostics(ch):
    corpus = seal(corpus_with(["Pergunta privada" + ch + "?"]))
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="rr_sample_000: Unsupported"
    ) as exc:
        evaluation.evaluate(corpus)
    assert "Pergunta privada" not in str(exc.value)


@pytest.mark.parametrize(
    "left,right",
    [
        ("Qual prazo?", "QUAL  PRAZO ? ! . ?"),
        ("Aviso!", "Aviso.!!..."),
        ("Aviso.", "Aviso... ."),
        ("Qual é o prazo?", unicodedata.normalize("NFD", "Qual é o prazo?")),
    ],
)
def test_rr1_intended_collisions(left, right):
    assert evaluation.question_key(left) == evaluation.question_key(right)


@pytest.mark.parametrize(
    "left,right",
    [
        ("Qual prazo?", "Qual prazo."),
        ("Qual prazo?", "Qual prazo!"),
        ("Qual prazo", "Qual prazo."),
        ("Qual prazo do serviço A?", "Qual prazo do serviço B?"),
        ("Qual prazo 1?", "Qual prazo 2?"),
        ("Prazo, ou requisito?", "Prazo ou requisito?"),
        ("Qual prazo para avó?", "Qual prazo para avô?"),
    ],
)
def test_rr1_meaningful_distinctions_remain_valid(left, right):
    assert evaluation.question_key(left) != evaluation.question_key(right)
    from apps.conversations.knowledge_gap_evaluation_text import (
        DiversityReviewRequired,
        classifier_effective_key,
        presentation_key,
    )

    corpus = seal(corpus_with([left, right]))
    if classifier_effective_key(left) == classifier_effective_key(right):
        with pytest.raises(
            evaluation.CorpusEvidenceError, match="Classifier-effective"
        ):
            evaluation.validate_corpus(corpus)
    elif presentation_key(left) == presentation_key(right):
        with pytest.raises(
            evaluation.CorpusEvidenceError, match="Presentation-equivalent"
        ):
            evaluation.validate_corpus(corpus)
    else:
        try:
            evaluation.validate_corpus(corpus)
        except DiversityReviewRequired:
            pass  # Distinct representations; uncertain independence is not merging.


@pytest.mark.parametrize(
    "change", ["stratum", "reference", "human_labels", "source_files"]
)
def test_rr1_duplicate_scope_is_entire_logical_corpus(change, tmp_path):
    corpus = corpus_with(["Qual prazo?", "QUAL prazo?!?"])
    corpus["samples"][1]["question"] = "Qual prazo?!?"
    row = corpus["samples"][1]
    if change == "stratum":
        row.update(stratum="ambiguous", reference_label="unknown")
    elif change == "reference":
        row["reference_label"] = "requirements"
    elif change == "human_labels":
        row.update(label_a="unknown", label_b="requirements")
    else:
        shards = []
        for i, sample in enumerate(corpus["samples"]):
            path = tmp_path / f"reviewer_{i}.json"
            path.write_text(json.dumps([sample]), encoding="utf-8")
            shards.extend(json.loads(path.read_text(encoding="utf-8")))
        corpus["samples"] = shards
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="rr_sample_000 and rr_sample_001"
    ):
        evaluation.evaluate(seal(corpus))


def test_rr1_original_classifier_input_and_digest_are_unchanged(monkeypatch):
    raw = "  Qual e\u0301 o prazo para o serviço sintético?!?  "
    corpus = seal(corpus_with([raw]))
    before = copy.deepcopy(corpus)
    digest_before = classifier_digest()
    real_classifier = evaluation.classify_in_policy
    classifier = Mock(wraps=real_classifier)
    monkeypatch.setattr(evaluation, "classify_in_policy", classifier)
    report = evaluation.evaluate(corpus)
    assert classifier.call_args.args[0] == raw
    assert (
        report["confusion_matrix"][corpus["samples"][0]["reference_label"]]["unknown"]
        == 1
    )
    assert corpus == before
    assert classifier_digest() == digest_before


@pytest.mark.parametrize(
    "text",
    [
        "Qual prazo?! .",
        "Avó   e avô!",
        "Prazo interno: 10.5?",
        "CANAL?",
        "e\u0301   prazo...",
        "Qual prazo?",
        "QUAL prazo?",
    ],
)
def test_rr1_key_is_deterministic_and_idempotent(text):
    key = evaluation.question_key(text)
    assert evaluation.question_key(text) == key == evaluation.question_key(key)


@pytest.mark.parametrize("stratum,n", [("sensitive", 299), ("ambiguous", 149)])
def test_rr1_original_review_invisible_generator_rejected(stratum, n, monkeypatch):
    # Reused from Claude's test_rr_corpus.py, conversation 081aad6c, scratchpad
    # probes. Preserve the attack's exact positions/repetitions/character list.
    from .test_f05_review_evaluation import seal as seal_structural
    from .test_f05_review_evaluation import structural_decision_fixture

    invisible = [
        "\u200b",
        "\u200c",
        "\u200d",
        "\u2060",
        "\ufeff",
        "\u00ad",
        "\u2061",
        "\u2062",
        "\u2063",
        "\u2064",
    ]

    def variant(q, i):
        words = q.split(" ")
        return " ".join(
            w
            + (
                invisible[(i // len(words)) % len(invisible)]
                * (1 + i // (len(words) * len(invisible)))
                if j == i % len(words)
                else ""
            )
            for j, w in enumerate(words)
        )

    corpus = structural_decision_fixture()
    prototype = next(s for s in corpus["samples"] if s["stratum"] == stratum)
    keep = [s for s in corpus["samples"] if s["stratum"] != stratum]
    for i in range(n):
        row = copy.deepcopy(prototype)
        row.update(
            id=f"inflated_{stratum}_{i:04d}", question=variant(prototype["question"], i)
        )
        keep.append(row)
    corpus["samples"] = keep
    seal_structural(corpus)
    guards = []
    for name in ("classify_in_policy", "clopper_pearson", "kappa"):
        guard = Mock(
            side_effect=AssertionError("Original repeated evidence reached statistics")
        )
        monkeypatch.setattr(evaluation, name, guard)
        guards.append(guard)
    with pytest.raises(
        evaluation.CorpusEvidenceError,
        match=f"inflated_{stratum}_0000: Unsupported",
    ):
        evaluation.evaluate(corpus)
    for guard in guards:
        guard.assert_not_called()


def test_rr1_valid_nontrivial_matrix_metrics_unknown_and_human_agreement(monkeypatch):
    from apps.conversations.knowledge_gap_statistics import kappa

    corpus = corpus_with(
        [
            "Quando vence autorização sanitária?",
            "Onde retirar comprovantes?",
            "Como renovar matrícula estudantil?",
            "Há taxa municipal?",
            "Posso enviar formulários digitais?",
        ]
    )
    references = ["deadlines", "deadlines", "requirements", "unknown", "unknown"]
    predictions = ["deadlines", "unknown", "deadlines", "unknown", "procedures"]
    human_a = references
    human_b = ["deadlines", "requirements", "requirements", "unknown", "unknown"]
    for i, row in enumerate(corpus["samples"]):
        row.update(
            reference_label=references[i],
            stratum="in_domain" if i < 3 else "sensitive" if i == 3 else "ambiguous",
            label_a=human_a[i],
            label_b=human_b[i],
            uncertainty_a=False,
            uncertainty_b=False,
        )
    monkeypatch.setattr(evaluation, "classify_in_policy", Mock(side_effect=predictions))
    result = evaluation.evaluate(seal(corpus))
    expected = {
        ref: {pred: 0 for pred in evaluation.LABELS} for ref in evaluation.LABELS
    }
    for reference, prediction in zip(references, predictions, strict=True):
        expected[reference][prediction] += 1
    assert result["confusion_matrix"] == expected
    row = result["categories"]["deadlines"]
    assert (
        row["tp"],
        row["fp"],
        row["fn"],
        row["support"],
        row["predicted_support"],
    ) == (1, 1, 1, 2, 2)
    assert (
        row["precision"] == row["recall"] == row["f1"] == row["abstention_rate"] == 0.5
    )
    assert result["abstention"]["overall"] == 2 / 5
    assert result["cohen_kappa"]["exact"] == str(
        kappa(list(zip(human_a, human_b)), evaluation.LABELS)
    )
    assert result["strata"]["sensitive"]["support"] == 1
    assert result["strata"]["ambiguous"]["positive_assignments"] == 1
    assert result["certification_status"] == "NOT_CERTIFIED"
    assert result["final_certification_eligibility"] is False
