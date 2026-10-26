import codecs
from pathlib import PurePosixPath

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadhandler import FileUploadHandler
from django.core.files.utils import validate_file_name
from rest_framework import serializers


class FilenameLengthHandler(FileUploadHandler):
    """Reject long basenames before Django's UploadedFile silently truncates them."""

    def new_file(self, field_name, file_name, *args, **kwargs):
        if field_name == "file" and len(file_name) > 255:
            raise serializers.ValidationError(
                {"file": ["Filename exceeds 255 characters."]}
            )

    def receive_data_chunk(self, raw_data, start):
        return raw_data

    def file_complete(self, file_size):
        return None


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
