from __future__ import annotations

import re
import unicodedata


def normalize(value: str) -> str:
    """Normaliza somente para comparação; nunca para exibição."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    value = value.lower().replace("&", " and ")
    value = re.sub(r"\.(epub|pdf|azw3|mobi)$", "", value)
    value = re.sub(r"^\s*(?:\d{1,3}\s*(?:[-.]|–)|vol(?:ume)?\s*\d+|livro\s*\d+)\s*", "", value)
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def normalize_author(value: str) -> str:
    return " ".join(sorted(normalize(value).split()))


def similar(left: str, right: str) -> bool:
    from difflib import SequenceMatcher

    a, b = normalize(left), normalize(right)
    return bool(a and b) and (a == b or SequenceMatcher(None, a, b).ratio() >= 0.84)
