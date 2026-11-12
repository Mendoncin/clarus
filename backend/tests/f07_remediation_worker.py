"""Independent-process probe; refuses any database outside disposable namespace."""

import json
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path


def main():
    assert os.environ["DJANGO_SETTINGS_MODULE"] == "config.settings.test"
    assert os.environ["DB_NAME"].startswith("test_clarus_f07")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import django

    django.setup()
    from apps.institutions import cohort_reporting as reporting
    from apps.institutions import privacy
    from django.conf import settings
    from django.db import transaction
    from django.utils import timezone

    from tests.cohort_privacy_fixtures import candidate

    config = json.loads(Path(sys.argv[1]).read_text())
    for suffix, value in config["evidence"].items():
        setattr(settings, "CLARUS_ANALYTICS_INTEGRITY_" + suffix, value)
    settings.CLARUS_ANALYTICS_COHORT_ENABLED = True
    settings.CLARUS_ANALYTICS_ISOLATED_TEST_MODE = True
    settings.CLARUS_ANALYTICS_ACTIVITY_ENABLED = True
    settings.CLARUS_ANALYTICS_COHORT_PROFILE = candidate()
    now = datetime(2027, 2, 9, tzinfo=UTC)
    timezone.now = lambda: now

    original_inputs = reporting.cohort_inputs

    def inputs(**kwargs):
        if config.get("pause_after_intent"):
            print("intent_durable", flush=True)
            assert sys.stdin.readline().strip() == "resume"
        return original_inputs(**kwargs)

    reporting.cohort_inputs = inputs

    def sample(q):
        with open(config["draw_log"], "ab", buffering=0) as stream:
            stream.write(b"sampler\n")
        return 0

    privacy.discrete_laplace = sample
    print("ready", flush=True)
    assert sys.stdin.readline().strip() == "go"
    try:
        with transaction.atomic(durable=True):
            if config.get("operation") == "recover":
                from apps.institutions.ledger_integrity import recover_snapshot

                snapshot = recover_snapshot(
                    institution_id=config["institution"],
                    month=date.fromisoformat(config["month"]),
                    family=config["family"],
                )
            else:
                snapshot = reporting.publish_family(
                    institution_id=config["institution"],
                    month=date.fromisoformat(config["month"]),
                    family=config["family"],
                    now=now,
                )
            if config.get("pause_precommit"):
                print("prepared", flush=True)
                assert sys.stdin.readline().strip() == "commit"
        print(json.dumps({"snapshot": snapshot.pk if snapshot else None}), flush=True)
    except Exception as error:
        print(json.dumps({"error": type(error).__name__}), flush=True)
        raise SystemExit(2) from None


if __name__ == "__main__":
    main()
