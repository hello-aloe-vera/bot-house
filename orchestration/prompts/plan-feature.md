---
id: plan-feature
title: Plan a feature
kind: prompt
version: 1
status: active
summary: Start the feature-delivery workflow by planning a task in a given project.
arguments:
  - {name: task, description: What to build or change, required: true}
  - {name: project, description: Which project or repository, required: true}
---

Act as the planner in the feature-delivery workflow (call get_workflow with id "feature-delivery").

Project: {project}
Task: {task}

Read the relevant code first. Then give: the goal, the files to change, the approach,
and the verification steps. List open questions instead of guessing.
