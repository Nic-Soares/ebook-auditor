from __future__ import annotations

from pathlib import Path

from ebook_auditor.models import ExtractedMetadata


def read_pdf(path: Path) -> ExtractedMetadata:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError("dependência pypdf ausente; instale as dependências do projeto") from error
    reader = PdfReader(path)
    info = reader.metadata or {}
    title = str(info.get("/Title", "") or "").strip()
    author = str(info.get("/Author", "") or "").strip()
    return ExtractedMetadata(
        title=title,
        authors=[author] if author else [],
        publisher=str(info.get("/Producer", "") or ""),
        publication_date=str(info.get("/CreationDate", "") or ""),
        page_count=str(len(reader.pages)),
        has_cover="",
        notes=[] if title or author else ["PDF sem metadados"],
    )
