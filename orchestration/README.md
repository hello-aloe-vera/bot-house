# Orchestration docs (source of truth)

These files are the canonical instructions agents follow. The MCP server serves them
read-only; agents suggest changes with `propose_edit`, and you apply them with
`scripts/apply_proposal.py`, then commit.

| Folder | Kind | What goes here |
|---|---|---|
| `workflows/` | `workflow` | Playbooks: steps, which role owns each step, handoffs, exit criteria |
| `roles/` | `role` | One agent role: responsibilities, allowed tools, inputs and outputs, escalation |
| `conventions/` | `convention` | Standards for your projects: code style, repo layout, decisions |
| `prompts/` | `prompt` | Prompt templates, served as MCP prompts; `{name}` placeholders become arguments |

Every file starts with front matter:

```yaml
---
id: feature-delivery        # must match the filename
title: Feature delivery
kind: workflow              # must match the folder
version: 1                  # bump on every change
status: active              # draft | active | deprecated
summary: One line shown in listings and search
roles: [planner]            # workflows: role ids, must exist
conventions: [python-projects]
arguments:                  # prompts only
  - {name: task, description: What to build, required: true}
---
```
