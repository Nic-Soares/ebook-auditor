from __future__ import annotations

import re
from pathlib import Path

from ebook_auditor.models import Inference

SERIES_NUMBER = re.compile(
    r"^\s*(?:(\d{1,3})\s*(?:[-.]|–)|(?:vol(?:ume)?|livro)\s*(\d{1,3}))\b",
    re.IGNORECASE,
)


def infer_from_path(path: Path, root: Path) -> Inference:
    relative = path.relative_to(root)
    folders = relative.parts[:-1]
    stem = path.stem
    match = SERIES_NUMBER.match(stem)
    title = SERIES_NUMBER.sub("", stem).strip(" -–.")
    return Inference(
        filename_title=title or stem,
        author_folder=folders[0] if folders else "",
        series_folder=folders[1] if len(folders) > 1 else "",
        series_number=(match.group(1) or match.group(2)) if match else "",
    )
