from __future__ import annotations

import argparse
import logging
import os
from pathlib import Path

from ebook_auditor.correction import correct
from ebook_auditor.csv_exporter import export_csv, export_review_csv
from ebook_auditor.duplicates import mark_duplicates
from ebook_auditor.organizer import organize
from ebook_auditor.report import write_report
from ebook_auditor.scanner import scan


def parser() -> argparse.ArgumentParser:
    app = argparse.ArgumentParser(
        prog="ebook-auditor", description="Audita uma biblioteca de e-books sem modificá-la."
    )
    sub = app.add_subparsers(dest="command", required=True)
    command = sub.add_parser("scan", help="varre a biblioteca")
    command.add_argument("root", type=Path)
    command.add_argument("--output", type=Path, default=Path("catalogo_ebooks.csv"))
    command.add_argument(
        "--ignore-dir",
        action="append",
        default=[],
        help="diretório adicional a ignorar (repetível)",
    )
    command.add_argument("--verbose", action="store_true")
    correction = sub.add_parser(
        "corrigir", help="consulta fontes públicas e corrige EPUBs com confirmação"
    )
    correction.add_argument("root", type=Path)
    correction.add_argument(
        "--ignore-dir",
        action="append",
        default=[],
        help="diretório adicional a ignorar (repetível)",
    )
    correction.add_argument("--history", type=Path, default=Path("historico_correcoes.jsonl"))
    correction.add_argument(
        "--google-api-key",
        default=os.environ.get("EBOOK_AUDITOR_GOOGLE_API_KEY", ""),
        help="chave opcional do Google Books (ou use EBOOK_AUDITOR_GOOGLE_API_KEY)",
    )
    correction.add_argument("--verbose", action="store_true")
    organizer = sub.add_parser(
        "organizar", help="move livros soltos na raiz para pastas 'Sobrenome, Nome'"
    )
    organizer.add_argument("root", type=Path)
    organizer.add_argument(
        "--dry-run", action="store_true", help="apenas mostra o que seria movido, sem mover"
    )
    organizer.add_argument("--verbose", action="store_true")
    return app


def main() -> None:
    args = parser().parse_args()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s: %(message)s"
    )
    root = args.root.expanduser().resolve()
    if not root.is_dir():
        raise SystemExit(f"Erro: a pasta não existe ou não é acessível: {root}")
    if args.command == "organizar":
        moves = organize(root, dry_run=args.dry_run)
        if not moves:
            print(f"Nenhum livro solto na raiz: {root}")
            return
        for move in moves:
            prefix = "MOVIDO" if move.executed else f"NÃO MOVIDO ({move.reason})"
            print(f"{prefix}: {move.source.name} -> {move.destination.relative_to(root)}")
        moved = sum(1 for move in moves if move.executed)
        if args.dry_run:
            print(f"Simulação: {len(moves)} arquivo(s) seriam organizados. Nada foi movido.")
        else:
            print(f"Organização concluída: {moved} de {len(moves)} arquivo(s) movido(s).")
        return
    records = scan(root, set(args.ignore_dir))
    if not records:
        raise SystemExit(
            "Nenhum e-book suportado foi encontrado; o catálogo existente não foi alterado. "
            f"Verifique a pasta informada: {root}"
        )
    if args.command == "corrigir":
        history = args.history.expanduser()
        correct(records, history, args.google_api_key)
        print(f"Histórico de correções: {history.resolve()}")
        return
    mark_duplicates(records)
    output = args.output.expanduser()
    export_csv(records, output)
    review_path = output.with_name("revisao_metadados.csv")
    review_count = export_review_csv(records, review_path)
    report_path = output.with_name("relatorio_auditoria.txt")
    write_report(records, report_path)
    print(f"Varredura concluída: {len(records)} arquivo(s) processado(s).")
    print(f"Catálogo completo: {output.resolve()}")
    print(f"Revisão de metadados ({review_count} item(ns)): {review_path.resolve()}")
    print(f"Relatório: {report_path.resolve()}")
