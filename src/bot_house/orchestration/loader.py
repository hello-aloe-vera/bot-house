"""Load and validate the source-of-truth orchestration documents.

Documents live as markdown files with YAML front matter under the orchestration
root (``orchestration/`` in this repo, or ``$ORCHESTRATION_DIR``):

    workflows/<id>.md    roles/<id>.md    conventions/<id>.md    prompts/<id>.md

The store re-reads the tree whenever a file is added, removed or modified, so a
``git pull`` on the server takes effect without a restart. If a reload finds an
invalid document, the last valid index keeps being served and the error is
reported through ``DocStore.last_error``.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger(__name__)

# folder name -> kind
FOLDERS: dict[str, str] = {
    "workflows": "workflow",
    "roles": "role",
    "conventions": "convention",
    "prompts": "prompt",
}
KINDS: dict[str, str] = {kind: folder for folder, kind in FOLDERS.items()}
STATUSES = ("draft", "active", "deprecated")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
FRONT_MATTER = re.compile(r"\A---\s*\n(?P<meta>.*?)\n---\s*\n?(?P<body>.*)\Z", re.DOTALL)

DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "orchestration"


class DocError(ValueError):
    """A document is missing, malformed or inconsistent with the others."""


@dataclass(frozen=True)
class Doc:
    kind: str
    id: str
    title: str
    version: int
    status: str
    summary: str
    body: str
    raw: str
    hash: str
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def folder(self) -> str:
        return KINDS[self.kind]

    @property
    def relpath(self) -> str:
        return f"{self.folder}/{self.id}.md"


def content_hash(text: str) -> str:
    """Short, stable hash of a document's full text (front matter included)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize_kind(kind: str) -> str:
    """Accept 'workflow' or 'workflows' (any case) and return the singular kind."""
    k = kind.strip().lower()
    if k in KINDS:
        return k
    if k in FOLDERS:
        return FOLDERS[k]
    raise DocError(f"Unknown kind {kind!r}. Expected one of: {', '.join(KINDS)}.")


def check_id(doc_id: str) -> str:
    if not ID_PATTERN.match(doc_id):
        raise DocError(f"Invalid id {doc_id!r}: use lowercase letters, digits and hyphens.")
    return doc_id


def parse_doc(raw: str, kind: str, doc_id: str) -> Doc:
    """Parse one document and validate its front matter against its location."""
    where = f"{KINDS[kind]}/{doc_id}.md"
    match = FRONT_MATTER.match(raw)
    if not match:
        raise DocError(f"{where}: missing YAML front matter (--- ... ---) at the top of the file.")
    try:
        meta = yaml.safe_load(match["meta"]) or {}
    except yaml.YAMLError as exc:
        raise DocError(f"{where}: invalid YAML front matter: {exc}") from exc
    if not isinstance(meta, dict):
        raise DocError(f"{where}: front matter must be a mapping.")

    for key in ("id", "title", "kind", "version", "status", "summary"):
        if key not in meta:
            raise DocError(f"{where}: front matter is missing '{key}'.")
    if meta["id"] != doc_id:
        raise DocError(f"{where}: id {meta['id']!r} does not match the filename {doc_id!r}.")
    if meta["kind"] != kind:
        raise DocError(f"{where}: kind {meta['kind']!r} does not match its folder ({kind}).")
    if not isinstance(meta["version"], int) or meta["version"] < 1:
        raise DocError(f"{where}: version must be a positive integer.")
    if meta["status"] not in STATUSES:
        raise DocError(f"{where}: status must be one of {', '.join(STATUSES)}.")

    for key in ("roles", "conventions"):
        value = meta.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise DocError(f"{where}: '{key}' must be a list of ids.")

    if kind == "prompt":
        args = meta.get("arguments", [])
        if not isinstance(args, list):
            raise DocError(f"{where}: 'arguments' must be a list.")
        for arg in args:
            if not isinstance(arg, dict) or not isinstance(arg.get("name"), str):
                raise DocError(f"{where}: each argument needs a 'name'.")

    return Doc(
        kind=kind,
        id=doc_id,
        title=str(meta["title"]),
        version=meta["version"],
        status=meta["status"],
        summary=str(meta["summary"]),
        body=match["body"].strip(),
        raw=raw,
        hash=content_hash(raw),
        meta=meta,
    )


def validate_references(docs: dict[tuple[str, str], Doc]) -> None:
    """Every role or convention a document refers to must exist."""
    for doc in docs.values():
        for key, ref_kind in (("roles", "role"), ("conventions", "convention")):
            for ref in doc.meta.get(key, []):
                if (ref_kind, ref) not in docs:
                    raise DocError(f"{doc.relpath}: references unknown {ref_kind} {ref!r}.")


class DocStore:
    """In-memory index of the orchestration documents, refreshed on change."""

    def __init__(self, root: Path | str | None = None):
        self.root = Path(root or os.environ.get("ORCHESTRATION_DIR") or DEFAULT_ROOT).resolve()
        self.proposals_dir = self.root / "_proposals"
        self._docs: dict[tuple[str, str], Doc] = {}
        self._signature: tuple = ()
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self.refresh(strict=True)

    def _files(self) -> list[tuple[str, Path]]:
        files = []
        for folder, kind in FOLDERS.items():
            directory = self.root / folder
            if directory.is_dir():
                files.extend((kind, p) for p in sorted(directory.glob("*.md")))
        return files

    def _current_signature(self) -> tuple:
        sig = []
        for kind, path in self._files():
            stat = path.stat()
            sig.append((kind, path.name, stat.st_mtime_ns, stat.st_size))
        return tuple(sig)

    def refresh(self, strict: bool = False) -> None:
        """Reload if anything changed. With strict, raise on invalid documents."""
        with self._lock:
            signature = self._current_signature()
            if signature == self._signature and self._docs:
                return
            try:
                docs: dict[tuple[str, str], Doc] = {}
                for kind, path in self._files():
                    doc_id = path.stem
                    check_id(doc_id)
                    docs[(kind, doc_id)] = parse_doc(path.read_text("utf-8"), kind, doc_id)
                validate_references(docs)
            except DocError as exc:
                self.last_error = str(exc)
                if strict or not self._docs:
                    raise
                logger.error("Keeping previous orchestration docs; reload failed: %s", exc)
                return
            self._docs = docs
            self._signature = signature
            self.last_error = None

    def all(self, kind: str | None = None) -> list[Doc]:
        self.refresh()
        docs = list(self._docs.values())
        if kind:
            k = normalize_kind(kind)
            docs = [d for d in docs if d.kind == k]
        return sorted(docs, key=lambda d: (d.kind, d.id))

    def get(self, kind: str, doc_id: str) -> Doc:
        self.refresh()
        k = normalize_kind(kind)
        doc = self._docs.get((k, doc_id))
        if doc is None:
            raise DocError(f"No {k} with id {doc_id!r}. Use list_docs to see what exists.")
        return doc

    def find(self, kind: str, doc_id: str) -> Doc | None:
        try:
            return self.get(kind, doc_id)
        except DocError:
            return None
