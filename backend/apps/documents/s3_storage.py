"""Bounded S3 I/O for document sources. Keys never leave the server."""

import base64
import re
from contextlib import closing
from hashlib import sha256
from tempfile import TemporaryFile
from types import SimpleNamespace
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from config.observability.events import emit
from django.conf import settings
from django.core.files.storage import Storage
from django.utils.functional import cached_property

BLOCK = 64 * 1024
PREFIX = "d/s3/"
KEY = re.compile(
    r"d/s3/([0-9a-f]{20})/([1-9][0-9]{0,18})/([1-9][0-9]{0,18})/[0-9a-f]{32}"
)


class StorageIntegrityError(OSError):
    """Storage metadata, ownership or content did not match the database."""


class StorageUnavailable(OSError):
    pass


def upload_digest(upload):
    count = 0
    digest = sha256()
    for chunk in upload.chunks(chunk_size=BLOCK):
        count += len(chunk)
        if count > settings.CLARUS_DOCUMENT_FILE_MAX_SIZE:
            raise ValueError("File exceeds maximum upload size.")
        digest.update(chunk)
    upload.seek(0)
    if count != upload.size or count == 0:
        raise ValueError("Incomplete document upload.")
    return digest.hexdigest()


def _checksum(digest):
    return base64.b64encode(bytes.fromhex(digest)).decode("ascii")


class PrivateDocumentStorage(Storage):
    """Django alias with scoped operations. No public URL or generic writes."""

    def __init__(
        self,
        *,
        bucket,
        region,
        endpoint,
        addressing,
        verify,
        credentials,
        connect_timeout,
        read_timeout,
        put_attempts,
    ):
        self.bucket = bucket
        self.namespace = sha256(f"{endpoint}/{bucket}".encode()).hexdigest()[:20]
        self.put_attempts = put_attempts
        origin = urlsplit(endpoint)
        host = origin.hostname
        self._allowed_origins = {(origin.scheme, host, origin.port)}
        if addressing == "virtual":
            self._allowed_origins.add((origin.scheme, f"{bucket}.{host}", origin.port))
        self._options = {
            "endpoint_url": endpoint,
            "region_name": region,
            "verify": verify,
            "config": Config(
                connect_timeout=connect_timeout,
                read_timeout=read_timeout,
                retries={"mode": "standard", "total_max_attempts": 1},
                s3={"addressing_style": addressing, "use_accelerate_endpoint": False},
                ignore_configured_endpoint_urls=True,
                proxies={},
            ),
            **credentials,
        }

    @cached_property
    def _client(self):
        # A dedicated session avoids credentials cached by other AWS clients.
        client = boto3.session.Session().client("s3", **self._options)
        client.meta.events.register_first("before-send.s3", self._require_origin)
        # Intercept failed responses before botocore's regional retry handler
        # can recursively issue HeadBucket. Only this client has fixed origin.
        client.meta.events.register_first("needs-retry.s3", self._reject_redirect)
        return client

    @staticmethod
    def _reject_redirect(response, operation, **kwargs):
        if response and response[0].status_code >= 300:
            raise ClientError(response[1], operation.name)

    def _require_origin(self, request, **kwargs):
        origin = urlsplit(request.url)
        if (origin.scheme, origin.hostname, origin.port) not in self._allowed_origins:
            raise StorageUnavailable("Document storage endpoint changed.")

    def _validate_key(self, key, institution_id, document_id):
        match = KEY.fullmatch(key)
        if match is None or match.groups() != (
            self.namespace,
            str(institution_id),
            str(document_id),
        ):
            raise StorageIntegrityError("Invalid document source ownership.")

    def _request(self, operation, key, **kwargs):
        try:
            return getattr(self._client, operation)(
                Bucket=self.bucket, Key=key, **kwargs
            )
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0)
            if (
                operation == "head_object"
                and status == 404
                and code in {"404", "NotFound", "NoSuchKey"}
            ):
                # HEAD lacks the XML error body. Confirm via a bounded GET.
                found = self._request("get_object", key, Range="bytes=0-0")
                found["Body"].close()
            if operation == "get_object" and status == 404 and code == "NoSuchKey":
                raise FileNotFoundError("Document object missing.") from None
            if operation == "put_object" and (
                status in {409, 412, 429}
                or 500 <= status < 600
                or code in {"RequestTimeout", "RequestTimeoutException"}
            ):
                return None  # A conditional write or its response may have raced.
            raise StorageUnavailable("Document storage request failed.") from None
        except BotoCoreError:
            if operation == "put_object":
                return None  # Probe the same key before sending another PUT.
            raise StorageUnavailable("Document storage unavailable.") from None

    @staticmethod
    def _match(response, token, size, digest):
        metadata = response.get("Metadata", {})
        if (
            metadata.get("clarus-owner") != token.hex
            or metadata.get("clarus-sha256") != digest
            or response.get("ContentLength") != size
        ):
            raise StorageIntegrityError("Document object metadata mismatch.")

    def put(self, source, upload):
        key = source.file.name
        self._validate_key(key, source.document.institution_id, source.document_id)
        checksum = _checksum(source.storage_sha256)
        for attempt in range(self.put_attempts):
            upload.seek(0)
            result = self._request(
                "put_object",
                key,
                Body=upload,
                ContentLength=source.size,
                ContentType=source.content_type,
                IfNoneMatch="*",
                ChecksumSHA256=checksum,
                Metadata={
                    "clarus-owner": source.storage_token.hex,
                    "clarus-sha256": source.storage_sha256,
                },
            )
            if result is not None and result.get("ChecksumSHA256") == checksum:
                return
            try:
                confirmed = self._request("head_object", key, ChecksumMode="ENABLED")
            except FileNotFoundError:
                if result is None and attempt + 1 < self.put_attempts:
                    emit(
                        "storage.operation",
                        component="documents",
                        outcome="retry",
                        storage_action="upload",
                        institution_id=source.document.institution_id,
                        document_id=source.document_id,
                        error_code="storage_unavailable",
                    )
                    continue
                raise StorageUnavailable(
                    "Document write could not be confirmed."
                ) from None
            self._match(
                confirmed, source.storage_token, source.size, source.storage_sha256
            )
            if confirmed.get("ChecksumSHA256") != checksum:
                # Some compatible endpoints omit the checksum response on HEAD.
                with self.read(source, source.document.institution_id):
                    pass
            return

    def probe(self, source, institution_id):
        key = source.file.name
        self._validate_key(key, institution_id, source.document_id)
        result = self._request("head_object", key)
        self._match(result, source.storage_token, source.size, source.storage_sha256)

    def read(self, source, institution_id, *, etag=None):
        key = source.file.name
        self._validate_key(key, institution_id, source.document_id)
        if not 0 < source.size <= settings.CLARUS_DOCUMENT_FILE_MAX_SIZE:
            raise StorageIntegrityError("Document size exceeds source bounds.")
        result = self._request("get_object", key, **({"IfMatch": etag} if etag else {}))
        count = 0
        digest = sha256()
        stream = None
        try:
            with closing(result["Body"]) as body:
                self._match(
                    result, source.storage_token, source.size, source.storage_sha256
                )
                stream = TemporaryFile(mode="w+b")
                for chunk in body.iter_chunks(chunk_size=BLOCK):
                    count += len(chunk)
                    if count > source.size:
                        raise StorageIntegrityError(
                            "Document object exceeded accepted size."
                        )
                    digest.update(chunk)
                    stream.write(chunk)
            if count != source.size or digest.hexdigest() != source.storage_sha256:
                raise StorageIntegrityError("Document object checksum mismatch.")
            stream.seek(0)
            return stream
        except BotoCoreError:
            if stream is not None:
                stream.close()
            raise StorageUnavailable("Document stream interrupted.") from None
        except BaseException:
            if stream is not None:
                stream.close()
            raise

    def remove(self, cleanup):
        key = cleanup.key
        self._validate_key(key, cleanup.institution_id, cleanup.document_id)
        result = self._request("head_object", key)
        if result.get("Metadata", {}).get(
            "clarus-owner"
        ) != cleanup.token.hex or not result.get("ETag"):
            raise StorageIntegrityError("Document cleanup ownership mismatch.")
        if not cleanup.size or not cleanup.digest:
            raise StorageIntegrityError("Cleanup has no verified source fingerprint.")
        self._match(result, cleanup.token, cleanup.size, cleanup.digest)
        # A version ID means an ordinary DELETE would leave the payload retained.
        if result.get("VersionId") not in (None, "null"):
            raise StorageUnavailable("Document cleanup requires an unversioned bucket.")
        source = SimpleNamespace(
            file=SimpleNamespace(name=key),
            document_id=cleanup.document_id,
            size=cleanup.size,
            storage_token=cleanup.token,
            storage_sha256=cleanup.digest,
        )
        with self.read(source, cleanup.institution_id, etag=result["ETag"]):
            pass
        deleted = self._request("delete_object", key, IfMatch=result["ETag"])
        if deleted.get("ResponseMetadata", {}).get("HTTPStatusCode") != 204:
            raise StorageUnavailable("Unconfirmed document deletion.")
