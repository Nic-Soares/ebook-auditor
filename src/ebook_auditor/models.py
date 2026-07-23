from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(slots=True)
class ExtractedMetadata:
    title: str = ""
    subtitle: str = ""
    authors: list[str] = field(default_factory=list)
    series: str = ""
    series_number: str = ""
    language: str = ""
    publisher: str = ""
    publication_date: str = ""
    isbn: str = ""
    description: str = ""
    tags: list[str] = field(default_factory=list)
    identifiers: list[str] = field(default_factory=list)
    format_version: str = ""
    page_count: str = ""
    has_cover: str = ""
    notes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Inference:
    filename_title: str = ""
    author_folder: str = ""
    series_folder: str = ""
    series_number: str = ""


@dataclass(slots=True)
class BookRecord:
    path: Path
    root: Path
    metadata: ExtractedMetadata = field(default_factory=ExtractedMetadata)
    inference: Inference = field(default_factory=Inference)
    size_bytes: int = 0
    created_at: str = ""
    modified_at: str = ""
    sha256: str = ""
    status: str = "SEM_METADADOS"
    problems: list[str] = field(default_factory=list)
    duplicate: bool = False
    duplicate_group: str = ""
    read_error: str = ""

    @property
    def extension(self) -> str:
        return self.path.suffix.lower()

    @property
    def relative_path(self) -> str:
        return str(self.path.relative_to(self.root))
