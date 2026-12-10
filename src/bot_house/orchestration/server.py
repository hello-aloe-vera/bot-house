"""MCP tools, resources and prompts for the orchestration source-of-truth docs."""

from __future__ import annotations

import re
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.mcpserver.prompts.base import Prompt, PromptArgument

from . import proposals
from .loader import KINDS, Doc, DocError, DocStore

INSTRUCTIONS = """\
This server holds the source-of-truth documents for agent orchestration:
workflow playbooks, agent role definitions, project conventions and prompt templates.

Before starting a task, call get_workflow for the workflow that fits (list_docs kind="workflow"
lists them). It returns the playbook with the role and convention documents it depends on.
Follow those documents over your own defaults. If they conflict with the user's instructions,
follow the user and say so.

You cannot edit these documents. If one is wrong, missing or out of date, call propose_edit
with the full new document, the base_hash from get_doc, and a rationale. A human reviews it.
"""


def format_header(doc: Doc) -> str:
    return (
        f"[{doc.kind}] {doc.id}: {doc.title}\n"
        f"version: {doc.version} | status: {doc.status} | hash: {doc.hash}\n"
        f"summary: {doc.summary}"
    )


def format_doc(doc: Doc) -> str:
    return f"{format_header(doc)}\n\n{doc.body}"


def render_template(body: str, arguments: dict[str, Any]) -> str:
    """Replace {name} placeholders with argument values; leave unknown braces alone."""
    return re.sub(
        r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}",
        lambda m: str(arguments[m[1]]) if m[1] in arguments else m[0],
        body,
    )


def score_doc(doc: Doc, terms: list[str]) -> int:
    """Keyword score, same idea as score_entry in generay.py."""
    title, summary, body = doc.title.lower(), doc.summary.lower(), doc.body.lower()
    score = 0
    for term in terms:
        if term in title:
            score += 5
        if term in doc.id:
            score += 3
        if term in summary:
            score += 2
        if term in body:
            score += 1
    return score


def tool_call(fn):
    """Turn document errors into tool errors the agent can read and act on."""
    try:
        return fn()
    except DocError as exc:
        raise ToolError(str(exc)) from exc


def register(mcp: MCPServer, store: DocStore) -> None:
    """Register the orchestration tools, resources and prompts on an MCP server."""

    # ---- Tools -----------------------------------------------------------

    @mcp.tool()
    def list_docs(kind: str = "") -> str:
        """List the orchestration documents (workflows, roles, conventions, prompts).

        Args:
            kind: Optional filter: workflow, role, convention or prompt
        """
        docs = tool_call(lambda: store.all(kind or None))
        if not docs:
            return "No documents found."
        return "\n".join(
            f"- [{d.kind}] {d.id} (v{d.version}, {d.status}): {d.title} - {d.summary}" for d in docs
        )

    @mcp.tool()
    def get_doc(kind: str, id: str) -> str:
        """Read one orchestration document in full, including its front matter.

        The returned hash identifies this exact version; pass it as base_hash to propose_edit.

        Args:
            kind: workflow, role, convention or prompt
            id: The document id (see list_docs)
        """
        doc = tool_call(lambda: store.get(kind, id))
        return f"{format_header(doc)}\n\n{doc.raw}"

    @mcp.tool()
    def get_workflow(id: str) -> str:
        """Read a workflow playbook together with every role and convention it depends on.

        Call this before starting work that the workflow covers.

        Args:
            id: The workflow id (see list_docs kind="workflow")
        """

        def build() -> str:
            workflow = store.get("workflow", id)
            parts = [format_doc(workflow)]
            for role_id in workflow.meta.get("roles", []):
                parts.append(format_doc(store.get("role", role_id)))
            for conv_id in workflow.meta.get("conventions", []):
                parts.append(format_doc(store.get("convention", conv_id)))
            return "\n\n=====\n\n".join(parts)

        return tool_call(build)

    @mcp.tool()
    def search_docs(query: str, limit: int = 8) -> str:
        """Search the orchestration documents by keyword.

        Args:
            query: Keywords (e.g. "code review", "handoff", "python")
            limit: Maximum number of results (default 8)
        """
        terms = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) > 1]
        if not terms:
            raise ToolError("Query must contain at least one keyword.")
        scored = sorted(((score_doc(d, terms), d) for d in store.all()), key=lambda x: -x[0])
        hits = [d for s, d in scored if s > 0][: max(1, limit)]
        if not hits:
            return "No documents matched. Try other keywords or list_docs."
        return "\n---\n".join(format_header(d) for d in hits)

    @mcp.tool()
    def propose_edit(kind: str, id: str, new_content: str, rationale: str, base_hash: str = "") -> str:
        """Propose a change to an orchestration document, or a new one, for human review.

        This never changes the live document. Send the complete new file, front matter
        included, and bump its version.

        Args:
            kind: workflow, role, convention or prompt
            id: The document id (lowercase letters, digits and hyphens)
            new_content: The full proposed document, front matter included
            rationale: Why the change is needed, and what prompted it
            base_hash: The hash from get_doc for the version you edited; empty for a new document
        """
        meta = tool_call(
            lambda: proposals.create_proposal(store, kind, id, new_content, rationale, base_hash)
        )
        return (
            f"Proposal {meta['proposal_id']} recorded for review "
            f"({meta['action']} {meta['target']}). The live document is unchanged."
        )

    @mcp.tool()
    def list_proposals() -> str:
        """List pending proposed edits to the orchestration documents."""
        items = proposals.list_proposals(store)
        if not items:
            return "No pending proposals."
        return "\n".join(
            f"- {p['proposal_id']}: {p['action']} {p['target']} (by {p['author']}, {p['created']})"
            for p in items
        )

    @mcp.tool()
    def get_proposal(proposal_id: str) -> str:
        """Read a pending proposal: its rationale and diff.

        Args:
            proposal_id: The id from list_proposals
        """
        folder = tool_call(lambda: proposals.proposal_folder(store, proposal_id))
        return (folder / "proposal.md").read_text("utf-8")

    # ---- Resources -------------------------------------------------------

    @mcp.resource(
        "orchestration://index",
        name="orchestration-index",
        title="Orchestration documents",
        mime_type="text/markdown",
    )
    def index_resource() -> str:
        """Index of every orchestration document."""
        return "\n".join(
            f"- orchestration://{d.kind}/{d.id}: {d.title} (v{d.version}, {d.status})"
            for d in store.all()
        )

    @mcp.resource(
        "orchestration://{kind}/{doc_id}",
        name="orchestration-doc",
        title="Orchestration document",
        mime_type="text/markdown",
    )
    def doc_resource(kind: str, doc_id: str) -> str:
        """One orchestration document, front matter included."""
        return store.get(kind, doc_id).raw

    # ---- Prompts ---------------------------------------------------------
    # One MCP prompt per prompts/*.md. New prompt files need a server restart to
    # appear; edits to existing ones are picked up on the next render.

    for doc in store.all("prompt"):
        if doc.status == "deprecated":
            continue
        mcp.add_prompt(
            Prompt(
                name=doc.id,
                title=doc.title,
                description=doc.summary,
                arguments=[
                    PromptArgument(
                        name=a["name"],
                        description=a.get("description"),
                        required=bool(a.get("required", False)),
                    )
                    for a in doc.meta.get("arguments", [])
                ],
                fn=_prompt_renderer(store, doc.id),
            )
        )


def _prompt_renderer(store: DocStore, prompt_id: str):
    def render(**arguments: Any) -> str:
        return render_template(store.get("prompt", prompt_id).body, arguments)

    return render


__all__ = ["INSTRUCTIONS", "KINDS", "register"]
