from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ebook_auditor.models import ExtractedMetadata

PDF_DATE = re.compile(r"D:(\d{4})(\d{2})?(\d{2})?")


def parse_pdf_date(raw: str) -> str:
    """Converte "D:20190101..." em "2019-01-01"; devolve vazio se irreconhecível."""
    match = PDF_DATE.match(raw.strip())
    if not match:
        return ""
    return "-".join(part for part in match.groups() if part)


def read_pdf(path: Path) -> ExtractedMetadata:
    try:
        from pypdf import PdfReader
    except ImportError as error:
        raise RuntimeError(
            "dependência pypdf ausente; instale as dependências do projeto"
        ) from error
    reader = PdfReader(path)
    info: Mapping[str, Any] = reader.metadata or {}
    title = str(info.get("/Title", "") or "").strip()
    author = str(info.get("/Author", "") or "").strip()
    # /Producer é o software gerador do PDF, não a editora; por isso não vira publisher.
    return ExtractedMetadata(
        title=title,
        authors=[author] if author else [],
        publication_date=parse_pdf_date(str(info.get("/CreationDate", "") or "")),
        page_count=str(len(reader.pages)),
        has_cover="",
        notes=[] if title or author else ["PDF sem metadados"],
    )
