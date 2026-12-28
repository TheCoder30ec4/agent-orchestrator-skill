# agent-orchestrator-everyday

A plain-language helper for everyday work. You describe what you need, such as a slide deck, a web page, a document, a research summary or a daily task. Claude plans a small team of specialist agents, runs independent parts in parallel, checks each result against the brief, and saves the finished files in an outputs folder. This is the everyday plugin. It has no git, pull request or deploy flow.

## What it does

- Plans a small team of specialist agents, usually one to three, for your request.
- Runs independent parts in parallel and checks each result before accepting it.
- Saves the finished deliverables in an `outputs/` folder in your working folder, unless you say otherwise.
- Keeps run state on disk, so an interrupted run can be resumed.
- Covers decks, pages, documents, research and simple automation.
- Has no git, pull request or deploy flow. It never commits, pushes or opens pull requests.

## Install

```bash
claude plugin marketplace add TheCoder30ec4/agent-orchestrator-skill
claude plugin install agent-orchestrator-everyday@agent-orchestrator
```

Install one plugin only. Both plugins register hooks, so installing both would show reminders twice. Restart Claude Code or run `/reload-plugins` after installing.

Requirements: Claude Code and Python 3.8 or newer as `python3`. No pip packages are needed, and there is no technical setup.

## Hooks

The plugin registers these hooks. Each one runs `python3 ${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/scripts/orch.py hook <name>` using only the Python standard library.

| Event | What it does |
|---|---|
| `UserPromptSubmit` | Adds a reminder to use the skill for multi-part work, and in Plan Mode. |
| `SessionStart` | Reports a run that is not finished. |
| `PreToolUse` on `Write`, `Edit`, `MultiEdit`, `NotebookEdit` | Enforces file ownership, so agents do not overwrite each other's files. Also enforces the task deadline, and asks before edits to the plugin's own files. |
| `SubagentStart`, `SubagentStop` | Records which agents ran. |
| `StopFailure` on rate limits | Records the rate-limit failure. |

The everyday plugin has no `PreToolUse` hook for `Bash` or for starting agents. So it does not check deadlines on shell commands, and it does not guard commands.

## What it writes

- `outputs/` in your working folder: your finished files.
- `.claude/orchestrator/`: run state. It includes its own `.gitignore`.
- `.claude/agents/orch-*.md`: temporary agent files for a run, plus a small `.claude/agents/.gitignore`. `run close` removes the temporary files.
- `plans/`: plan files, only when a plan declares features.
- Outside the project, `~/.claude/orchestrator/` (or `$CLAUDE_CONFIG_DIR`): a cache of usage limits, cost history, lessons, a hook marker, and a registry of reusable agents.

## What it runs

- `git` commands, read-only, when the working folder is a git repository: `rev-parse`, `status` and `diff`. They show which files a task changed. The plugin never commits, pushes or opens pull requests.
- `claude -p "/usage"` and `claude --version`, to read your session limit. Set `ORCH_NO_USAGE=1` to turn this off.
- The verify commands of a plan you approved. They run with your normal user permissions and can do whatever the approved command does, including network access.

## Network and data

The plugin has no server of its own and no telemetry. It sends no data to us. Network traffic can happen in these cases:

- `/usage` runs through Claude Code, which may contact Anthropic for the numbers. No model call is made.
- Verify commands you approved, which may use the network.

To count tokens and check limits, the plugin reads Claude Code's local transcript files and settings files. That data stays on your machine.

## Docs

- Full documentation: https://github.com/TheCoder30ec4/agent-orchestrator-skill
- Usage guide: https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/usage.md
- Configuration: https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/configuration.md

License: MIT. See https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/LICENSE
