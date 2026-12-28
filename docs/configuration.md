# Configuration

- [Config files](#config-files)
- [Project setup](#project-setup)
- [Custom roles](#custom-roles)
- [Limits and budgets](#limits-and-budgets)
- [Feature plans](#feature-plans)

## Config files

Configuration files are merged in this order. Later files win.

1. `plugin/skills/orchestrate/config/defaults.json`
2. `~/.claude/orchestrator/config.json` (global)
3. `<project>/.claude/orchestrator/config.json` (project)

The defaults:

```json
{
  "max_agents": 12, "max_parallel": 5, "max_depth": 2, "max_retries": 2,
  "require_approval_above_agents": 3,
  "default_model": "inherit",
  "temp_agent_prefix": "orch",
  "allow_bypass_permissions": false,
  "plan_mode_trigger": true, "enforce_ownership": true, "protect_core": true,
  "suggest_outside_plan_mode": true, "suggest_min_words": 10
}
```

`defaults.json` has more keys than this, including the `git` settings described in the [GitHub repo flow](github-flow.md). Read that file for the full list.

`feature_plans` (default `true` in the dev plugin, `false` in the everyday plugin) is also in `defaults.json`: see [Feature plans](#feature-plans).

Global files:

- Reusable agents: `~/.claude/agents/` (use `--scope user`, or `agent promote --to user`).
- Custom role templates: `~/.claude/orchestrator/roles.json`.
- Lessons: `~/.claude/orchestrator/lessons.jsonl`.

## Project setup

- `<project>/.claude/orchestrator/config.json`: limits for this repository, for example `{"max_agents": 4}`.
- `<project>/.claude/orchestrator/roles.json`: project-specific seed roles.
- `python3 install.py plugin --scope project` records the plugin in `.claude/settings.json`, so the whole team gets it.
- Run `orch.py init` once to create `.claude/agents/` before your first session. Generated agents are then hot-loaded and do not need the [fallback](architecture.md#agent-generation).
- Run state is not committed: the tool writes `.claude/orchestrator/.gitignore`, which leaves only `config.json` and `roles.json` visible to git. Edit that file to keep run history in git; it is never overwritten. `.claude/agents/.gitignore` hides only a run's temporary `orch-*.md` agents.

## Custom roles

Add roles to `~/.claude/orchestrator/roles.json` (global) or `.claude/orchestrator/roles.json` (project). They use the same fields as an agent spec, minus `name`:

```json
{
  "payments-engineer": {
    "role": "Payments Engineer",
    "description": "Implements subscription billing flows against a payment provider using test-mode keys only.",
    "objective": "Correct, idempotent billing flows with webhook handling.",
    "responsibilities": ["Implement checkout and subscription lifecycle", "Verify webhook signatures", "Write tests with mocked provider"],
    "tools": ["Read", "Grep", "Glob", "Write", "Edit", "Bash"],
    "model": "sonnet",
    "constraints": ["test-mode keys only; never call live endpoints"],
    "outputs": ["billing module", "tests"],
    "validation": ["tests pass", "webhook replay is idempotent"]
  }
}
```

A spec can then use `"extends": "payments-engineer"`. Your roles can override the built-in seed roles in `plugin/skills/orchestrate/templates/roles.json`.

To keep a good generated agent, run `orch.py agent promote orch-<run>-api --to user --as api-dev`. The skill only does this when you say yes.

To change the generated prompt structure for every agent, edit `plugin/skills/orchestrate/templates/agent.md.tmpl`.

## Limits and budgets

Cost, time and limits for the dev plugin:

- **Manager on Opus.** Use `/model opus` for the whole run. Cheaper models do the work, and a task that fails twice moves up one tier.
- **Skills per agent:** up to 3 preloaded. Installing new ones needs your yes. Code-writing agents also carry [ponycave](https://github.com/TheCoder30ec4/ponycave-skill).
- **Every run has a deadline and a budget**, read from `/usage`. The plan shows each task's due time before you approve it.
- **Every run ends.** Work that no longer fits is cut to a backlog (lowest priority first). Only blockers can be added mid-run, and review rounds are capped.

Costs and times are estimates. Hooks stop subagents, not the main session. The main session is refused new work instead.

Every subagent has its own context window. Set `maxTurns` and `effort` per agent spec to bound cost. In headless runs, use `--max-budget-usd`.

| Limit | Enforced by |
|---|---|
| `max_agents` | `team create`, `run init`, `plan --check` |
| `max_parallel` | waves are split |
| `max_depth` | nesting via `parent`; also capped by `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` |
| `max_retries` | `task start` and `task retry` refuse beyond 1 + max_retries attempts, then escalate to you |
| Duplicate tasks | duplicate ids or normalized titles are rejected |
| Dependencies | cycles and unknown deps are rejected; `task start` refuses unmet deps |
| File ownership | hook denies Write/Edit outside `owns` or inside `must_not_modify`; `task done` audits `files_changed` |
| No overwriting | the factory never touches files it did not generate |
| Core protection | hook asks before any edit to the orchestrator's own files |
| Permissions | `bypassPermissions` agents are blocked by default; destructive or external actions need your approval |
| Isolation | `isolation: "worktree"` for risky tasks in git repos |

## Feature plans

| Setting | Default | Effect |
|---|---|---|
| `feature_plans` | `true` (dev), `false` (everyday) | For a plan **without** `features`, derive one feature per writing agent that has a task. Each gets a plan file in `plans/` and one warning, and no feature orchestrator |
| `max_depth` | `2` | Below 2 the run is flat: no feature orchestrators |
| `max_parallel` | `5` | With declared features, `task start` refuses while this many agents are working |
| `max_agents` | `12` | Agents plus feature orchestrators must fit |

The environment variable `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH`, when set to a number below 2, also makes a run flat. A plan with declared `features` always gets plan files, whatever `feature_plans` says. Plan files live in `plans/` in the project root, not under `.claude/`. They are generated: never edit them by hand.

## Contributor team

| Setting | Default | Effect |
|---|---|---|
| `issues.label` | `agent-ok` | The label that approves an issue |
| `issues.max_per_run` | `3` | Most issues taken in one run (1 to 10). The plan's `issues.max_per_run` overrides it |

The plan block `issues` (`enabled`, `max_per_run`, `verify`) turns the team on. See [usage](usage.md#approved-issues-and-the-contributor-team).
