---
id: feature-delivery
title: Feature delivery
kind: workflow
version: 1
status: active
summary: Plan, implement, review and ship a feature in one of my personal projects.
roles: [planner, implementer, reviewer]
conventions: [python-projects]
---

## When to use
Any change that adds or alters behaviour and takes more than a few lines.

## Steps
1. **Plan** (`planner`): restate the goal, list the files to change and how to verify it.
   Hand the plan to the implementer. Stop and ask the user if requirements are ambiguous.
2. **Implement** (`implementer`): make the change on a branch, following the conventions.
   Run the verification steps from the plan. Hand off the diff and the test output.
3. **Review** (`reviewer`): check the diff against the plan and the conventions.
   Return either "approved" or a list of required changes, which go back to step 2.
4. **Ship**: the user merges. Agents never push to `main` or deploy on their own.

## Exit criteria
- The plan's verification steps pass and their output is recorded.
- The reviewer approved the final diff.
