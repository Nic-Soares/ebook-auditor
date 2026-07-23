from __future__ import annotations

import re

from ebook_auditor.models import BookRecord
from ebook_auditor.normalization import normalize, normalize_author


def valid_isbn(value: str) -> bool:
    isbn = re.sub(r"[^0-9Xx]", "", value).upper()
    if len(isbn) == 10:
        return (
            all(char.isdigit() for char in isbn[:9])
            and (isbn[-1].isdigit() or isbn[-1] == "X")
            and sum(
                (10 - index) * (10 if char == "X" else int(char)) for index, char in enumerate(isbn)
            )
            % 11
            == 0
        )
    if len(isbn) == 13 and isbn.isdigit():
        return (
            sum(int(char) * (1 if index % 2 == 0 else 3) for index, char in enumerate(isbn)) % 10
            == 0
        )
    return False


def validate(record: BookRecord) -> None:
    metadata, inferred = record.metadata, record.inference
    problems = list(metadata.notes)
    if record.size_bytes == 0:
        problems.append("arquivo vazio")
    if not metadata.title:
        problems.append("título ausente")
    if not metadata.authors:
        problems.append("autor ausente")
    if not metadata.language:
        problems.append("idioma ausente")
    if not metadata.isbn:
        problems.append("ISBN ausente")
    elif not valid_isbn(metadata.isbn):
        problems.append("ISBN inválido")
    title_normalized = normalize(metadata.title)
    if metadata.title and (
        metadata.title.lower().endswith(record.extension)
        or "." + record.extension.lstrip(".") in metadata.title.lower()
    ):
        problems.append("título contendo extensão")
    if metadata.title and title_normalized in {"ebook", "book", "untitled", "sem titulo"}:
        problems.append("título aparentemente genérico")
    if any(normalize(author) in {"unknown", "autor desconhecido"} for author in metadata.authors):
        problems.append("autor definido como Unknown")
    if metadata.title and normalize(metadata.title) == normalize(inferred.filename_title):
        problems.append("metadados contendo apenas o nome do arquivo")
    if (
        metadata.authors
        and inferred.author_folder
        and normalize_author(metadata.authors[0]) != normalize_author(inferred.author_folder)
    ):
        problems.append("autor diferente da pasta")
    if (
        metadata.series
        and inferred.series_folder
        and normalize(metadata.series) != normalize(inferred.series_folder)
    ):
        problems.append("série diferente da pasta")
    if (metadata.series or inferred.series_folder) and not (
        metadata.series_number or inferred.series_number
    ):
        problems.append("número da série ausente")
    record.problems = list(dict.fromkeys(problems))
    core_missing = not metadata.title and not metadata.authors and not metadata.language
    if record.read_error:
        record.status = "ERRO_DE_LEITURA"
    elif core_missing:
        record.status = "SEM_METADADOS"
    elif any(
        item in record.problems
        for item in ("autor diferente da pasta", "série diferente da pasta", "ISBN inválido")
    ):
        record.status = "INCONSISTENTE"
    elif record.problems:
        record.status = "INCOMPLETO"
    else:
        record.status = "OK"
