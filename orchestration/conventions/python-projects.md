---
id: python-projects
title: Python project conventions
kind: convention
version: 1
status: active
summary: Tooling and layout for my Python projects.
---

- Manage environments and dependencies with `uv` (`uv add`, `uv run`); commit `uv.lock`.
- Use the `src/<package>/` layout with entry points in `pyproject.toml`.
- Configure with environment variables; never commit secrets or `.env`.
- Prefer the standard library; add a dependency only when it removes real code.
