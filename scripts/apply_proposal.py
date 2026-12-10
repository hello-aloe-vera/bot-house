"""Review, apply or reject agent-proposed edits to the orchestration docs.

    uv run scripts/apply_proposal.py                 # list pending proposals
    uv run scripts/apply_proposal.py show <id>       # print rationale and diff
    uv run scripts/apply_proposal.py apply <id>      # write the new document, then commit it yourself
    uv run scripts/apply_proposal.py reject <id>     # discard the proposal

Proposals are created on the server. To review on another machine, copy the
proposal folder over first, e.g.:
    scp -r vps:bot-house/orchestration/_proposals/<id> orchestration/_proposals/
"""

from __future__ import annotations

import shutil
import sys

from bot_house.orchestration import DocError, DocStore
from bot_house.orchestration.loader import content_hash, parse_doc
from bot_house.orchestration.proposals import list_proposals, proposal_folder, read_meta


def main(argv: list[str]) -> int:
    store = DocStore()

    if not argv:
        items = list_proposals(store)
        if not items:
            print("No pending proposals.")
        for p in items:
            print(f"{p['proposal_id']}  {p['action']:6}  {p['target']}  ({p['author']}, {p['created']})")
        return 0

    if len(argv) != 2 or argv[0] not in ("show", "apply", "reject"):
        print(__doc__)
        return 2

    command, proposal_id = argv
    folder = proposal_folder(store, proposal_id)
    meta = read_meta(folder)

    if command == "show":
        print((folder / "proposal.md").read_text("utf-8"))
        return 0

    if command == "reject":
        shutil.rmtree(folder)
        print(f"Rejected and removed {proposal_id}.")
        return 0

    target = store.root / meta["target"]
    new_content = (folder / "new.md").read_text("utf-8")
    current_hash = content_hash(target.read_text("utf-8")) if target.exists() else None
    if current_hash != meta["base_hash"]:
        print(
            f"Conflict: {meta['target']} changed since the proposal was made "
            f"(proposal based on {meta['base_hash']}, current is {current_hash}). "
            "Merge it by hand or reject it."
        )
        return 1

    parse_doc(new_content, meta["kind"], meta["id"])  # still valid on its own
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(new_content, "utf-8")
    try:
        store.refresh(strict=True)  # references across docs still resolve
    except DocError as exc:
        print(f"Applied, but the doc set is now inconsistent: {exc}\nFix it before committing.")
        return 1

    shutil.rmtree(folder)
    print(f"Applied {proposal_id} to {meta['target']}. Review with `git diff`, then commit.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except DocError as exc:
        sys.exit(str(exc))
