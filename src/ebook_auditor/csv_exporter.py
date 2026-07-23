from __future__ import annotations

import csv
from pathlib import Path

from ebook_auditor.models import BookRecord

COLUMNS = [
    "id",
    "titulo",
    "subtitulo",
    "autores",
    "serie",
    "numero_serie",
    "idioma",
    "editora",
    "data_publicacao",
    "ano_publicacao",
    "isbn",
    "descricao",
    "tags",
    "identificadores",
    "formato",
    "versao_formato",
    "numero_paginas",
    "possui_capa",
    "nome_arquivo",
    "extensao",
    "tamanho_bytes",
    "tamanho_formatado",
    "caminho_relativo",
    "caminho_absoluto",
    "pasta_autor",
    "pasta_serie",
    "data_criacao",
    "data_modificacao",
    "sha256",
    "titulo_arquivo",
    "numero_serie_inferido",
    "status_metadados",
    "problemas_encontrados",
    "possivel_duplicata",
    "grupo_duplicata",
    "erro_leitura",
]

REVIEW_COLUMNS = [
    "arquivo",
    "formato",
    "titulo_atual",
    "autores_atuais",
    "serie_atual",
    "numero_serie_atual",
    "idioma_atual",
    "isbn_atual",
    "problemas_a_corrigir",
    "titulo_sugerido_pelo_nome",
    "autor_sugerido_pela_pasta",
    "serie_sugerida_pela_pasta",
    "numero_serie_sugerido",
    "possivel_duplicata",
]


def _size(size: int) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{size} B"
        value /= 1024
    return f"{size} B"


def _row(index: int, record: BookRecord) -> dict[str, str | int]:
    meta, inferred = record.metadata, record.inference
    return {
        "id": index,
        "titulo": meta.title,
        "subtitulo": meta.subtitle,
        "autores": "|".join(meta.authors),
        "serie": meta.series,
        "numero_serie": meta.series_number,
        "idioma": meta.language,
        "editora": meta.publisher,
        "data_publicacao": meta.publication_date,
        "ano_publicacao": meta.publication_date[:4],
        "isbn": meta.isbn,
        "descricao": meta.description,
        "tags": "|".join(meta.tags),
        "identificadores": "|".join(meta.identifiers),
        "formato": record.extension[1:].upper(),
        "versao_formato": meta.format_version,
        "numero_paginas": meta.page_count,
        "possui_capa": meta.has_cover,
        "nome_arquivo": record.path.name,
        "extensao": record.extension,
        "tamanho_bytes": record.size_bytes,
        "tamanho_formatado": _size(record.size_bytes),
        "caminho_relativo": record.relative_path,
        "caminho_absoluto": str(record.path.resolve()),
        "pasta_autor": inferred.author_folder,
        "pasta_serie": inferred.series_folder,
        "data_criacao": record.created_at,
        "data_modificacao": record.modified_at,
        "sha256": record.sha256,
        "titulo_arquivo": inferred.filename_title,
        "numero_serie_inferido": inferred.series_number,
        "status_metadados": record.status,
        "problemas_encontrados": "|".join(record.problems),
        "possivel_duplicata": "sim" if record.duplicate else "não",
        "grupo_duplicata": record.duplicate_group,
        "erro_leitura": record.read_error,
    }


def export_csv(records: list[BookRecord], output: Path) -> None:
    with output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=COLUMNS, delimiter=";")
        writer.writeheader()
        for index, record in enumerate(records, 1):
            writer.writerow(_row(index, record))


def export_review_csv(records: list[BookRecord], output: Path) -> int:
    review = [record for record in records if record.status != "OK" or record.duplicate]
    with output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=REVIEW_COLUMNS, delimiter=";")
        writer.writeheader()
        for record in review:
            metadata, inferred = record.metadata, record.inference
            writer.writerow(
                {
                    "arquivo": record.relative_path,
                    "formato": record.extension[1:].upper(),
                    "titulo_atual": metadata.title,
                    "autores_atuais": "|".join(metadata.authors),
                    "serie_atual": metadata.series,
                    "numero_serie_atual": metadata.series_number,
                    "idioma_atual": metadata.language,
                    "isbn_atual": metadata.isbn,
                    "problemas_a_corrigir": " | ".join(record.problems),
                    "titulo_sugerido_pelo_nome": inferred.filename_title,
                    "autor_sugerido_pela_pasta": inferred.author_folder,
                    "serie_sugerida_pela_pasta": inferred.series_folder,
                    "numero_serie_sugerido": inferred.series_number,
                    "possivel_duplicata": "sim" if record.duplicate else "não",
                }
            )
    return len(review)
