from __future__ import annotations

from pathlib import Path

from ebook_auditor.metadata.epub import read_epub
from ebook_auditor.metadata.kindle import read_kindle
from ebook_auditor.metadata.pdf import read_pdf
from ebook_auditor.models import ExtractedMetadata


def extract_metadata(path: Path) -> ExtractedMetadata:
    readers = {".epub": read_epub, ".pdf": read_pdf, ".azw3": read_kindle, ".mobi": read_kindle}
    return readers[path.suffix.lower()](path)
