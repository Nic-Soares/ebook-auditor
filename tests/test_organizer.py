from pathlib import Path

from ebook_auditor.organizer import (
    UNKNOWN_AUTHOR_FOLDER,
    author_folder,
    extract_author,
    organize,
)


def test_extract_author_from_parentheses() -> None:
    assert extract_author("As meninas (Lygia Fagundes Telles)") == "Lygia Fagundes Telles"
    assert extract_author("Odisseia (Homero) (z-library.sk, 1lib.sk, z-lib.sk)") == "Homero"
    assert extract_author("Dom Casmurro [Machado de Assis]") == "Machado de Assis"
    assert extract_author("Livro sem autor no nome") == ""
    assert extract_author("Relatório (2019)") == ""
    assert extract_author("Duna (Frank Herbert & Brian Herbert)") == "Frank Herbert"
    assert extract_author("Antologia (Ana Silva e Bia Costa)") == "Ana Silva"


def test_author_folder_formatting() -> None:
    assert author_folder("Lygia Fagundes Telles") == "Telles, Lygia Fagundes"
    assert author_folder("Machado de Assis") == "Assis, Machado de"
    assert author_folder("Homero") == "Homero"
    assert author_folder("Telles, Lygia Fagundes") == "Telles, Lygia Fagundes"
    assert author_folder("") == UNKNOWN_AUTHOR_FOLDER
    assert "/" not in author_folder("A/C Autor")


def test_organize_moves_to_author_folder(tmp_path: Path) -> None:
    book = tmp_path / "As meninas (Lygia Fagundes Telles).epub"
    book.write_bytes(b"conteudo")
    moves = organize(tmp_path)
    destination = tmp_path / "Telles, Lygia Fagundes" / book.name
    assert [(move.destination, move.executed) for move in moves] == [(destination, True)]
    assert destination.read_bytes() == b"conteudo"
    assert not book.exists()


def test_organize_unknown_author_fallback(tmp_path: Path) -> None:
    book = tmp_path / "Livro misterioso.pdf"
    book.touch()
    organize(tmp_path)
    assert (tmp_path / UNKNOWN_AUTHOR_FOLDER / book.name).exists()


def test_organize_does_not_overwrite(tmp_path: Path) -> None:
    existing = tmp_path / "Homero" / "Odisseia (Homero).epub"
    existing.parent.mkdir()
    existing.write_bytes(b"original")
    loose = tmp_path / "Odisseia (Homero).epub"
    loose.write_bytes(b"novo")
    moves = organize(tmp_path)
    assert [move.executed for move in moves] == [False]
    assert existing.read_bytes() == b"original"
    assert loose.read_bytes() == b"novo"


def test_organize_ignores_folders_metadata_and_hidden(tmp_path: Path) -> None:
    (tmp_path / "_torrents").mkdir()
    (tmp_path / "Telles, Lygia Fagundes").mkdir()
    (tmp_path / "Telles, Lygia Fagundes" / "As meninas.epub").touch()
    (tmp_path / "catalogo.csv").touch()
    (tmp_path / "notas.txt").touch()
    (tmp_path / ".oculto.epub").touch()
    assert organize(tmp_path) == []


def test_organize_dry_run_moves_nothing(tmp_path: Path) -> None:
    book = tmp_path / "As meninas (Lygia Fagundes Telles).epub"
    book.touch()
    moves = organize(tmp_path, dry_run=True)
    assert [move.executed for move in moves] == [False]
    assert book.exists()
    assert not (tmp_path / "Telles, Lygia Fagundes").exists()
