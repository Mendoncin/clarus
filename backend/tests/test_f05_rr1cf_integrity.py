"""RR-1c/d/e/f control-flow regressions; no real certification evidence."""

from unittest.mock import Mock

import pytest
from apps.conversations import knowledge_gap_evaluation as evaluation

from .f05_rr1cf_attacks import WRAPS, corpus_for


@pytest.mark.parametrize(
    "attack,n",
    [
        ("effective_750", 750),
        ("presentation_304", 304),
        ("short_accents_299", 299),
        ("short_padding_299", 299),
    ],
)
def test_review_attacks_abort_before_statistics(attack, n, monkeypatch):
    corpus = corpus_for(attack)
    assert len(corpus["samples"]) == n
    assert len({s["question"] for s in corpus["samples"]}) == n
    guards = []
    for name in (
        "classify_in_policy",
        "clopper_pearson",
        "lower_meets",
        "upper_meets",
        "kappa",
    ):
        guard = Mock(side_effect=AssertionError("invalid corpus reached statistics"))
        monkeypatch.setattr(evaluation, name, guard)
        guards.append(guard)
    for operation in (evaluation.validate_corpus, evaluation.evaluate):
        with pytest.raises(evaluation.CorpusEvidenceError):
            operation(corpus)
    for guard in guards:
        guard.assert_not_called()


@pytest.mark.parametrize(
    "attack", ["effective_750", "presentation_304", "short_padding_299"]
)
def test_all_entry_points_share_preflight(attack, monkeypatch, tmp_path):
    import json

    from django.core.management import call_command
    from django.core.management.base import CommandError

    corpus = corpus_for(attack)
    path, out = tmp_path / "corpus.json", tmp_path / "report.json"
    path.write_text(json.dumps(corpus), encoding="utf-8")
    guards = {
        name: Mock(
            side_effect=AssertionError("inadmissible evidence reached statistics")
        )
        for name in (
            "classify_in_policy",
            "clopper_pearson",
            "lower_meets",
            "upper_meets",
            "kappa",
        )
    }
    for name, guard in guards.items():
        monkeypatch.setattr(evaluation, name, guard)
    with pytest.raises(evaluation.CorpusEvidenceError):
        evaluation.load_corpus(path)
    with pytest.raises(CommandError):
        call_command("evaluate_knowledge_gaps", corpus=str(path), output=str(out))
    assert not out.exists()
    for guard in guards.values():
        guard.assert_not_called()


@pytest.mark.parametrize(
    "left,right",
    [
        ("Certidão da avó?", "Certidao da avo."),
        ("Ação pública?", "Acao publica"),
        ("À qual serviço?", "A qual servico?"),
        ("Praça sanitária?", "Praca sanitaria?"),
        ("Pôr inscrição?", "Por inscricao?"),
        ("Atendimento saúde?", "ATENDIMENTO  SAUDE ."),
    ],
)
def test_classifier_effective_collision_without_semantic_claim(left, right):
    from apps.conversations import knowledge_gap_evaluation_text as text
    from apps.conversations import knowledge_gaps as rules

    from .test_f05_rr_corpus import corpus_with, seal

    assert rules.classifier_text(left) == rules.classifier_text(right)
    assert text.classifier_effective_key(left) == text.classifier_effective_key(right)
    with pytest.raises(
        evaluation.CorpusEvidenceError, match="Classifier-effective|Duplicate question"
    ):
        evaluation.validate_corpus(seal(corpus_with([left, right])))


def test_effective_helper_reuses_production_function(monkeypatch):
    from apps.conversations import knowledge_gap_evaluation_text as text
    from apps.conversations import knowledge_gaps as rules

    seen = []

    def actual(q):
        seen.append(q)
        return "exact production sentinel"

    monkeypatch.setattr(rules, "classifier_text", actual)
    assert text.classifier_effective_key("Avó solicita?") == "exact production sentinel"
    assert seen == ["Avó solicita?"]


@pytest.mark.parametrize(
    "terminal,expected",
    [
        ("", "qual prazo"),
        ("?", "qual prazo"),
        (".", "qual prazo"),
        ("!", "qual prazo!"),
        ("??", "qual prazo?"),
        ("?!", "qual prazo?!"),
        ("..", "qual prazo."),
    ],
)
def test_exact_single_terminal_semantics(terminal, expected):
    from apps.conversations.knowledge_gap_evaluation_text import (
        classifier_effective_key,
    )

    assert classifier_effective_key("Qual prazo" + terminal) == expected


def test_classifier_extraction_matches_actual_pre_fix_source():
    import inspect
    import json
    import re
    import unicodedata
    from datetime import UTC, datetime
    from pathlib import Path

    from apps.conversations import knowledge_gaps as rules
    from apps.conversations.knowledge_gap_domains import CATEGORIES, DomainPolicy

    from .f05_pilot import SUBJECTS

    original = json.loads(
        (
            Path(__file__).parent / "fixtures/f05_rr1cf_classifier_baseline.json"
        ).read_text(encoding="utf-8")
    )
    assert (
        inspect.getsource(rules.normalize).strip() == original["functions"]["normalize"]
    )
    namespace = dict(
        re=re,
        unicodedata=unicodedata,
        NORMALIZATION_SPEC=rules.NORMALIZATION_SPEC,
        MAX_QUESTION_LENGTH=rules.MAX_QUESTION_LENGTH,
        TERMINAL_PUNCTUATION=rules.TERMINAL_PUNCTUATION,
        INTENTS=rules.INTENTS,
    )
    exec(
        compile(
            "\n\n".join(original["functions"].values()),
            "recorded_pre_fix_classifier",
            "exec",
        ),
        namespace,
    )
    legacy = namespace["classify_in_policy"]
    policy = DomainPolicy(
        None, None, SUBJECTS, tuple(CATEGORIES), datetime(2026, 10, 1, tzinfo=UTC)
    )
    questions = [None, 1, [], "", "x" * 500, "x" * 501, "avó", "avô"]
    for prefixes in rules.INTENTS.values():
        for prefix in prefixes:
            for subject in SUBJECTS:
                for ending in ("", "?", ".", "!", "??", "?..", " ? ", "\n?"):
                    q = prefix + " " + subject + ending
                    questions.extend(
                        [
                            q,
                            q.upper(),
                            unicodedata.normalize("NFD", q),
                            q + "\u200b",
                            q + "\x00",
                            "(" + q + ")",
                            q + " não",
                        ]
                    )
    for q in questions:
        for p in (policy, None):
            assert rules.classify_in_policy(q, p) == legacy(q, p)


@pytest.mark.parametrize("wrapper", [*WRAPS, '""{}?""', "(((({}?))))", "\"('{}?')\""])
def test_presentation_wrappers_rejected_at_second_record(wrapper):
    from apps.conversations.knowledge_gap_evaluation_text import presentation_key

    from .test_f05_rr_corpus import corpus_with, seal

    base = "Meu processo privado aguarda decisão"
    left, right = base + "?", wrapper.format(base)
    assert presentation_key(left) == presentation_key(right)
    with pytest.raises(
        evaluation.CorpusEvidenceError,
        match="Duplicate question|Classifier-effective|Presentation-equivalent",
    ):
        evaluation.evaluate(seal(corpus_with([left, right])))


def test_presentation_no_nineteen_variant_tolerance():
    from .test_f05_rr_corpus import corpus_with, seal

    corpus = seal(
        corpus_with(
            ["Meu processo aguarda decisão?", '"Meu processo aguarda decisão?"']
        )
    )
    with pytest.raises(evaluation.CorpusEvidenceError, match="Presentation-equivalent"):
        evaluation.evaluate(corpus)


def test_original_304_also_hits_presentation_specific_boundary():
    from .test_f05_rr_corpus import seal

    corpus = corpus_for("presentation_304")
    rows = corpus["samples"]
    rows[0], rows[4] = rows[4], rows[0]
    rows[1], rows[5] = rows[5], rows[1]
    with pytest.raises(evaluation.CorpusEvidenceError, match="Presentation-equivalent"):
        evaluation.evaluate(seal(corpus))


@pytest.mark.parametrize("field", ["id", "label_a", "stratum", "provenance"])
def test_metadata_never_separates_presentation_or_effective_duplicates(field):
    from .test_f05_rr_corpus import corpus_with, seal

    for a, b in [
        ("Certidão privada?", "Certidao privada."),
        ("Documento municipal?", '"Documento municipal?"'),
    ]:
        corpus = corpus_with([a, b])
        row = corpus["samples"][1]
        if field == "stratum":
            row.update(stratum="sensitive", reference_label="unknown")
        else:
            row[field] = "unknown" if field == "label_a" else "other_identifier"
        with pytest.raises(
            evaluation.CorpusEvidenceError,
            match="Classifier-effective|Presentation-equivalent",
        ):
            evaluation.evaluate(seal(corpus))


@pytest.mark.parametrize("length", [2, 3, 4, 5])
@pytest.mark.parametrize("stratum", ["sensitive", "ambiguous", "out_of_domain"])
def test_short_lengths_have_no_diversity_exemption(length, stratum, monkeypatch):
    from apps.conversations.knowledge_gap_evaluation_text import DiversityReviewRequired

    from .f05_rr1cf_attacks import letters
    from .test_f05_rr_corpus import corpus_with, seal

    stem = " ".join(["cadastro", "privado", "pessoal", "restrito"][: length - 1])
    corpus = corpus_with([letters(i) + " " + stem + "?" for i in range(299)])
    for row in corpus["samples"]:
        row.update(stratum=stratum, reference_label="unknown")
    guard = Mock(side_effect=AssertionError("short replicas reached statistics"))
    monkeypatch.setattr(evaluation, "clopper_pearson", guard)
    with pytest.raises(DiversityReviewRequired, match="single-token variation"):
        evaluation.evaluate(seal(corpus))
    guard.assert_not_called()


@pytest.mark.parametrize("reverse", [False, True])
def test_single_insertion_deletion_requires_review(reverse, monkeypatch):
    from apps.conversations.knowledge_gap_evaluation_text import DiversityReviewRequired

    from .test_f05_rr_corpus import corpus_with, seal

    qs = ["Cadastro privado?", "Cadastro privado adicional?"]
    if reverse:
        qs.reverse()
    corpus = seal(corpus_with(qs))
    guard = Mock(side_effect=AssertionError("near duplicates reached statistics"))
    monkeypatch.setattr(evaluation, "clopper_pearson", guard)
    with pytest.raises(
        DiversityReviewRequired, match="insertion/deletion|single-token variation"
    ):
        evaluation.evaluate(corpus)
    guard.assert_not_called()


@pytest.mark.parametrize(
    "q", ["Prazo?", "10?", "R$?", "qual", "", " ".join(["palavra"] * 65)]
)
def test_single_token_and_overlong_signatures_fail_closed(q):
    from apps.conversations.knowledge_gap_evaluation_text import DiversityReviewRequired

    from .test_f05_rr_corpus import corpus_with, seal

    with pytest.raises((DiversityReviewRequired, evaluation.CorpusEvidenceError)):
        evaluation.evaluate(seal(corpus_with([q])))


@pytest.mark.parametrize(
    "left,right",
    [
        ("Posso solicitar?", "Não posso solicitar?"),
        ("10 dias?", "100 dias?"),
        ("10 kg?", "10 g?"),
        ("Como renovar matrícula?", "Como cancelar matrícula?"),
        ("Onde retirar documentos?", "Onde retirar passaporte?"),
        ("Prazo, ou requisito?", "Prazo ou requisito?"),
        ("Código A-1?", "Código A1?"),
        ("Valor 1,5?", "Valor 15?"),
        ("Peso -10 kg?", "Peso 10 kg?"),
        ("10% da taxa?", "10 da taxa?"),
        ("Prazo (hoje)?", "Prazo hoje?"),
    ],
)
def test_substantive_differences_are_never_asserted_exact(left, right):
    import copy

    from apps.conversations import knowledge_gap_evaluation_text as text

    from .test_f05_rr_corpus import corpus_with, seal

    assert text.classifier_effective_key(left) != text.classifier_effective_key(right)
    assert text.presentation_key(left) != text.presentation_key(right)
    corpus = seal(corpus_with([left, right]))
    before = copy.deepcopy(corpus)
    try:
        result = evaluation.evaluate(corpus)
        assert result["sample_count"] == 2
    except text.DiversityReviewRequired:
        pass  # Review is allowed; an exact-equivalence assertion would FAIL here.
    assert corpus == before


def test_varied_corpus_can_reach_statistics_and_preserves_original_input(monkeypatch):
    from apps.conversations import knowledge_gap_evaluation_text as text

    from .f05_pilot import build_pilot

    corpus = build_pilot()
    raw = "  QUAIS documentos sa\u0303o exigidos para a entrega de documentos administrativos ?  "
    corpus["samples"][0]["question"] = raw
    corpus["corpus_digest"] = evaluation.corpus_digest(corpus)
    real = evaluation.classify_in_policy
    predictor = Mock(wraps=real)
    monkeypatch.setattr(evaluation, "classify_in_policy", predictor)
    report = evaluation.evaluate(corpus)
    assert report["sample_count"] == 30
    assert report["final_certification_eligibility"] is False
    assert any(call.args[0] == raw for call in predictor.call_args_list)
    assert corpus["samples"][0]["question"] == raw
    assert report["evaluation_text_policy"] == text.policy_metadata()


def test_effective_guard_is_required_independently_of_other_layers(monkeypatch):
    from .test_f05_rr_corpus import corpus_with, seal

    corpus = seal(corpus_with(["Certidão municipal?", "Certidao municipal."]))
    # Isolate this application-level control for mutation testing. No supported
    # evaluation API exposes these test mocks or returns certifying diagnostics.
    monkeypatch.setattr(evaluation, "presentation_key", lambda q: q)
    monkeypatch.setattr(evaluation, "diversity_preflight", lambda *a, **k: None)
    with pytest.raises(evaluation.CorpusEvidenceError, match="Classifier-effective"):
        evaluation.evaluate(corpus)


def test_single_layer_presentation_rejection_precedes_review(monkeypatch):
    from .test_f05_rr_corpus import corpus_with, seal

    corpus = seal(corpus_with(["Documento privado?", '"Documento privado?"']))
    monkeypatch.setattr(evaluation, "diversity_preflight", lambda *a, **k: None)
    with pytest.raises(evaluation.CorpusEvidenceError, match="Presentation-equivalent"):
        evaluation.evaluate(corpus)


def test_750_mixed_case_spacing_accents_and_terminals_still_have_seven_inputs(
    monkeypatch,
):
    import unicodedata

    from apps.conversations import knowledge_gap_evaluation_text as text

    from .test_f05_rr_corpus import seal

    corpus = corpus_for("effective_750")
    for i, row in enumerate(corpus["samples"]):
        q = row["question"][:-1]
        if i % 2:
            q = q.upper()
        q = q.replace(" ", " " * (i % 3 + 1)) + ("?", ".", "")[i % 3]
        row["question"] = unicodedata.normalize("NFD" if i % 4 else "NFC", q)
    assert len({s["question"] for s in corpus["samples"]}) == 750
    assert (
        len({text.classifier_effective_key(s["question"]) for s in corpus["samples"]})
        == 7
    )
    seal(corpus)
    predictor = Mock(
        side_effect=AssertionError("mixed effective replicas reached classifier")
    )
    monkeypatch.setattr(evaluation, "classify_in_policy", predictor)
    with pytest.raises(evaluation.CorpusEvidenceError, match="Classifier-effective"):
        evaluation.evaluate(corpus)
    predictor.assert_not_called()


@pytest.mark.parametrize(
    "question", ['""O "termo" vale?""', "(10 kg)?", "(10 dias).", "(Prazo) hoje?)"]
)
def test_uncertain_wrappers_require_review_even_without_repetition(
    question, monkeypatch
):
    from apps.conversations.knowledge_gap_evaluation_text import DiversityReviewRequired

    from .test_f05_rr_corpus import corpus_with, seal

    corpus = seal(corpus_with([question]))
    spy = Mock(side_effect=AssertionError("ambiguous presentation reached statistics"))
    monkeypatch.setattr(evaluation, "clopper_pearson", spy)
    with pytest.raises(
        DiversityReviewRequired, match="INDEPENDENT_DIVERSITY_REVIEW_REQUIRED"
    ):
        evaluation.evaluate(corpus)
    assert corpus["samples"][0]["question"] == question
    spy.assert_not_called()


@pytest.mark.parametrize(
    "question", ['O "termo" vale?', "Prazo (hoje)?", "Peso -10 kg?", "10 kg?"]
)
def test_meaningful_internal_punctuation_is_not_globally_rejected(question):
    from .test_f05_rr_corpus import corpus_with, seal

    report = evaluation.evaluate(seal(corpus_with([question])))
    assert report["sample_count"] == 1
    assert report["final_certification_eligibility"] is False
