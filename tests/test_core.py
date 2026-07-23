from pathlib import Path
import zipfile

import pytest

from ebook_auditor.csv_exporter import export_csv, export_review_csv
from ebook_auditor.correction import Suggestion, append_history, review, search_suggestions, update_epub
from ebook_auditor.duplicates import mark_duplicates
from ebook_auditor.inference import infer_from_path
from ebook_auditor.models import BookRecord, ExtractedMetadata
from ebook_auditor.normalization import normalize, normalize_author
from ebook_auditor.validation import valid_isbn, validate


def test_normalization() -> None:
    assert normalize("01 - Docker: Up & Running.epub") == "docker up and running"
    assert normalize_author("Martin, George R. R.") == normalize_author("George R. R. Martin")


def test_path_inference_with_accents_and_spaces(tmp_path: Path) -> None:
    root = tmp_path / "Biblioteca"
    path = root / "José Autor" / "Saga Legal" / "Vol 2 - Livro ótimo.epub"
    path.parent.mkdir(parents=True)
    path.touch()
    inferred = infer_from_path(path, root)
    assert (inferred.author_folder, inferred.series_folder, inferred.series_number) == ("José Autor", "Saga Legal", "2")
    assert inferred.filename_title == "Livro ótimo"


def test_isbn_validation() -> None:
    assert valid_isbn("0-306-40615-2")
    assert valid_isbn("978-0-306-40615-7")
    assert not valid_isbn("978-0-306-40615-8")


def test_duplicates_by_hash_and_metadata(tmp_path: Path) -> None:
    root = tmp_path
    first = BookRecord(root / "a.epub", root, metadata=ExtractedMetadata(title="Python", authors=["Ana"]), sha256="x")
    second = BookRecord(root / "b.pdf", root, metadata=ExtractedMetadata(title="Python", authors=["Ana"]), sha256="y")
    third = BookRecord(root / "c.epub", root, metadata=ExtractedMetadata(title="Outro", authors=["Bia"]), sha256="x")
    assert mark_duplicates([first, second, third]) >= 2
    assert all(record.duplicate for record in (first, second, third))


def test_no_metadata_and_csv(tmp_path: Path) -> None:
    book = tmp_path / "Autor" / "Livro.epub"
    book.parent.mkdir()
    book.touch()
    record = BookRecord(book, tmp_path, size_bytes=0, inference=infer_from_path(book, tmp_path))
    validate(record)
    assert record.status == "SEM_METADADOS"
    output = tmp_path / "catálogo.csv"
    export_csv([record], output)
    contents = output.read_text(encoding="utf-8-sig")
    assert contents.startswith("id;titulo;subtitulo")
    assert "Autor/Livro.epub" in contents
    review = tmp_path / "revisão.csv"
    assert export_review_csv([record], review) == 1
    review_contents = review.read_text(encoding="utf-8-sig")
    assert review_contents.startswith("arquivo;formato;titulo_atual")
    assert "problemas_a_corrigir" in review_contents


def test_interactive_review_and_history(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path,
        metadata=ExtractedMetadata(title="Título antigo", authors=["Autor antigo"]),
    )
    answers = iter(["s", "s", "n", "n", "n", "n", "n"])
    changes = review(
        record,
        Suggestion("Teste", title="Título novo", authors=["Autor novo"], publisher="Editora"),
        ask=lambda _: next(answers),
        say=lambda _: None,
    )
    assert changes == {"title": "Título novo", "authors": "Autor novo"}
    history = tmp_path / "historico.jsonl"
    append_history(history, record, "Teste", changes, "aplicado")
    assert '"status": "aplicado"' in history.read_text(encoding="utf-8")


def test_review_ignores_equivalent_authors_and_year(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path,
        metadata=ExtractedMetadata(
            title="Livro", authors=["Noah Gift, Kennedy Behrman, Alfredo Deza, and Grig Gheorghiu"],
            publication_date="2019-12-11",
        ),
    )
    changes = review(
        record,
        Suggestion(
            "Teste", title="Livro", authors=["Noah Gift", "Kennedy Behrman", "Alfredo Deza", "Grig Gheorghiu"],
            publication_date="2019",
        ),
        ask=lambda _: "n",
        say=lambda _: None,
    )
    assert changes == {}


def test_update_epub_metadata(tmp_path: Path) -> None:
    epub = tmp_path / "livro.epub"
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="BOOK/content.opf" /></rootfiles></container>',
        )
        archive.writestr(
            "BOOK/content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<metadata><dc:title>Antigo</dc:title><dc:creator>Autor antigo</dc:creator></metadata>'
            '<manifest /></package>',
        )
    update_epub(epub, {"title": "Novo", "authors": "Ana, Bia"})
    with zipfile.ZipFile(epub) as archive:
        opf = archive.read("BOOK/content.opf").decode("utf-8")
    assert "Novo" in opf
    assert "Ana" in opf and "Bia" in opf


def test_search_uses_explicit_query(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record = BookRecord(tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Original"))
    urls: list[str] = []

    def fake_request(url: str) -> dict[str, object]:
        urls.append(url)
        return {"items": []} if "googleapis" in url else {"docs": []}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    search_suggestions(record, query="ISBN 978-1-23", google_api_key="segredo")
    assert any("ISBN+978-1-23" in url and "key=segredo" in url for url in urls)


def test_search_strips_download_site_tags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Odisseia (Homero) (z-library.sk, 1lib.sk, z-lib.sk).epub", tmp_path,
        metadata=ExtractedMetadata(title="Odisseia (Homero) (z-library.sk, 1lib.sk, z-lib.sk)"),
    )
    urls: list[str] = []

    def fake_request(url: str) -> dict[str, object]:
        urls.append(url)
        return {"items": [], "docs": []}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    search_suggestions(record)
    assert urls and all("z-library" not in url and "1lib" not in url for url in urls)
    assert any("Odisseia+%28Homero%29" in url for url in urls)


def test_search_handles_empty_publisher_list(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record = BookRecord(tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Livro"))

    def fake_request(url: str) -> dict[str, object]:
        if "googleapis" in url:
            return {"items": []}
        return {"docs": [{"title": "Livro", "author_name": ["Ana"], "publisher": []}]}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    suggestions = search_suggestions(record)
    assert suggestions and suggestions[0].publisher == ""
