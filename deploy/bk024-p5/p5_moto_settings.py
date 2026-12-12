"""Isolated settings used by the BK-024 P5 process-level proof."""

import os
import re

from config.settings.document_storage import document_storages

endpoint = os.environ["CLARUS_P5_MOTO_ENDPOINT"]
if (
    not re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", endpoint)
    or os.environ.get("AWS_EC2_METADATA_DISABLED") != "true"
    or os.environ.get("DB_HOST") != "127.0.0.1"
    or os.environ.get("DB_USER") != "clarus_app"
    or os.environ.get("DB_NAME") != "clarus_local"
    or os.environ.get("CLARUS_DOCUMENT_STORAGE") != "filesystem"
):
    raise RuntimeError("The P5 proof requires its disposable local services.")

from local_settings import *  # noqa: E402,F403

STORAGES = document_storages(
    STORAGES,  # noqa: F405
    env={
        "CLARUS_DOCUMENT_STORAGE": "s3",
        "CLARUS_S3_ENDPOINT": endpoint,
        "CLARUS_S3_REGION": "us-east-1",
        "CLARUS_S3_BUCKET": "clarus-p5-moto-proof",
        "CLARUS_S3_CREDENTIALS": "static",
        "CLARUS_S3_ACCESS_KEY_ID": "p5-moto-synthetic-key",
        "CLARUS_S3_SECRET_ACCESS_KEY": "p5-moto-synthetic-secret",
    },
)
