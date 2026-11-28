# What works where

Run `ORCH env` to see what this session supports.

| Capability | Claude Code (terminal, VS Code, desktop) | claude.ai skill upload |
|---|---|---|
| `/orchestrate` skill | yes | yes |
| Helper agents (Agent tool) | yes | no: do the steps yourself, in order |
| Plan Mode and automatic hints | yes | no: show the plan in chat |
| Saved run state (resume later) | yes | no |
| Files saved in `outputs/` | yes | only inside the temporary workspace |

## If something is missing
- **Agent "not found" right after setup:** normal, new agents load a little late. Give the task to `general-purpose` with the output of `ORCH agent prompt <name>` at the start of the prompt.
- **No agents available:** do each role yourself, one at a time, and tell the user no agents were used.
- **No hooks:** nothing runs automatically, so the user starts with `/orchestrate`. File ownership is then by instruction only.
- **Agents only start when the user asks** (a request, plan approval, or their own opt-in in CLAUDE.md).
