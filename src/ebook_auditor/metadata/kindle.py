from __future__ import annotations

from pathlib import Path

from ebook_auditor.models import ExtractedMetadata


def read_kindle(path: Path) -> ExtractedMetadata:
    """Valida o cabeçalho PalmDB, evitando atribuir metadados incertos."""
    with path.open("rb") as source:
        header = source.read(96)
    if len(header) < 78:
        raise ValueError("arquivo Kindle truncado")
    return ExtractedMetadata(notes=["metadados Kindle indisponíveis neste arquivo"])
