# Troubleshooting

Before you open an issue, see [CONTRIBUTING](../CONTRIBUTING.md#before-opening-an-issue) for the diagnostics to collect.

| Symptom | Fix |
|---|---|
| Plan Mode does not trigger the workflow | Check `orch.py env` > "Plan Mode auto-trigger hook". Make sure the plugin is enabled (`/plugin`), or reinstall the hooks with `install.py skill`. The hook fires on prompt submit, not on mode toggle. |
| `Agent type 'orch-…' not found` | Expected right after `run init`. Claude Code loads new agent files asynchronously. The skill falls back to general-purpose (ownership is still enforced) and uses the native agents once they have loaded. A brand-new `.claude/agents/` directory may need a restart. Run `orch.py init` once per project. |
| Claude plans a team but does it alone | It has no spawning authorization. Approve the plan, ask for a team, or add the opt-in line with `install.py authorize`. See [authorizing agent spawning](usage.md#authorizing-agent-spawning). |
| You need to see what the hooks receive | Start Claude with `ORCH_HOOK_LOG=/tmp/orch-hooks.jsonl` set. Every hook call and its payload is appended to that file. |
| `task start` refuses | Read the message: dependency not done, already done (resume protection), or retry limit reached. |
| Write denied by "agent-orchestrator" | Ownership is working as designed. Re-split `owns`, or route the change to the owner. |
| `run X is still active` | Resume it (`/agent-orchestrator-dev:orchestrate resume`), or run `orch.py run close --status aborted`. |
| Invalid agent file | `orch.py agent validate <name or path>` |
| Hook errors | Hooks never block on internal errors. They print to stderr. Run `echo '{}' \| python3 …/orch.py hook session` to debug. |
| Python not found (Windows) | Make sure `python3` is on PATH, or edit the commands in `hooks/hooks.json` to use `py -3`. |
| Auto-update does not run | See [auto-update](usage.md#auto-update). |
