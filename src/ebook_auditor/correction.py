"""Correção assistida de metadados, sempre confirmada no terminal."""

from __future__ import annotations

import json
import logging
import re
import shutil
import ssl
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ebook_auditor.metadata.epub import looks_like_isbn
from ebook_auditor.models import BookRecord, ExtractedMetadata
from ebook_auditor.normalization import normalize_author

Input = Callable[[str], str]
Output = Callable[[str], None]
NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}
ET.register_namespace("", "http://www.idpf.org/2007/opf")
ET.register_namespace("dc", "http://purl.org/dc/elements/1.1/")
LOG = logging.getLogger(__name__)
_REPORTED_SOURCE_ERRORS: set[str] = set()
_UNAVAILABLE_SOURCES: set[str] = set()
_MINIMUM_REQUEST_INTERVAL = 1.0
_last_request_at = 0.0
_SITE_TAG = re.compile(r"[(\[][^()\[\]]*\b[\w-]+\.[a-z]{2,}\b[^()\[\]]*[)\]]", re.IGNORECASE)


def _clean_query(value: str) -> str:
    """Remove marcações de sites de download, ex.: "(z-library.sk, 1lib.sk)"."""
    return " ".join(_SITE_TAG.sub(" ", value).split())


def _isbn_query(value: str) -> str:
    """Normaliza "urn:isbn:978-0-..." para a sintaxe isbn: aceita pelas duas APIs."""
    digits = re.sub(r"[^0-9Xx]", "", value).upper()
    return f"isbn:{digits}" if digits else ""


def _throttle() -> None:
    global _last_request_at
    wait = _MINIMUM_REQUEST_INTERVAL - (time.monotonic() - _last_request_at)
    if wait > 0:
        time.sleep(wait)
    _last_request_at = time.monotonic()


@dataclass(slots=True)
class Suggestion:
    source: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    publisher: str = ""
    publication_date: str = ""
    isbn: str = ""
    description: str = ""
    cover_url: str = ""


MANUAL_ENTRY = Suggestion("manual")
"""Sentinela devolvida por choose_suggestion quando o usuário prefere digitar os campos."""


def _request_json(url: str) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": "ebook-auditor/0.1 (metadata correction)"})
    context = _ssl_context()
    for attempt in range(3):
        _throttle()
        try:
            with urlopen(request, timeout=15, context=context) as response:  # noqa: S310
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("resposta inesperada da API")
                return payload
        except HTTPError as error:
            if error.code not in {429, 503} or attempt == 2:
                raise
            retry_after = (error.headers.get("Retry-After") or "").strip()
            delay = int(retry_after) if retry_after.isdigit() else 2 ** (attempt + 1)
            time.sleep(min(delay, 30))
    raise RuntimeError("tentativas de consulta esgotadas")


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi
    except ImportError as error:
        raise RuntimeError("certifi ausente; execute 'python3 -m pip install -e .'") from error
    return ssl.create_default_context(cafile=certifi.where())


def _report_source_error(source: str, error: Exception) -> None:
    """Só desativa a fonte quando a quota estourou (429); falha transitória não."""
    suffix = ""
    if isinstance(error, HTTPError) and error.code == 429:
        _UNAVAILABLE_SOURCES.add(source)
        suffix = " A fonte será ignorada até o fim desta execução."
    if source not in _REPORTED_SOURCE_ERRORS:
        _REPORTED_SOURCE_ERRORS.add(source)
        LOG.warning("Não foi possível consultar %s: %s.%s", source, error, suffix)


def search_suggestions(
    record: BookRecord,
    query: str = "",
    google_api_key: str = "",
) -> list[Suggestion]:
    """Tenta ISBN primeiro e recua para os títulos quando a consulta não encontra nada."""
    if query:
        candidates = [query]
    else:
        candidates = []
        if record.metadata.isbn:
            candidates.append(_isbn_query(record.metadata.isbn))
        for title in (record.metadata.title, record.inference.filename_title):
            cleaned = _clean_query(title)
            if cleaned and cleaned not in candidates:
                candidates.append(cleaned)
    for candidate in candidates:
        if suggestions := _query_sources(candidate, google_api_key):
            return suggestions
    return []


def _query_sources(query: str, google_api_key: str = "") -> list[Suggestion]:
    suggestions: list[Suggestion] = []
    if "Google Books" not in _UNAVAILABLE_SOURCES:
        try:
            parameters = {"q": query, "maxResults": "3"}
            if google_api_key:
                parameters["key"] = google_api_key
            payload = _request_json(
                f"https://www.googleapis.com/books/v1/volumes?{urlencode(parameters)}"
            )
            for item in payload.get("items", []):
                info = item.get("volumeInfo", {})
                identifiers = info.get("industryIdentifiers", [])
                isbn = next(
                    (
                        item.get("identifier", "")
                        for item in identifiers
                        if item.get("type") in {"ISBN_13", "ISBN_10"}
                    ),
                    "",
                )
                images = info.get("imageLinks", {})
                suggestions.append(
                    Suggestion(
                        "Google Books",
                        info.get("title", ""),
                        info.get("authors", []),
                        info.get("publisher", ""),
                        info.get("publishedDate", ""),
                        isbn,
                        info.get("description", ""),
                        images.get("extraLarge")
                        or images.get("large")
                        or images.get("thumbnail", ""),
                    )
                )
        except (OSError, RuntimeError, ValueError, KeyError, AttributeError) as error:
            _report_source_error("Google Books", error)
    if "Open Library" not in _UNAVAILABLE_SOURCES:
        try:
            payload = _request_json(
                f"https://openlibrary.org/search.json?{urlencode({'q': query, 'limit': '3'})}"
            )
            for item in payload.get("docs", []):
                cover = item.get("cover_i")
                suggestions.append(
                    Suggestion(
                        "Open Library",
                        item.get("title", ""),
                        item.get("author_name", []),
                        (item.get("publisher") or [""])[0],
                        str(item.get("first_publish_year", "") or ""),
                        (item.get("isbn") or [""])[0],
                        "",
                        f"https://covers.openlibrary.org/b/id/{cover}-L.jpg" if cover else "",
                    )
                )
        except (OSError, RuntimeError, ValueError, KeyError, AttributeError) as error:
            _report_source_error("Open Library", error)
    return [item for item in suggestions if item.title]


def choose_suggestion(
    record: BookRecord,
    suggestions: list[Suggestion],
    ask: Input,
    say: Output,
    google_api_key: str = "",
) -> Suggestion | None:
    """Devolve a sugestão escolhida, MANUAL_ENTRY para digitação própria ou None para pular."""
    while True:
        if suggestions:
            say("  Resultados encontrados:")
            for index, item in enumerate(suggestions, 1):
                authors = ", ".join(item.authors) or "autor não informado"
                say(f"    [{index}] {item.source}: {item.title} — {authors}")
            say("    [m] digitar os metadados eu mesmo")
            say("    [p] pesquisar com outro termo")
            say("    [Enter] pular este livro")
            answer = ask("  Escolha [número/m/p]: ").strip().lower()
            if answer.isdigit() and 1 <= int(answer) <= len(suggestions):
                return suggestions[int(answer) - 1]
        else:
            say("  Nenhuma fonte pública retornou uma sugestão.")
            say("    [m] digitar os metadados eu mesmo")
            say("    [p] pesquisar com outro termo")
            say("    [Enter] pular este livro")
            answer = ask("  Escolha [m/p]: ").strip().lower()
        if not answer:
            return None
        if answer == "m":
            return MANUAL_ENTRY
        if answer == "p":
            alternative = ask("  Termo de busca (título, autor ou ISBN): ").strip()
            if alternative:
                suggestions = search_suggestions(record, alternative, google_api_key)
                if not suggestions:
                    say(f"  Nada encontrado para '{alternative}'.")
            continue
        say("  Escolha inválida.")


def _value(metadata: ExtractedMetadata | Suggestion, name: str) -> str:
    value = getattr(metadata, name)
    return ", ".join(value) if isinstance(value, list) else value


def _authors_match(current: str, proposed: str) -> bool:
    """Ignora separadores e ordem dos nomes, sem alterar a forma exibida."""

    def names(value: str) -> list[str]:
        value = re.sub(r"\s+(?:and|e)\s+", ",", value, flags=re.IGNORECASE)
        return sorted(normalize_author(name) for name in re.split(r"[,;]", value) if name.strip())

    return names(current) == names(proposed)


def _equivalent(name: str, current: str, proposed: str) -> bool:
    if current == proposed:
        return True
    if name == "authors":
        return _authors_match(current, proposed)
    if name == "publication_date":
        current_year = re.match(r"\d{4}", current)
        proposed_year = re.match(r"\d{4}", proposed)
        return bool(
            current_year and proposed_year and current_year.group() == proposed_year.group()
        )
    return False


def review(
    record: BookRecord, suggestion: Suggestion, ask: Input = input, say: Output = print
) -> dict[str, str]:
    changes: dict[str, str] = {}
    fields = (
        ("title", "Título"),
        ("authors", "Autores"),
        ("publisher", "Editora"),
        ("publication_date", "Data de publicação"),
        ("isbn", "ISBN"),
        ("description", "Descrição"),
    )
    for name, label in fields:
        proposed, current = _value(suggestion, name), _value(record.metadata, name)
        if not proposed or _equivalent(name, current, proposed):
            continue
        say(f"\n  Campo: {label}")
        say(f"    Atual: {current or 'não informado'}")
        say(f"    Sugestão ({suggestion.source}): {proposed}")
        answer = (
            ask(f"    {label} — [s] usar a sugestão  [n] manter o atual  [e] digitar eu mesmo: ")
            .strip()
            .lower()
        )
        if answer == "s":
            changes[name] = proposed
        elif answer == "e":
            manual = (
                _ask_description(current, ask, say, label)
                if name == "description"
                else ask(f"    Digite o novo valor de {label}: ").strip()
            )
            if manual:
                changes[name] = manual
    if suggestion.cover_url:
        say("\n  Campo: Capa")
        say(f"    Sugestão ({suggestion.source}): {suggestion.cover_url}")
        if ask("    Capa — [s] baixar e usar  [n] manter a atual: ").strip().lower() == "s":
            changes["cover_url"] = suggestion.cover_url
    return changes


def manual_entry(record: BookRecord, ask: Input = input, say: Output = print) -> dict[str, str]:
    changes: dict[str, str] = {}
    fields = (
        ("title", "Título", ""),
        ("authors", "Autores", "separe vários autores por vírgula"),
        ("publisher", "Editora", ""),
        ("publication_date", "Data de publicação", "ex.: 2019 ou 2019-12-11"),
        ("isbn", "ISBN", "ex.: 9780804136709"),
    )
    total = len(fields) + 1  # os campos acima mais a descrição
    say("\n  Entrada manual — Enter mantém o valor atual.")
    for position, (name, label, hint) in enumerate(fields, 1):
        current = _value(record.metadata, name)
        say(f"\n  Campo {position}/{total}: {label}{f' ({hint})' if hint else ''}")
        say(f"    Atual: {current or 'não informado'}")
        value = ask(f"    Digite o novo valor de {label}: ").strip()
        if value and value != current:
            changes[name] = value
    say(f"\n  Campo {total}/{total}: Descrição")
    description = _ask_description(record.metadata.description, ask, say)
    if description and description != record.metadata.description:
        changes["description"] = description
    return changes


def _ask_description(current: str, ask: Input, say: Output, label: str = "Descrição") -> str:
    """Aceita colar texto com várias linhas; um "." sozinho encerra, Enter direto mantém."""
    say(f"    Atual: {current or 'não informado'}")
    say(f"    Digite a nova {label} (Enter mantém; encerre com '.' sozinho na linha):")
    lines: list[str] = []
    while True:
        line = ask("      ").rstrip()
        if line == "." or (not line and not lines):
            break
        lines.append(line)
    return "\n".join(lines).strip()


def _download(url: str) -> bytes:
    request = Request(url, headers={"User-Agent": "ebook-auditor/0.1 (metadata correction)"})
    context = _ssl_context()
    with urlopen(request, timeout=30, context=context) as response:  # noqa: S310
        return bytes(response.read())


def _set_text(root: ET.Element, tag: str, value: str, multiple: bool = False) -> None:
    nodes = root.findall(f"dc:{tag}", NS)
    if multiple:
        for node in nodes:
            root.remove(node)
        for author in [part.strip() for part in value.split(",") if part.strip()]:
            ET.SubElement(root, f"{{{NS['dc']}}}{tag}").text = author
    elif nodes:
        nodes[0].text = value
    else:
        ET.SubElement(root, f"{{{NS['dc']}}}{tag}").text = value


def _set_isbn(metadata: ET.Element, value: str) -> None:
    """Substitui apenas identificadores com cara de ISBN; o UUID único do EPUB fica intacto."""
    for node in metadata.findall("dc:identifier", NS):
        if looks_like_isbn(node.text or ""):
            node.text = value
            return
    ET.SubElement(
        metadata, f"{{{NS['dc']}}}identifier", {f"{{{NS['opf']}}}scheme": "ISBN"}
    ).text = value


def update_epub(path: Path, changes: dict[str, str]) -> None:
    """Recria o EPUB em arquivo temporário para evitar escrita parcial."""
    with zipfile.ZipFile(path) as source:
        container = ET.fromstring(source.read("META-INF/container.xml"))
        rootfile = container.find(".//c:rootfile", NS)
        if rootfile is None or not rootfile.get("full-path"):
            raise ValueError("EPUB sem arquivo OPF válido")
        opf_path = rootfile.get("full-path", "")
        opf = ET.fromstring(source.read(opf_path))
        metadata = opf.find("opf:metadata", NS)
        if metadata is None:
            raise ValueError("EPUB sem seção de metadados")
        mapping = {
            "title": "title",
            "authors": "creator",
            "publisher": "publisher",
            "publication_date": "date",
            "description": "description",
        }
        for field, tag in mapping.items():
            if field in changes:
                _set_text(metadata, tag, changes[field], field == "authors")
        if "isbn" in changes:
            _set_isbn(metadata, changes["isbn"])
        cover_data = _download(changes["cover_url"]) if "cover_url" in changes else None
        cover_path = str(PurePosixPath(opf_path).parent / "cover.jpg")
        if cover_data:
            manifest = opf.find("opf:manifest", NS)
            if manifest is None:
                raise ValueError("EPUB sem manifesto")
            for item in list(manifest.findall("opf:item", NS)):
                if item.get("id") == "cover-auditor" or item.get("href") == "cover.jpg":
                    manifest.remove(item)
                    continue
                properties = (item.get("properties") or "").split()
                if "cover-image" in properties:  # o EPUB só admite uma capa declarada
                    properties.remove("cover-image")
                    if properties:
                        item.set("properties", " ".join(properties))
                    else:
                        del item.attrib["properties"]
            attributes = {"id": "cover-auditor", "href": "cover.jpg", "media-type": "image/jpeg"}
            if (opf.get("version") or "").startswith("3"):
                attributes["properties"] = "cover-image"
            ET.SubElement(manifest, f"{{{NS['opf']}}}item", attributes)
            meta_cover = next(
                (node for node in metadata.findall("opf:meta", NS) if node.get("name") == "cover"),
                None,
            )
            if meta_cover is None:
                meta_cover = ET.SubElement(metadata, f"{{{NS['opf']}}}meta", {"name": "cover"})
            meta_cover.set("content", "cover-auditor")
        with tempfile.NamedTemporaryFile(
            dir=path.parent, suffix=".epub", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
        try:
            with zipfile.ZipFile(temporary_path, "w", zipfile.ZIP_DEFLATED) as target:
                for info in source.infolist():
                    if cover_data and info.filename == cover_path:
                        continue
                    target.writestr(
                        info,
                        ET.tostring(opf, encoding="utf-8", xml_declaration=True)
                        if info.filename == opf_path
                        else source.read(info.filename),
                    )
                if cover_data:
                    target.writestr(cover_path, cover_data)
            shutil.move(temporary_path, path)
        finally:
            temporary_path.unlink(missing_ok=True)


def append_history(
    history: Path, record: BookRecord, source: str, changes: dict[str, str], status: str
) -> None:
    entry = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "file": str(record.path),
        "source": source,
        "changes": changes,
        "status": status,
    }
    with history.open("a", encoding="utf-8") as destination:
        destination.write(json.dumps(entry, ensure_ascii=False) + "\n")


def correct(
    records: list[BookRecord],
    history: Path,
    google_api_key: str = "",
    ask: Input = input,
    say: Output = print,
) -> None:
    for index, record in enumerate(records, 1):
        say(f"\n[{index}/{len(records)}] {record.relative_path}")
        if record.extension != ".epub":
            say(f"  {record.extension.upper()} ainda não aceita correção neste modo; pulado.")
            continue
        suggestion = choose_suggestion(
            record,
            search_suggestions(record, google_api_key=google_api_key),
            ask,
            say,
            google_api_key,
        )
        if suggestion is None:
            continue
        if suggestion is MANUAL_ENTRY:
            source = "manual"
            changes = manual_entry(record, ask, say)
        else:
            source = suggestion.source
            changes = review(record, suggestion, ask, say)
        if not changes:
            say("  Nenhuma alteração escolhida.")
            continue
        if ask("\n  Confirmar e salvar no EPUB? [s/n] ").strip().lower() != "s":
            append_history(history, record, source, changes, "cancelado pelo usuário")
            continue
        try:
            update_epub(record.path, changes)
            append_history(history, record, source, changes, "aplicado")
            say("  Alterações salvas.")
        except (OSError, ValueError, zipfile.BadZipFile) as error:
            append_history(history, record, source, changes, f"erro: {error}")
            say(f"  Não foi possível salvar: {error}")
