# agent-orchestrator-lite

A Claude Code plugin that helps with work that is too big for one pass. Claude splits the task into features, plans a small team of subagents, runs independent work in parallel, checks every result and reports what was done and what was not.

## Install

```
/plugin install agent-orchestrator-lite --marketplace TheCoder30ec4/agent-orchestrator-skill
```

## Use it

Describe a task with several parts and ask for a team, or run the skill by name: `/agent-orchestrator-lite:orchestrate`.

Example: "Build a task manager with sign-in, a board and tests. Use a team of agents."

Claude first shows you the plan and the team, and starts agents only after you agree. A small task gets no team.

## What it writes

- `plans/INDEX.md` and one file per feature, `plans/<feature>.md`, in your project: goal, scope, tasks, agents, status and evidence. If Claude stops halfway, ask it to resume and it continues from these files.
- The code, documents or other files that you asked for.

## What it does not contain

This plugin is one skill made of Markdown instructions. It has no hooks, scripts, programs, MCP servers or network addresses, and collects no data. Subagents are Claude Code's own and use your normal permissions.

Because nothing here runs by itself, its rules are instructions that Claude follows, not limits that software enforces. File ownership, retry limits and "checked before done" depend on Claude following them. Read the results before you rely on them.

## Cost

Each subagent uses tokens of its own. The plan names the model for each task, and you can ask for fewer agents.

## License and source

MIT. Source and issues: https://github.com/TheCoder30ec4/agent-orchestrator-skill
