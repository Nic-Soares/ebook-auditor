from __future__ import annotations

from collections import Counter
from pathlib import Path

from ebook_auditor.models import BookRecord


def build_report(records: list[BookRecord]) -> str:
    formats = Counter(record.extension[1:].upper() for record in records)
    status = Counter(record.status for record in records)
    missing = Counter(
        problem for record in records for problem in record.problems if "ausente" in problem
    )
    groups = {record.duplicate_group for record in records if record.duplicate_group}
    hashes = Counter(record.sha256 for record in records if record.sha256)
    exact = sum(1 for occurrences in hashes.values() if occurrences > 1)
    review = [
        record.relative_path for record in records if record.status != "OK" or record.duplicate
    ]
    lines = [
        "RELATÓRIO DE AUDITORIA DE E-BOOKS",
        "",
        f"Arquivos processados: {len(records)}",
        "Por formato: " + (", ".join(f"{k}: {v}" for k, v in sorted(formats.items())) or "nenhum"),
        "Livros distintos estimados: "
        f"{len(records) - sum(1 for r in records if r.duplicate) + len(groups)}",
        f"Metadados completos: {status['OK']}",
        f"Metadados incompletos: {status['INCOMPLETO']}",
        f"Metadados inconsistentes: {status['INCONSISTENTE']}",
        f"Sem metadados: {status['SEM_METADADOS']}",
        f"Erro de leitura: {status['ERRO_DE_LEITURA']}",
        f"Grupos de possíveis duplicatas: {len(groups)}",
        f"Arquivos idênticos pelo hash: {exact}",
        "Campos/problemas mais frequentes: "
        + (", ".join(f"{k} ({v})" for k, v in missing.most_common(10)) or "nenhum"),
        "",
        "ARQUIVOS PARA REVISÃO MANUAL",
    ] + (review or ["Nenhum"])
    return "\n".join(lines) + "\n"


def write_report(records: list[BookRecord], output: Path) -> str:
    report = build_report(records)
    output.write_text(report, encoding="utf-8")
    return report
