from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from ebook_auditor.models import ExtractedMetadata

NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}


def looks_like_isbn(value: str) -> bool:
    """Exige 10 ou 13 dígitos para não confundir UUIDs com ISBNs."""
    if "uuid" in value.lower():
        return False
    cleaned = re.sub(r"[^0-9Xx]", "", value).upper()
    if len(cleaned) == 10:
        return cleaned[:9].isdigit() and (cleaned[9].isdigit() or cleaned[9] == "X")
    return len(cleaned) == 13 and cleaned.isdigit()


def _text(root: ET.Element, query: str) -> str:
    node = root.find(query, NS)
    return (node.text or "").strip() if node is not None else ""


def _texts(root: ET.Element, query: str) -> list[str]:
    return [
        (node.text or "").strip() for node in root.findall(query, NS) if (node.text or "").strip()
    ]


def read_epub(path: Path) -> ExtractedMetadata:
    with zipfile.ZipFile(path) as archive:
        try:
            container = ET.fromstring(archive.read("META-INF/container.xml"))
            rootfile = container.find(".//c:rootfile", NS)
            if rootfile is None or not rootfile.get("full-path"):
                raise ValueError("EPUB sem arquivo OPF válido")
            opf = ET.fromstring(archive.read(rootfile.get("full-path", "")))
        except (KeyError, ET.ParseError) as error:
            raise ValueError("EPUB sem arquivo OPF válido") from error
        identifiers = _texts(opf, ".//dc:identifier")
        metadata = ExtractedMetadata(
            title=_text(opf, ".//dc:title"),
            authors=_texts(opf, ".//dc:creator"),
            language=_text(opf, ".//dc:language"),
            publisher=_text(opf, ".//dc:publisher"),
            publication_date=_text(opf, ".//dc:date"),
            description=_text(opf, ".//dc:description"),
            tags=_texts(opf, ".//dc:subject"),
            identifiers=identifiers,
            format_version=opf.get("version", ""),
        )
        for node in opf.findall(".//opf:meta", NS):
            name, content = node.get("name", ""), node.get("content", "")
            if name == "calibre:series":
                metadata.series = content
            if name == "calibre:series_index":
                metadata.series_number = content
            if name == "cover":
                metadata.has_cover = "sim"
        for node in opf.findall(".//opf:item", NS):
            if "cover-image" in (node.get("properties") or "").split():
                metadata.has_cover = "sim"
        metadata.isbn = next((x for x in identifiers if looks_like_isbn(x)), "")
        metadata.has_cover = metadata.has_cover or "não"
        return metadata
