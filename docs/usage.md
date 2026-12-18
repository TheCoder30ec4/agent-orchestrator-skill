# Using agent-orchestrator

How to run the plugin from each Claude Code surface. For install steps, see the [README](../README.md#install). The examples use the dev skill name. For the everyday plugin, replace `agent-orchestrator-dev` with `agent-orchestrator-everyday`.

- [Install options and auto-update](#install-options-and-auto-update)
- [Command line](#command-line)
- [Plan Mode](#plan-mode)
- [Authorizing agent spawning](#authorizing-agent-spawning)
- [Live dashboard](#live-dashboard)
- [The orch.py command](#the-orchpy-command)
- [VS Code](#vs-code)
- [Claude Desktop and claude.ai](#claude-desktop-and-claudeai)

## Install options and auto-update

The README shows the two main ways to install. This section has the rest.

`install.py plugin` options:

```bash
python3 install.py plugin --variant dev          # default; or --variant everyday
python3 install.py plugin --variant everyday --local   # use this checkout, skip auto-update
python3 install.py plugin --no-auto-update       # GitHub source, but do not enable auto-update
python3 install.py plugin --scope project        # record the plugin in .claude/settings.json for the whole team
```

Install one variant only. Both would double the hook reminders.

To try the plugin without installing it: `claude --plugin-dir ~/agent-orchestrator/plugin` (dev) or `--plugin-dir ~/agent-orchestrator/plugin-everyday`.

**Plain skill plus hooks (no plugin system).** This is the fallback.

```bash
python3 install.py skill --scope user                 # ~/.claude/skills/orchestrate + hooks merged into ~/.claude/settings.json
python3 install.py skill --scope project --project .  # .claude/skills/orchestrate + .claude/settings.json
python3 install.py uninstall --scope user
```

Existing settings are backed up (`settings.json.bak-<timestamp>`) and preserved. Only this project's hook entries are added or removed.

### Auto-update

Claude Code leaves auto-update **off** for third-party marketplaces. `install.py` turns it on for this one, unless you pass `--local` or `--no-auto-update`. It writes `extraKnownMarketplaces.agent-orchestrator.autoUpdate: true` to your settings. It saves a `.bak` file first and prints the change. To do it yourself: `/plugin` > Marketplaces tab > select `agent-orchestrator` > Enable auto-update.

- Claude Code checks in interactive sessions after your first message, with a random delay of up to 10 minutes. The update is applied on disk and takes effect on the next launch or `/reload-plugins`.
- Updates are detected by the `version` in the plugin's `plugin.json`, so every release bumps it.
- `DISABLE_AUTOUPDATER=1` (and the related variables) turns auto-update off. `FORCE_AUTOUPDATE_PLUGINS=1` keeps plugin auto-update on when Claude Code's own updater is off. Plugin auto-update may be skipped on package-manager installs unless that variable is set (unverified).
- Docs: <https://code.claude.com/docs/en/plugins/loading.md> and <https://code.claude.com/docs/en/plugins/host-marketplace.md>

## Command line

```bash
claude                                   # then Shift+Tab to Plan Mode and describe the project
claude --permission-mode plan            # start in Plan Mode
> /agent-orchestrator-dev:orchestrate Build a task manager with auth, DB, React UI, Docker and tests
> /agent-orchestrator-dev:orchestrate status # or: resume
```

Headless or CI use works with subagents. Agent teams are not available in `-p`.

```bash
claude -p "Build … This is a non-interactive run: proceed without questions." \
  --permission-mode acceptEdits --allowedTools Bash Read Write Edit Glob Grep Agent Skill
```

In headless runs, use `--max-budget-usd` to cap cost.

## Plan Mode

Claude Code has no "Plan Mode entered" hook event. What exists is the `permission_mode` field on every hook input. The plugin's `UserPromptSubmit` hook checks it. When it is `"plan"`, the hook injects context that tells Claude to use the installed variant's `orchestrate` workflow (`agent-orchestrator-dev:orchestrate` or `agent-orchestrator-everyday:orchestrate`). This happens on every prompt you submit in Plan Mode. It was verified live: `claude -p --permission-mode plan` received the injected context.

Limits and controls:

- The hook fires when you **submit a prompt** while in Plan Mode. It does not fire when you toggle into it.
- To skip the hook for one prompt, add `[no-orchestrate]` to the prompt.
- To disable it, set `"plan_mode_trigger": false` in a [config file](configuration.md#config-files).
- In Plan Mode, Claude writes only the plan file: the team specs and tasks as an `orch-plan` block. Agents are created only after you approve the plan (ExitPlanMode).
- Outside Plan Mode, the same hook adds a short hint when a prompt looks like multi-part work. That means at least `suggest_min_words` words plus a keyword such as build, research, app or pipeline. The hint tells Claude to load the skill, and the skill's sizing step keeps small tasks direct. You can also call the skill yourself with `/agent-orchestrator-dev:orchestrate <task>`. Set `"suggest_outside_plan_mode": false` to turn the hint off.

## Authorizing agent spawning

Claude Code's built-in rule is to spawn subagents only when the user asks. Live testing showed that this applies even with the skill loaded: Claude planned a team, then declined to spawn it. So the skill spawns a team only when you have asked, in one of these ways:

1. You ask for agents or a team in the conversation.
2. You approve a plan that contains the team. Plan Mode approval counts.
3. **Standing opt-in:** your own CLAUDE.md says so. Add it with:

```bash
python3 install.py authorize --scope user                  # appends one marked line to ~/.claude/CLAUDE.md
python3 install.py authorize --scope project --project .   # or only for one repo
python3 install.py unauthorize --scope user                # revoke
```

The line it adds is visible, editable and removable:

`<!-- agent-orchestrator:authorize --> When the agent-orchestrator `orchestrate` skill sizes a task as a team, you may spawn the subagents it plans without asking me first.`

The plugin never grants itself this permission. Without the line, outside Plan Mode, the skill shows the team and asks before spawning.

## Live dashboard

Each run writes `.claude/orchestrator/dashboard.html`. It shows the session limit, deadline, progress, tokens, what is running, the plan, the backlog and problems. Open it once and it refreshes itself.

```bash
python3 plugin/skills/orchestrate/scripts/orch.py dashboard --open
python3 plugin/skills/orchestrate/scripts/orch.py usage
```

The dashboard only displays. Approvals and questions stay in Claude Code. Token counts come from Claude Code's transcript files. They show as unavailable if that format changes.

To see the page without running agents, see [working on the dashboard](../CONTRIBUTING.md#working-on-the-dashboard).

## The orch.py command

The bookkeeping CLI is useful on its own as well:

```bash
ORCH="python3 plugin/skills/orchestrate/scripts/orch.py"
$ORCH env                          # capability report for this environment
$ORCH plan --check plan.md --mermaid
$ORCH status --full                # execution report (also written to report.md)
$ORCH agent validate --all         # lint every agent file, including hand-written ones
$ORCH stats                        # roles that fail repeatedly, vague definitions
```

Run `$ORCH --help` for the full list of commands.

Example `status` output:

```
PROJECT: Task app   (run taskapp-1f3a, ACTIVE)
Progress: 3/6 tasks (50%)   Verified subagent spawns (hook log): 4 started, 3 finished
| Agent | Responsibility | Status |
| orch-taskapp-1f3a-architect | System Architect | COMPLETED |
| orch-taskapp-1f3a-api | Backend Engineer | RUNNING |
| orch-taskapp-1f3a-ui | Frontend Engineer | RUNNING |
| orch-taskapp-1f3a-qa | QA Engineer | PENDING |
```

## VS Code

The VS Code extension shares `~/.claude/settings.json`, plugins, skills and hooks with the CLI, so one install covers both.

- Use the mode selector (or `/plan`) for Plan Mode. The plan opens as a Markdown document, including the team tree and the `orch-plan` block.
- Subagents appear as progress rows. You can inspect hooks under Customize > Hooks.
- Agent teams run in-process only. Split panes are not supported in the VS Code terminal.

## Claude Desktop and claude.ai

- **Desktop (Code tab):** shares CLAUDE.md, skills, hooks, plugins and settings with the CLI. Everything works except agent teams, which are not available there. It uses subagents instead.
- **claude.ai (uploaded skill ZIP):**
  - No subagents, hooks or plugins.
  - The skill still runs its phases, but it executes the plan itself, role by role, and says that no agents were spawned.
  - Run state lives only in the sandbox.
  - To build the ZIP, run `python3 install.py zip`, then upload `dist/orchestrate-skill.zip` under Customize > Skills.
- Run `orch.py env` to see the live capability table and fallbacks. `plugin/skills/orchestrate/reference/environments.md` has the full matrix.
