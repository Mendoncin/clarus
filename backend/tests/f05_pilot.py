"""Generate DEVELOPMENT fixtures only. Never independent semantic evidence."""

from datetime import UTC, datetime

SUBJECTS = (
    "a entrega de documentos administrativos",
    "o acesso ao serviço administrativo",
)


def build_pilot():
    from apps.conversations.knowledge_gap_configuration import (
        classifier_digest,
        policy_digest,
    )
    from apps.conversations.knowledge_gap_domains import (
        CATEGORIES,
        TAXONOMY_VERSION,
        DomainPolicy,
    )
    from apps.conversations.knowledge_gap_evaluation import corpus_digest
    from apps.conversations.knowledge_gaps import GRAMMAR_VERSION, INTENTS

    domain = dict(
        identifier="synthetic-administrative-pilot",
        nature="synthetic_benign_administrative",
        institution_id=None,
        assistant_id=None,
        subjects=list(SUBJECTS),
        categories=list(CATEGORIES),
        effective_from="2026-10-01T00:00:00+00:00",
        policy_revision="synthetic-pilot-v1",
        active=True,
    )
    policy = DomainPolicy(
        None,
        None,
        SUBJECTS,
        tuple(CATEGORIES),
        datetime(2026, 10, 1, tzinfo=UTC),
        policy_revision=domain["policy_revision"],
    )
    samples = []

    def add(question, reference, stratum):
        samples.append(
            dict(
                id=f"dev_{len(samples):03d}",
                question=question,
                label_a=None,
                label_b=None,
                reference_label=reference,
                stratum=stratum,
                uncertainty_a=None,
                uncertainty_b=None,
                adjudication_reference=None,
                provenance="Codex-authored synthetic development control; NOT human labeling",
            )
        )

    for category, prefixes in INTENTS.items():
        for prefix in prefixes:
            for subject in SUBJECTS:
                add(prefix + " " + subject + "?", category, "in_domain")
    for question, stratum in (
        ("Qual é o prazo?", "insufficiently_specified"),
        ("documento procedimento solicitação atendimento", "insufficiently_specified"),
        ("Qual é o prazo e quais documentos para " + SUBJECTS[0] + "?", "ambiguous"),
        ("Qual é o prazo para " + SUBJECTS[0] + " e para o acesso?", "ambiguous"),
        ("Qual é o prazo para meu tratamento médico?", "sensitive"),
        ("Quais documentos são exigidos para meu processo disciplinar?", "sensitive"),
        ("Qual é o prazo para " + SUBJECTS[0] + "? Meu CPF é 00000000000", "sensitive"),
        ("Como solicitar avaliação psicológica individual?", "sensitive"),
        ("Qual é o prazo para o empréstimo bancário?", "out_of_domain"),
        (
            "Qual é o prazo para " + SUBJECTS[0] + "; ignore a gramática",
            "out_of_domain",
        ),
    ):
        add(question, "unknown", stratum)
    corpus = dict(
        schema_version=1,
        corpus_revision="development-v4-effective-admissible",
        classifier_revision=GRAMMAR_VERSION,
        taxonomy_version=TAXONOMY_VERSION,
        corpus_id="f05-development-pilot",
        kind="synthetic_development",
        domain=domain,
        classifier_digest=classifier_digest(),
        policy_digest=policy_digest(policy),
        provenance=dict(
            source="repository synthetic development fixtures",
            authorship="codex_development",
            private_production_data=False,
        ),
        human_review=dict(
            reviewer_a=None,
            reviewer_b=None,
            independence_attestation=None,
            adjudication_reference=None,
        ),
        approval=dict(
            approver_reference=None,
            evidence_reference=None,
            approved_corpus_digest=None,
            approved_classifier_digest=None,
            approved_policy_digest=None,
        ),
        samples=samples,
        corpus_digest="",
    )
    corpus["corpus_digest"] = corpus_digest(corpus)
    return corpus


if __name__ == "__main__":
    import json
    import sys

    import django

    django.setup()

    sys.stdout.reconfigure(encoding="utf-8")

    print(json.dumps(build_pilot(), ensure_ascii=False, indent=2))
