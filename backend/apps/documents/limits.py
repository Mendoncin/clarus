"""Approved content bounds and proportional parser resource guards (BK-021)."""

MAX_TEXT_CHARS = 2_000_000
MAX_PDF_PAGES = 500
MAX_DOCUMENT_CHUNKS = 1_500
# Technical allocation guards, not product quotas. ZIP is checked before XML parsing.
MAX_DOCX_PART_BYTES = 16 * 1024 * 1024
MAX_DOCX_EXPANDED_BYTES = 32 * 1024 * 1024
MAX_DOCX_PARTS = 2_048
MAX_PDF_PAGE_STREAM_BYTES = 8 * 1024 * 1024
MAX_PDF_STREAM_BYTES = 32 * 1024 * 1024


class DocumentProcessingError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def check_text(text):
    if len(text) > MAX_TEXT_CHARS:
        raise DocumentProcessingError("content_too_large")
    return text


def check_chunks(chunks):
    if len(chunks) > MAX_DOCUMENT_CHUNKS:
        raise DocumentProcessingError("content_too_large")
    return chunks


def bounded_join(parts, separator):
    result = []
    size = 0
    for part in parts:
        size += len(part) + (len(separator) if result else 0)
        if size > MAX_TEXT_CHARS:
            raise DocumentProcessingError("content_too_large")
        result.append(part)
    return separator.join(result)
