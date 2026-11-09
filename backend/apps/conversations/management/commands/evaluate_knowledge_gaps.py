"""Internal offline evaluation only; no ORM queries, writes or remote providers."""

import json
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from django.core.management.base import BaseCommand, CommandError

from apps.conversations.knowledge_gap_evaluation import (
    CorpusEvidenceError,
    evaluate,
    load_corpus,
)


class Command(BaseCommand):
    help = "Evaluate an explicit offline corpus; never certify or enable publication."

    def add_arguments(self, parser):
        parser.add_argument("--corpus", required=True)
        parser.add_argument("--output", required=True)
        parser.add_argument("--evaluated-at")
        parser.add_argument("--institution-id", type=int)
        parser.add_argument("--assistant-id", type=int)
        parser.add_argument("--utility")
        parser.add_argument("--adversarial")

    def handle(self, *args, **options):
        try:
            instant = (
                datetime.fromisoformat(options["evaluated_at"])
                if options["evaluated_at"]
                else None
            )
            if instant is not None and instant.tzinfo is None:
                raise ValueError("Evaluation timestamp requires an explicit UTC offset")
            from apps.conversations.knowledge_gap_census import (
                evaluate_evidence,
                load_evidence_json,
            )
            from apps.conversations.knowledge_gap_domains import domain_policy

            def read_json(path):
                source = Path(path)
                if source.stat().st_size > 16_000_000:
                    raise ValueError("Evaluation input too large")
                return load_evidence_json(source.read_text(encoding="utf-8"))

            corpus = read_json(options["corpus"])
            if isinstance(corpus, dict) and corpus.get("schema_version") == 2:
                policy = domain_policy(
                    institution_id=options["institution_id"],
                    assistant_id=options["assistant_id"],
                )
                if policy is None or instant is not None:
                    raise ValueError(
                        "Census requires the current policy; timestamps are legacy-only"
                    )
                report = evaluate_evidence(
                    corpus,
                    policy,
                    utility=read_json(options["utility"])
                    if options["utility"]
                    else None,
                    adversarial=read_json(options["adversarial"])
                    if options["adversarial"]
                    else None,
                )
            else:
                if any(
                    options[k] is not None
                    for k in (
                        "institution_id",
                        "assistant_id",
                        "utility",
                        "adversarial",
                    )
                ):
                    raise ValueError("Census options cannot modify legacy evaluation")
                report = evaluate(load_corpus(options["corpus"]), evaluated_at=instant)
            output = Path(options["output"])
            temporary = None
            try:
                # Invalid evidence never opens the output. Publish a complete
                # offline report atomically; a failed write leaves no partial
                # artifact that could be mistaken for accepted evidence.
                with NamedTemporaryFile(
                    mode="w",
                    encoding="utf-8",
                    dir=output.parent,
                    prefix=".f05-evaluation-",
                    suffix=".tmp",
                    delete=False,
                ) as handle:
                    temporary = Path(handle.name)
                    handle.write(
                        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2)
                        + "\n"
                    )
                temporary.replace(output)
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        except CorpusEvidenceError as exc:
            raise CommandError(f"{exc}; no certification performed.") from None
        except (ValueError, TypeError, KeyError, OSError):
            raise CommandError(
                "Invalid or incompatible evaluation corpus/output; no certification performed."
            ) from None
        self.stdout.write(report["notice"])
        self.stdout.write("certification=NOT_CERTIFIED; production_release=DISABLED")
