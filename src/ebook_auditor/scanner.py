from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from pathlib import Path

from ebook_auditor.inference import infer_from_path
from ebook_auditor.metadata import extract_metadata
from ebook_auditor.models import BookRecord
from ebook_auditor.validation import validate

LOG = logging.getLogger(__name__)
FORMATS = {".epub", ".pdf", ".azw3", ".mobi"}
DEFAULT_IGNORED_DIRS = {"_torrents", "_corrompidos", "__pycache__", ".cache"}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def scan(root: Path, ignored_dirs: set[str] | None = None) -> list[BookRecord]:
    ignored = DEFAULT_IGNORED_DIRS | (ignored_dirs or set())
    records: list[BookRecord] = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in FORMATS:
            continue
        if any(part.startswith(".") or part in ignored for part in path.relative_to(root).parts):
            continue
        record = BookRecord(path=path, root=root, inference=infer_from_path(path, root))
        try:
            stat = path.stat()
            record.size_bytes = stat.st_size
            # st_birthtime é a criação real no macOS; st_ctime é mudança de inode.
            created = getattr(stat, "st_birthtime", stat.st_ctime)
            record.created_at = datetime.fromtimestamp(created).isoformat(
                sep=" ", timespec="seconds"
            )
            record.modified_at = datetime.fromtimestamp(stat.st_mtime).isoformat(
                sep=" ", timespec="seconds"
            )
            record.sha256 = _sha256(path)
            record.metadata = extract_metadata(path)
        except Exception as error:  # arquivo individual nunca encerra a auditoria
            LOG.warning("Não foi possível ler %s: %s", path, error)
            record.read_error = str(error)
        validate(record)
        records.append(record)
    return records
