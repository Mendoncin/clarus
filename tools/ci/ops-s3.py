"""Exercise the unchanged production S3 backend against private TLS Moto."""

from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import django

django.setup()
from apps.documents.source_storage import selected_s3  # noqa: E402

storage = selected_s3()
assert storage is not None
assert "aws_access_key_id" not in storage._options
assert storage._options["verify"] == "/run/clarus/s3-ca.pem"
storage._client.create_bucket(
    Bucket=storage.bucket,
    CreateBucketConfiguration={"LocationConstraint": "sa-east-1"},
)
payload = b"synthetic document content"
digest = sha256(payload).hexdigest()
token = uuid4()
key = f"d/s3/{storage.namespace}/1/1/{uuid4().hex}"
source = SimpleNamespace(
    file=SimpleNamespace(name=key),
    document=SimpleNamespace(institution_id=1),
    document_id=1,
    size=len(payload),
    storage_sha256=digest,
    storage_token=token,
    content_type="text/plain",
)
storage.put(source, BytesIO(payload))
storage.probe(source, 1)
with storage.read(source, 1) as stream:
    assert stream.read() == payload
storage.remove(
    SimpleNamespace(
        key=key,
        institution_id=1,
        document_id=1,
        token=token,
        size=len(payload),
        digest=digest,
    )
)
try:
    storage.probe(source, 1)
except FileNotFoundError:
    pass
else:
    raise AssertionError("deleted object still present")
print(
    "Production S3 backend: private TLS upload, probe, checksum read and deletion passed"
)
