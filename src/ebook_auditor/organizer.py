"""Organiza livros soltos na raiz da biblioteca em pastas "Sobrenome, Nome"."""

from __future__ import annotations

import logging
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

LOG = logging.getLogger(__name__)

BOOK_FORMATS = {".epub", ".pdf", ".azw3"}
UNKNOWN_AUTHOR_FOLDER = "_Autor Desconhecido"

# Grupos entre parênteses ou colchetes, ex.: "(Lygia Fagundes Telles)".
_PARENTHESIZED = re.compile(r"[(\[]([^()\[\]]+)[)\]]")
# Marcação de site de download, ex.: "z-library.sk, 1lib.sk" (mesmo critério de correction.py).
_SITE_TAG = re.compile(r"\b[\w-]+\.[a-z]{2,}\b", re.IGNORECASE)
# Separadores de listas de autores; o primeiro nome é usado para a pasta.
_AUTHOR_SEPARATOR = re.compile(r"\s*(?:;|&|\se\s|\sand\s)\s*", re.IGNORECASE)
_INVALID_FOLDER_CHARS = re.compile(r'[/\\:*?"<>|]')


@dataclass(slots=True)
class Move:
    """Resultado de uma movimentação (executada ou apenas planejada)."""

    source: Path
    destination: Path
    executed: bool
    reason: str = ""


def extract_author(stem: str) -> str:
    """Extrai o autor entre parênteses no nome do arquivo; vazio se não identificado."""
    for group in _PARENTHESIZED.findall(stem):
        candidate = " ".join(group.split()).strip(" ,;")
        if not candidate or candidate.isdigit() or _SITE_TAG.search(candidate):
            continue
        return _AUTHOR_SEPARATOR.split(candidate)[0].strip(" ,")
    return ""


def author_folder(author: str) -> str:
    """Formata o autor como "Sobrenome, Nome"; nomes com vírgula já estão no padrão."""
    author = " ".join(author.split())
    if not author:
        return UNKNOWN_AUTHOR_FOLDER
    if "," in author:
        formatted = author
    else:
        parts = author.split(" ")
        formatted = author if len(parts) == 1 else f"{parts[-1]}, {' '.join(parts[:-1])}"
    formatted = _INVALID_FOLDER_CHARS.sub("-", formatted).strip(" .")
    return formatted or UNKNOWN_AUTHOR_FOLDER


def organize(root: Path, dry_run: bool = False) -> list[Move]:
    """Move livros soltos na raiz para a pasta do autor, sem sobrescrever nada.

    Apenas arquivos .epub, .pdf e .azw3 diretamente na raiz são considerados;
    subpastas (inclusive _torrents), arquivos ocultos, .csv e .txt são ignorados.
    """
    moves: list[Move] = []
    for path in sorted(root.iterdir()):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in BOOK_FORMATS:
            continue
        folder = author_folder(extract_author(path.stem))
        destination = root / folder / path.name
        if destination.exists():
            LOG.warning("Não sobrescrito, destino já existe: %s", destination)
            moves.append(Move(path, destination, executed=False, reason="destino já existe"))
            continue
        if dry_run:
            moves.append(Move(path, destination, executed=False, reason="simulação"))
            continue
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(destination))
        except OSError as error:  # arquivo individual nunca encerra a organização
            LOG.warning("Não foi possível mover %s: %s", path, error)
            moves.append(Move(path, destination, executed=False, reason=str(error)))
            continue
        LOG.debug("Movido: %s -> %s", path.name, destination)
        moves.append(Move(path, destination, executed=True))
    return moves
