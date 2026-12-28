# agent-orchestrator-dev

Multi-agent orchestration for software projects. Claude plans a small team of subagents for multi-part work, runs independent parts in parallel, checks each result with the task's own check commands, and keeps resumable run state. This is the developer plugin. An optional GitHub repo flow adds pull requests, review, security checks and gated deploys.

## What it does

- Sizes the task and designs a small team of specialist agents for it.
- Plans the work as dependency waves, so independent parts run in parallel.
- Runs each task's verify commands from your approved plan before accepting its result.
- Keeps run state on disk, so an interrupted run can be resumed.
- Writes a local live dashboard as an HTML file.
- Optional: with a GitHub repo, it works through branches, pull requests, review, security checks and deploys that wait for your approval.

## Install

```bash
claude plugin marketplace add TheCoder30ec4/agent-orchestrator-skill
claude plugin install agent-orchestrator-dev@agent-orchestrator
```

Install one plugin only. Both plugins register hooks, so installing both would show reminders twice. The other plugin is `agent-orchestrator-everyday`. Restart Claude Code or run `/reload-plugins` after installing.

Requirements: Claude Code, Python 3.8 or newer as `python3`, and no pip packages. The repo flow also needs `git` and `gh` 2.40.0 or newer.

## Hooks

The plugin registers these hooks. Each one runs `python3 ${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/scripts/orch.py hook <name>` using only the Python standard library.

| Event | What it does |
|---|---|
| `UserPromptSubmit` | Adds a reminder to use the skill for multi-part work, and in Plan Mode. |
| `SessionStart` | Reports a run that is not finished. |
| `PreToolUse` on `Write`, `Edit`, `MultiEdit`, `NotebookEdit` | Enforces file ownership and the task deadline. Asks before edits to the plugin's own files. |
| `PreToolUse` on `Bash` | Enforces the deadline. Asks before commands that skip a check. Guards merges and pushes. |
| `PreToolUse` on `Agent`, `Task` | Limits which agents a feature orchestrator may start, and records which task ids a judge is asked to check. It does not enforce deadlines. |
| `SubagentStart`, `SubagentStop` | Records which agents ran. |
| `StopFailure` on rate limits | Records the rate-limit failure. |

Hooks can deny a tool call or ask you to confirm it.

## What it runs and writes

In your project, it writes:

- `.claude/orchestrator/`: run state and the dashboard. It includes its own `.gitignore`, so run state stays out of git.
- `.claude/agents/orch-*.md`: temporary agent files for a run, plus a small `.claude/agents/.gitignore`. `run close` removes the temporary files.
- `plans/`: generated plan files, one per feature, plus an index.

Outside the project, it writes to `~/.claude/orchestrator/` (or `$CLAUDE_CONFIG_DIR`): a cache of usage limits, cost history, lessons, a hook marker, and a registry of reusable agents. `agent promote --to user` also writes an agent file to `~/.claude/agents/`, but only when you ask.

It runs:

- `git` commands, locally.
- `claude -p "/usage"` and `claude --version`, to read your session limit. Set `ORCH_NO_USAGE=1` to turn this off.
- The verify commands of a plan you approved. They run with your normal user permissions and can do whatever the approved command does, including network access.
- `gh` commands, in the repo flow and for the GitHub issue commands (`backlog publish`, `issues`). Read-only checks, such as login status and repository settings, can run before you approve the flow. Changes on GitHub (settings, pull requests, reviews, merges, issues) run only after approval. `backlog publish --yes` creates GitHub issues, and `issues list` reads them.
- `git fetch` and `git push`, in the repo flow. These use the network.

`dashboard --open` opens the local dashboard file in your default browser.

## Network and data

The plugin has no server of its own and no telemetry. It sends no data to us. Network traffic happens in these cases:

- `/usage` runs through Claude Code, which may contact Anthropic for the numbers. No model call is made.
- Verify commands you approved, which may use the network.
- `gh`, `git fetch` and `git push` in the optional repo flow, and `gh` for the GitHub issue commands.

To count tokens and check limits, the plugin reads Claude Code's local transcript files and settings files. That data stays on your machine.

## Docs

- Full documentation: https://github.com/TheCoder30ec4/agent-orchestrator-skill
- Usage guide: https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/usage.md
- Configuration: https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/configuration.md
- GitHub repo flow: https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/github-flow.md

License: MIT. See https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/LICENSE
