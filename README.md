# bot-house

A personal MCP server that gives my agents shared orchestration workflows and tooling.

It serves a folder of source-of-truth documents ([orchestration/](orchestration/)) over MCP: workflow playbooks, agent role definitions, project conventions and prompt templates. Agents read these before starting a task and follow them. They can't edit them directly; instead they call `propose_edit`, and a human reviews and applies the change.

## Tools

- `list_docs`, `get_doc`, `search_docs`: browse and search the documents
- `get_workflow`: fetch a playbook along with the roles and conventions it depends on
- `propose_edit`, `list_proposals`, `get_proposal`: suggest changes for human review

Prompt templates in `orchestration/prompts/` are also exposed as MCP prompts.

## Running

```sh
uv run bot-house
```

Configuration is through environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `MCP_HOST` | `127.0.0.1` | Interface to bind (keep it behind a TLS proxy) |
| `MCP_PORT` | `8000` | Port |
| `MCP_AUTH_TOKEN` | none | Bearer token; required unless bound to loopback |
| `MCP_ALLOWED_HOSTS` | none | Comma-separated Host headers to accept |
| `ORCHESTRATION_DIR` | `./orchestration` | Folder of orchestration docs |

## Reviewing proposals

```sh
uv run scripts/apply_proposal.py              # list pending proposals
uv run scripts/apply_proposal.py show <id>    # rationale and diff
uv run scripts/apply_proposal.py apply <id>   # write the change, then commit it
uv run scripts/apply_proposal.py reject <id>
```

See [orchestration/README.md](orchestration/README.md) for the document format.
