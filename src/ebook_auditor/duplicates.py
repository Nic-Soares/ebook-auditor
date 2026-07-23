from __future__ import annotations

from collections import defaultdict

from ebook_auditor.models import BookRecord
from ebook_auditor.normalization import normalize, normalize_author


def _key(record: BookRecord) -> tuple[str, str, str, str]:
    metadata = record.metadata
    title = metadata.title or record.inference.filename_title
    author = "|".join(metadata.authors) or record.inference.author_folder
    return (
        normalize(title),
        normalize_author(author),
        normalize(metadata.series or record.inference.series_folder),
        metadata.series_number or record.inference.series_number,
    )


def mark_duplicates(records: list[BookRecord]) -> int:
    groups: dict[str, list[BookRecord]] = defaultdict(list)
    for record in records:
        if record.sha256:  # sem hash (erro de leitura) não é evidência de duplicata
            groups["hash:" + record.sha256].append(record)
    logical: dict[tuple[str, str, str, str], list[BookRecord]] = defaultdict(list)
    for record in records:
        key = _key(record)
        if key[0] and key[1]:
            logical[key].append(record)
    number = 0
    for candidates in list(groups.values()) + list(logical.values()):
        if len(candidates) < 2:
            continue
        # Reaproveita o grupo de um membro já marcado para não dividir nem contar duas vezes.
        group = next(
            (record.duplicate_group for record in candidates if record.duplicate_group), ""
        )
        if not group:
            number += 1
            group = f"DUP-{number:04d}"
        for record in candidates:
            record.duplicate, record.duplicate_group = True, group
            if "duplicata provável" not in record.problems:
                record.problems.append("duplicata provável")
    return number
