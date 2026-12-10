"""Agent-proposed edits to the orchestration documents.

A proposal never touches a canonical document. Each one is a folder:

    _proposals/<proposal-id>/proposal.md   rationale, metadata and a unified diff, for review
    _proposals/<proposal-id>/new.md        the full proposed document

You apply one with ``scripts/apply_proposal.py`` and commit the result.
"""

from __future__ import annotations

import difflib
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from .loader import KINDS, DocError, DocStore, check_id, content_hash, normalize_kind, parse_doc

MAX_CONTENT_CHARS = 100_000
MAX_RATIONALE_CHARS = 4_000
PROPOSAL_ID = re.compile(r"^\d{8}T\d{6}Z-[a-z]+-[a-z0-9-]+-[0-9a-f]{6}$")
META = re.compile(r"\A---\s*\n(?P<meta>.*?)\n---\s*\n", re.DOTALL)


def create_proposal(
    store: DocStore,
    kind: str,
    doc_id: str,
    new_content: str,
    rationale: str,
    base_hash: str = "",
    author: str = "agent",
) -> dict[str, Any]:
    """Validate and store a proposed edit. Returns the proposal's metadata."""
    kind = normalize_kind(kind)
    check_id(doc_id)
    if not rationale.strip():
        raise DocError("A rationale is required: explain why this change is needed.")
    if len(rationale) > MAX_RATIONALE_CHARS:
        raise DocError(f"Rationale is too long (max {MAX_RATIONALE_CHARS} characters).")
    if len(new_content) > MAX_CONTENT_CHARS:
        raise DocError(f"Proposed content is too long (max {MAX_CONTENT_CHARS} characters).")
    if not new_content.endswith("\n"):
        new_content += "\n"

    current = store.find(kind, doc_id)
    if current is not None:
        if not base_hash:
            raise DocError(
                f"{current.relpath} exists: pass base_hash (from get_doc) so the edit is made "
                "against the version you read."
            )
        if base_hash != current.hash:
            raise DocError(
                f"Stale proposal: {current.relpath} changed since you read it "
                f"(you had {base_hash}, current is {current.hash}). Call get_doc again and redo the edit."
            )
        if new_content == current.raw:
            raise DocError("The proposed content is identical to the current document.")
    elif base_hash:
        raise DocError(f"No {kind} {doc_id!r} exists yet: leave base_hash empty to propose a new document.")

    # The proposal must itself be a valid document, or it could never be applied.
    parse_doc(new_content, kind, doc_id)

    old_text = current.raw if current else ""
    target = f"{KINDS[kind]}/{doc_id}.md"
    diff = "".join(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_content.splitlines(keepends=True),
            fromfile=f"a/{target}" if current else "/dev/null",
            tofile=f"b/{target}",
        )
    )

    now = datetime.now(UTC)
    proposal_id = f"{now:%Y%m%dT%H%M%SZ}-{kind}-{doc_id}-{secrets.token_hex(3)}"
    meta = {
        "proposal_id": proposal_id,
        "target": target,
        "kind": kind,
        "id": doc_id,
        "action": "update" if current else "create",
        "base_hash": current.hash if current else None,
        "new_hash": content_hash(new_content),
        "author": author,
        "created": now.isoformat(timespec="seconds"),
    }

    folder = store.proposals_dir / proposal_id
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "new.md").write_text(new_content, "utf-8")
    (folder / "proposal.md").write_text(
        "---\n"
        + yaml.safe_dump(meta, sort_keys=False)
        + "---\n\n## Rationale\n\n"
        + rationale.strip()
        + "\n\n## Diff\n\n````diff\n"
        + diff
        + "````\n",
        "utf-8",
    )
    return meta


def read_meta(folder: Path) -> dict[str, Any]:
    text = (folder / "proposal.md").read_text("utf-8")
    match = META.match(text)
    return yaml.safe_load(match["meta"]) if match else {}


def list_proposals(store: DocStore) -> list[dict[str, Any]]:
    if not store.proposals_dir.is_dir():
        return []
    out = []
    for folder in sorted(store.proposals_dir.iterdir(), reverse=True):
        if folder.is_dir() and PROPOSAL_ID.match(folder.name) and (folder / "proposal.md").is_file():
            out.append(read_meta(folder))
    return out


def proposal_folder(store: DocStore, proposal_id: str) -> Path:
    if not PROPOSAL_ID.match(proposal_id):
        raise DocError(f"Invalid proposal id {proposal_id!r}.")
    folder = store.proposals_dir / proposal_id
    if not (folder / "proposal.md").is_file():
        raise DocError(f"No pending proposal {proposal_id!r}. Use list_proposals.")
    return folder
