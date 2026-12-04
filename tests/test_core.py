import zipfile
from pathlib import Path

import pytest

from ebook_auditor.correction import (
    MANUAL_ENTRY,
    Suggestion,
    append_history,
    choose_suggestion,
    manual_entry,
    review,
    search_suggestions,
    update_epub,
)
from ebook_auditor.csv_exporter import export_csv, export_review_csv
from ebook_auditor.duplicates import mark_duplicates
from ebook_auditor.inference import infer_from_path
from ebook_auditor.metadata.epub import looks_like_isbn, read_epub
from ebook_auditor.metadata.pdf import parse_pdf_date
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
    assert (inferred.author_folder, inferred.series_folder, inferred.series_number) == (
        "José Autor",
        "Saga Legal",
        "2",
    )
    assert inferred.filename_title == "Livro ótimo"


def test_isbn_validation() -> None:
    assert valid_isbn("0-306-40615-2")
    assert valid_isbn("978-0-306-40615-7")
    assert not valid_isbn("978-0-306-40615-8")


def test_duplicates_by_hash_and_metadata(tmp_path: Path) -> None:
    root = tmp_path
    first = BookRecord(
        root / "a.epub",
        root,
        metadata=ExtractedMetadata(title="Python", authors=["Ana"]),
        sha256="x",
    )
    second = BookRecord(
        root / "b.pdf",
        root,
        metadata=ExtractedMetadata(title="Python", authors=["Ana"]),
        sha256="y",
    )
    third = BookRecord(
        root / "c.epub",
        root,
        metadata=ExtractedMetadata(title="Outro", authors=["Bia"]),
        sha256="x",
    )
    # Grupos sobrepostos (hash e lógico compartilham "first") são unificados.
    assert mark_duplicates([first, second, third]) == 1
    assert all(record.duplicate for record in (first, second, third))
    assert len({record.duplicate_group for record in (first, second, third)}) == 1


def test_duplicates_ignore_records_without_hash(tmp_path: Path) -> None:
    first = BookRecord(tmp_path / "a.epub", tmp_path, read_error="falha")
    second = BookRecord(tmp_path / "b.epub", tmp_path, read_error="falha")
    assert mark_duplicates([first, second]) == 0
    assert not first.duplicate and not second.duplicate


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
        tmp_path / "Livro.epub",
        tmp_path,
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


def test_review_edit_option_asks_for_the_field_by_name(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Título antigo")
    )
    prompts: list[str] = []

    def ask(prompt: str) -> str:
        prompts.append(prompt)
        return "e" if len(prompts) == 1 else "Título digitado"

    changes = review(
        record,
        Suggestion("Teste", title="Título sugerido"),
        ask=ask,
        say=lambda _: None,
    )
    assert changes == {"title": "Título digitado"}
    assert "Título" in prompts[0] and "[e] digitar eu mesmo" in prompts[0]
    assert prompts[1] == "    Digite o novo valor de Título: "


def test_choose_suggestion_offers_manual_entry(tmp_path: Path) -> None:
    record = BookRecord(tmp_path / "Livro.epub", tmp_path)
    lines: list[str] = []
    chosen = choose_suggestion(
        record, [Suggestion("Teste", title="Livro")], ask=lambda _: "m", say=lines.append
    )
    assert chosen is MANUAL_ENTRY
    assert "    [m] digitar os metadados eu mesmo" in lines


def test_choose_suggestion_searches_again_with_another_term(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = BookRecord(tmp_path / "Livro.epub", tmp_path)
    queries: list[str] = []

    def fake_search(_record: BookRecord, query: str, _key: str = "") -> list[Suggestion]:
        queries.append(query)
        return [Suggestion("Teste", title=query)]

    monkeypatch.setattr("ebook_auditor.correction.search_suggestions", fake_search)
    answers = iter(["p", "Dune", "1"])
    chosen = choose_suggestion(record, [], ask=lambda _: next(answers), say=lambda _: None)
    assert queries == ["Dune"]
    assert chosen is not None and chosen.title == "Dune"


def test_manual_entry_collects_only_changed_fields(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub",
        tmp_path,
        metadata=ExtractedMetadata(title="Título antigo", authors=["Autor antigo"]),
    )
    # título mantido (Enter), autores alterados, editora informada, demais pulados.
    answers = iter(["", "Autor novo", "Editora Nova", "", "", ""])
    changes = manual_entry(record, ask=lambda _: next(answers), say=lambda _: None)
    assert changes == {"authors": "Autor novo", "publisher": "Editora Nova"}


def test_manual_entry_ignores_value_equal_to_current(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Mesmo título")
    )
    answers = iter(["Mesmo título", "", "", "", "", ""])
    changes = manual_entry(record, ask=lambda _: next(answers), say=lambda _: None)
    assert changes == {}


def test_manual_entry_accepts_multiline_description(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Livro")
    )
    answers = iter(["", "", "", "", "", "Primeira linha", "", "Segunda parte", "."])
    changes = manual_entry(record, ask=lambda _: next(answers), say=lambda _: None)
    assert changes == {"description": "Primeira linha\n\nSegunda parte"}


def test_search_normalizes_isbn_and_falls_back_to_title(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub",
        tmp_path,
        metadata=ExtractedMetadata(title="Superforecasting", isbn="urn:isbn:978-0-8041-3670-9"),
    )
    urls: list[str] = []

    def fake_request(url: str) -> dict[str, object]:
        urls.append(url)
        if "isbn%3A9780804136709" in url:
            return {"items": [], "docs": []}
        if "googleapis" in url:
            return {"items": [{"volumeInfo": {"title": "Superforecasting", "authors": ["Ana"]}}]}
        return {"docs": []}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    suggestions = search_suggestions(record)
    assert suggestions and suggestions[0].title == "Superforecasting"
    # Primeiro tenta o ISBN limpo com a sintaxe isbn:; sem resultado, recua para o título.
    assert "isbn%3A9780804136709" in urls[0]
    assert any("q=Superforecasting" in url for url in urls)


def test_review_ignores_equivalent_authors_and_year(tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub",
        tmp_path,
        metadata=ExtractedMetadata(
            title="Livro",
            authors=["Noah Gift, Kennedy Behrman, Alfredo Deza, and Grig Gheorghiu"],
            publication_date="2019-12-11",
        ),
    )
    changes = review(
        record,
        Suggestion(
            "Teste",
            title="Livro",
            authors=["Noah Gift", "Kennedy Behrman", "Alfredo Deza", "Grig Gheorghiu"],
            publication_date="2019",
        ),
        ask=lambda _: "n",
        say=lambda _: None,
    )
    assert changes == {}


def _write_epub(epub: Path, metadata_xml: str, version: str = "3.0") -> None:
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="BOOK/content.opf" /></rootfiles></container>',
        )
        archive.writestr(
            "BOOK/content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" '
            f'xmlns:dc="http://purl.org/dc/elements/1.1/" version="{version}">'
            f"<metadata>{metadata_xml}</metadata><manifest /></package>",
        )


def test_update_epub_metadata(tmp_path: Path) -> None:
    epub = tmp_path / "livro.epub"
    _write_epub(epub, "<dc:title>Antigo</dc:title><dc:creator>Autor antigo</dc:creator>")
    update_epub(epub, {"title": "Novo", "authors": "Ana, Bia"})
    with zipfile.ZipFile(epub) as archive:
        opf = archive.read("BOOK/content.opf").decode("utf-8")
    assert "Novo" in opf
    assert "Ana" in opf and "Bia" in opf


def test_update_epub_isbn_preserves_unique_identifier(tmp_path: Path) -> None:
    epub = tmp_path / "livro.epub"
    _write_epub(
        epub,
        '<dc:identifier id="uid">urn:uuid:11111111-2222-3333-4444-555555555555</dc:identifier>'
        "<dc:identifier>0306406152</dc:identifier>",
    )
    update_epub(epub, {"isbn": "9780306406157"})
    with zipfile.ZipFile(epub) as archive:
        opf = archive.read("BOOK/content.opf").decode("utf-8")
    assert "urn:uuid:11111111-2222-3333-4444-555555555555" in opf
    assert "9780306406157" in opf
    assert "0306406152" not in opf


def test_update_epub_cover_is_idempotent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("ebook_auditor.correction._download", lambda _: b"imagem")
    epub = tmp_path / "livro.epub"
    _write_epub(epub, "<dc:title>Livro</dc:title>")
    update_epub(epub, {"cover_url": "https://exemplo/capa.jpg"})
    update_epub(epub, {"cover_url": "https://exemplo/capa.jpg"})
    with zipfile.ZipFile(epub) as archive:
        names = archive.namelist()
        opf = archive.read("BOOK/content.opf").decode("utf-8")
    assert names.count("BOOK/cover.jpg") == 1
    assert opf.count('id="cover-auditor"') == 1
    assert opf.count("cover-image") == 1


def test_isbn_detection_rejects_uuid() -> None:
    assert looks_like_isbn("urn:isbn:978-0-306-40615-7")
    assert looks_like_isbn("0-306-40615-2")
    assert not looks_like_isbn("urn:uuid:d5c5f1e2-8f6a-4b3c-9d2e-1f0a2b3c4d5e")
    assert not looks_like_isbn("calibre:123456")


def test_epub3_cover_detected_by_manifest_property(tmp_path: Path) -> None:
    epub = tmp_path / "livro.epub"
    with zipfile.ZipFile(epub, "w") as archive:
        archive.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="content.opf" /></rootfiles></container>',
        )
        archive.writestr(
            "content.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" version="3.0">'
            "<metadata><dc:title>Livro</dc:title></metadata>"
            '<manifest><item id="capa" href="capa.jpg" media-type="image/jpeg" '
            'properties="cover-image" /></manifest>'
            "</package>",
        )
    assert read_epub(epub).has_cover == "sim"


def test_pdf_date_parsing() -> None:
    assert parse_pdf_date("D:20190101120000Z") == "2019-01-01"
    assert parse_pdf_date("D:2019") == "2019"
    assert parse_pdf_date("qualquer coisa") == ""


def test_search_uses_explicit_query(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Original")
    )
    urls: list[str] = []

    def fake_request(url: str) -> dict[str, object]:
        urls.append(url)
        return {"items": []} if "googleapis" in url else {"docs": []}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    search_suggestions(record, query="ISBN 978-1-23", google_api_key="segredo")
    assert any("ISBN+978-1-23" in url and "key=segredo" in url for url in urls)


def test_search_strips_download_site_tags(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    record = BookRecord(
        tmp_path / "Odisseia (Homero) (z-library.sk, 1lib.sk, z-lib.sk).epub",
        tmp_path,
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


def test_search_handles_empty_publisher_list(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    record = BookRecord(
        tmp_path / "Livro.epub", tmp_path, metadata=ExtractedMetadata(title="Livro")
    )

    def fake_request(url: str) -> dict[str, object]:
        if "googleapis" in url:
            return {"items": []}
        return {"docs": [{"title": "Livro", "author_name": ["Ana"], "publisher": []}]}

    monkeypatch.setattr("ebook_auditor.correction._request_json", fake_request)
    suggestions = search_suggestions(record)
    assert suggestions and suggestions[0].publisher == ""
