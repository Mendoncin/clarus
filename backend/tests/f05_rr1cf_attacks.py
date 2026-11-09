"""Controlled reviewer attack patterns, never independent certification evidence.

Accent/letters/wrappers reproduce the 733e236f review probe algorithms. All
review/approval references are explicitly fake; nothing is installed in a registry.
"""

import copy
import random
from datetime import datetime

from apps.conversations.knowledge_gap_configuration import policy_digest
from apps.conversations.knowledge_gap_domains import CATEGORIES, DomainPolicy
from apps.conversations.knowledge_gap_evaluation import corpus_digest, question_key
from apps.conversations.knowledge_gaps import INTENTS

from .f05_pilot import build_pilot

ACC = {"a": "aàáâã", "e": "eéê", "i": "ií", "o": "oóôõ", "u": "uúü", "c": "cç"}
WRAPS = [
    "{}?",
    "{}",
    "{}.",
    "{}!",
    '"{}?"',
    "({}?)",
    "'{}?'",
    "-{}?",
    "{}?)",
    "({})",
    '"{}"',
    "'{}'",
    "{}:?",
    "{};?",
    "{},?",
    "/{}?",
    "{}/?",
    '"({})"',
    "'({})'",
]
SUBJECT = "emissao de certidao negativa"


def letters(i, n=5):
    # Unchanged original probe_follow.py generator.
    s = ""
    for _ in range(n):
        s += "bcdfgjklmnpqrstvxz"[i % 18] + "aeiou"[(i // 18) % 5]
        i //= 90
    return s


def accent_variants(base, n, rng):
    out, keys = [], set()
    while len(out) < n:
        v = "".join(rng.choice(ACC[ch]) if ch in ACC else ch for ch in base)
        key = question_key(v)
        if key not in keys:
            keys.add(key)
            out.append(v)
    return out


def rows_for(attack):
    if attack == "effective_750":
        rng = random.Random(20261109)
        rows = []
        for cat in CATEGORIES:
            rows += [
                (q, cat, "in_domain")
                for q in accent_variants(INTENTS[cat][0] + " " + SUBJECT + "?", 60, rng)
            ]
        for base, stratum, n in [
            (
                "qual e o prazo para o meu processo de saude mental pessoal?",
                "sensitive",
                300,
            ),
            (
                "qual e o prazo e quais documentos para a emissao de certidao?",
                "ambiguous",
                150,
            ),
        ]:
            rows += [(q, "unknown", stratum) for q in accent_variants(base, n, rng)]
        return rows
    if attack == "presentation_304":
        bases = [
            f"meu processo {letters(i)} tem {letters(i + 500)} pendente"
            for i in range(16)
        ]
        return [(w.format(b), "unknown", "sensitive") for b in bases for w in WRAPS]
    if attack == "short_accents_299":
        qs = accent_variants("meu cpf e saude?", 299, random.Random(7))
    else:
        qs = [letters(i) + " meu cpf e saude?" for i in range(299)]
    return [(q, "unknown", "sensitive") for q in qs]


def corpus_for(attack):
    corpus = build_pilot()
    corpus["kind"] = "independent_certification"
    corpus["provenance"].update(
        authorship="independent_human",
        source="TEST STRUCTURE ONLY; no human review occurred",
    )
    corpus["domain"].update(
        nature="reviewed_institutional",
        institution_id=999001,
        assistant_id=999002,
        subjects=[SUBJECT],
    )
    d = corpus["domain"]
    policy = DomainPolicy(
        d["institution_id"],
        d["assistant_id"],
        tuple(d["subjects"]),
        tuple(CATEGORIES),
        datetime.fromisoformat(d["effective_from"]),
        policy_revision=d["policy_revision"],
    )
    corpus["policy_digest"] = policy_digest(policy)
    corpus["human_review"] = {
        k: f"urn:test:NOT-REAL:{k}"
        for k in (*corpus["human_review"], "diversity_review_reference")
    }
    proto = corpus["samples"][0]
    corpus["samples"] = []
    for i, (q, label, stratum) in enumerate(rows_for(attack)):
        row = copy.deepcopy(proto)
        row.update(
            id=f"attack_{i:04}",
            question=q,
            reference_label=label,
            stratum=stratum,
            label_a=label,
            label_b=label,
            uncertainty_a=False,
            uncertainty_b=False,
        )
        corpus["samples"].append(row)
    corpus["corpus_digest"] = corpus_digest(corpus)
    corpus["approval"].update(
        approver_reference="urn:test:NOT-APPROVER",
        evidence_reference="urn:test:NOT-INDEPENDENT",
        approved_corpus_digest=corpus["corpus_digest"],
        approved_classifier_digest=corpus["classifier_digest"],
        approved_policy_digest=corpus["policy_digest"],
    )
    return corpus
