import codecs
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadhandler import FileUploadHandler, StopUpload
from django.core.files.utils import validate_file_name
from django.utils.http import parse_header_parameters
from rest_framework import serializers
from rest_framework.exceptions import ParseError
from rest_framework.parsers import MultiPartParser


class FilenameLengthHandler(FileUploadHandler):
    """Enforce the filename and byte limits before Django stores the file."""

    too_large = False

    def new_file(self, field_name, file_name, *args, **kwargs):
        self.is_document = field_name == "file"
        if self.is_document and len(file_name) > 255:
            raise serializers.ValidationError(
                {"file": ["Filename exceeds 255 characters."]}
            )

    def receive_data_chunk(self, raw_data, start):
        if (
            self.is_document
            and start + len(raw_data) > settings.CLARUS_DOCUMENT_FILE_MAX_SIZE
        ):
            self.too_large = True
            raise StopUpload(connection_reset=True)
        return raw_data

    def file_complete(self, file_size):
        return None


class MultipartEnvelope:
    def __init__(self, stream, boundary):
        self.stream = stream
        self.closing = b"\r\n--" + boundary + b"--"
        self.tail = b""
        self.count = 0
        self.terminated = False

    def read(self, size=-1):
        chunk = self.stream.read(size)
        self.count += len(chunk)
        payload = self.tail + chunk
        self.terminated |= self.closing + b"\r\n" in payload
        self.tail = payload[-len(self.closing) - 2 :]
        return chunk

    def complete(self):
        return self.terminated or self.tail.endswith(self.closing)


class DocumentMultipartParser(MultiPartParser):
    """Do not accept a completed part from an interrupted multipart body."""

    def parse(self, stream, media_type=None, parser_context=None):
        request = parser_context["request"]
        _, params = parse_header_parameters(media_type)
        try:
            boundary = params.get("boundary", "").encode("ascii")
        except UnicodeEncodeError:
            raise ParseError("Invalid multipart boundary.") from None
        envelope = MultipartEnvelope(stream, boundary)
        result = super().parse(envelope, media_type, parser_context)
        limit = next(
            handler
            for handler in request.upload_handlers
            if isinstance(handler, FilenameLengthHandler)
        )
        declared = request.META.get("CONTENT_LENGTH", "")
        if limit.too_large or (
            result.files
            and (
                not envelope.complete()
                or (
                    str(declared).isascii()
                    and str(declared).isdecimal()
                    and envelope.count != int(declared)
                )
            )
        ):
            for _, uploads in result.files.lists():
                for upload in uploads:
                    upload.close()
            if limit.too_large:
                raise serializers.ValidationError(
                    {"file": ["File exceeds maximum upload size."]}
                )
            raise ParseError("Incomplete document upload.")
        return result


class DocumentFileUploadSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=255, allow_empty_file=False)

    def validate_file(self, upload):
        name = upload.name.replace("\\", "/").rsplit("/", 1)[-1]
        try:
            validate_file_name(name)
        except DjangoValidationError:
            raise serializers.ValidationError("Invalid filename.") from None
        if len(name) > 255 or any(ord(char) < 32 for char in name):
            raise serializers.ValidationError("Invalid filename.")
        extension = PurePosixPath(name).suffix.lower()
        formats = settings.CLARUS_DOCUMENT_FILE_FORMATS
        if extension not in formats:
            raise serializers.ValidationError("Unsupported file extension.")
        if upload.content_type not in formats[extension]:
            raise serializers.ValidationError("MIME type does not match extension.")
        if upload.size > settings.CLARUS_DOCUMENT_FILE_MAX_SIZE:
            raise serializers.ValidationError("File exceeds maximum upload size.")
        position = upload.tell()
        try:
            upload.seek(0)
            if extension in (".pdf", ".docx"):
                signature = b"%PDF-" if extension == ".pdf" else b"PK\x03\x04"
                if upload.read(len(signature)) != signature:
                    raise serializers.ValidationError("Invalid file signature.")
            elif extension == ".txt":
                decoder = codecs.getincrementaldecoder("utf-8")()
                while chunk := upload.read(64 * 1024):
                    if b"\x00" in chunk:
                        raise serializers.ValidationError(
                            "Text must not contain NUL bytes."
                        )
                    decoder.decode(chunk)
                decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            raise serializers.ValidationError("Text must be valid UTF-8.") from None
        finally:
            upload.seek(position)
        self.original_name = name
        self.canonical_content_type = formats[extension][0]
        return upload
