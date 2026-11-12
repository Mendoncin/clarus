"""Offline adapter of processing.py's pure extraction/normalization semantics.

No production imports: processing imports indexing/models. Equivalence tests compare
the functions on every corpus file, including row-major DOCX table extraction.
"""

import re
import unicodedata
from io import BytesIO

from docx import Document as DocxDocument
from docx.table import Table
from pypdf import PdfReader


def normalize_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw)
    text = text.replace("\r\n", "\n")
    text = re.sub("[\r\u2028\u2029\v\f]", "\n", text)
    text = "".join(
        char
        for char in text
        if char != "\ufeff" and (unicodedata.category(char) != "Cc" or char in "\n\t")
    )
    lines = []
    for line in text.split("\n"):
        line = "".join(
            " " if char == "\t" or unicodedata.category(char) == "Zs" else char
            for char in line
        )
        lines.append(re.sub(" +", " ", line).strip(" "))
    text = re.sub("\n{3,}", "\n\n", "\n".join(lines)).strip()
    return unicodedata.normalize("NFC", text)


def extract_text(data: bytes, format: str) -> str:
    """Return processed_text; extraction failures are corpus incompatibilities.

    Valid inputs follow production exactly. Invalid files fail closed; production's
    storage/retry/encryption error taxonomy is deliberately not reproduced here.
    """
    if format == "txt":
        raw = data.decode("utf-8-sig")
    elif format == "pdf":
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ValueError("encrypted_file")
        raw = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    elif format == "docx":
        document = DocxDocument(BytesIO(data))
        blocks = []
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                blocks.append(
                    "\n".join(cell.text for row in block.rows for cell in row.cells)
                )
            else:
                blocks.append(block.text)
        raw = "\n\n".join(blocks)
    else:
        raise ValueError("unsupported_format")
    return normalize_text(raw)
