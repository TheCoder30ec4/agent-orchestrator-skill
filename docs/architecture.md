# Architecture

How the plugin works inside, and how to extend it.

- [What the skill provides](#what-the-skill-provides)
- [How a request flows](#how-a-request-flows)
- [Claude Code primitives](#claude-code-primitives)
- [Agent generation](#agent-generation)
- [How agents communicate](#how-agents-communicate)
- [State](#state)
- [Features and the hierarchy](#features-and-the-hierarchy)
- [Safety guards](#safety-guards)
- [Layout](#layout)
- [Extending](#extending)
- [Testing](#testing)

## What the skill provides

| You get | How |
|---|---|
| Task sizing: direct, one specialist, or a team | Skill workflow (`orchestrate`) |
| Agents generated per task, as native `.claude/agents/*.md` files | `orch.py` Agent Factory, from JSON specs written by Claude |
| Execution plan: tasks, owners, dependencies, parallel waves, critical path | `orch-plan` block, checked by `orch.py plan --check` |
| Real parallel delegation | Several Agent tool calls in one message per wave |
| File ownership boundaries | Globs per agent; the `PreToolUse` hook denies writes outside them |
| Standard reporting | Every agent ends with an `ORCH_REPORT` JSON block |
| Persistent, resumable state and reports | `.claude/orchestrator/runs/<id>/` |
| Plan Mode activation | `UserPromptSubmit` hook (checks `permission_mode == "plan"`) |
| Proof that spawns were real | `SubagentStart`/`SubagentStop` hooks log every spawn |
| Self-improvement | `stats` and `lessons`; agent promotion only with your approval |

## How a request flows

```
User request
   │
   ▼
Main session = Master Orchestrator  (skills/orchestrate/SKILL.md)
   │  0 orient   ── orch.py env / lessons / resume check
   │  1 size     ── direct │ 1 specialist │ team
   │  2 understand + architect  (contracts first)
   │  3 design team  ── JSON agent specs (extends seed roles or invents new ones)
   │  4 plan  ── orch-plan block → orch.py plan --check (DAG, waves, ownership, limits)
   │        ── Plan Mode: written to the plan file, wait for approval
   │  5 execute ── orch.py run init → .claude/agents/orch-<run>-*.md (native subagents)
   │        ── per wave: task start → parallel Agent calls → ORCH_REPORT → verify → task done/fail/retry
   │  6 integrate + validate ── tests, e2e, fix tasks routed to the owners
   ▼
Final report  (orch.py status --full → report.md, run close)
```

## Claude Code primitives

| Piece | Implemented as |
|---|---|
| **Skill** (`orchestrate`) | Workflow and judgement: sizing, decomposition, team design, validation |
| **Subagents** | Runtime-generated `.claude/agents/*.md`, invoked by `subagent_type`. Isolated contexts, own tools and models |
| **Agent teams** (experimental) | Used when `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` is set and the session is interactive. Otherwise subagents |
| **Hooks** | Plan Mode trigger, resume notice, ownership and core protection, spawn logging |
| **Scripts** (`orch.py`) | Deterministic work only: validation, file generation, registry, DAG maths, state, reports |
| **MCP** | Optional. Give an agent `mcp__server__tool` names in `tools`; the validator accepts them |

The orchestrator is the **main session**, not a separate agent file. Only the main thread can talk to you, approve plans and lead a team.

The hierarchy works like this:

- Visual grouping (`group`) is just a label.
- Real nesting (`parent`) only happens when an agent itself spawns sub-agents. It is capped by `max_depth` and the platform's spawn depth.

## Agent generation

Claude writes one spec per agent. The full schema is in `plugin/skills/orchestrate/reference/protocol.md`.

```json
{"name": "api", "extends": "backend", "owns": ["backend/**"], "must_not_modify": ["contracts/**"],
 "depends_on": ["architect"], "model": "sonnet",
 "validation": ["pytest -q backend passes", "every contract endpoint implemented"]}
```

The Agent Factory (`orch.py agent create`, `team create` and `run init`) then does the following:

- Merges the spec with the seed role it `extends`, if any, from `templates/roles.json`. Your own [roles](configuration.md#custom-roles) can override seeds.
- Validates the spec:
  - Required fields and list types.
  - Kebab-case name.
  - Known tools (MCP tools are allowed).
  - Model, permissionMode, effort, color and isolation values.
  - `bypassPermissions` is blocked unless config allows it.
  - Ownership conflicts.
  - Vague wording ("various", "etc", "help with").
  - Team size and nesting depth.
- Renders native frontmatter (`name`, `description`, `tools`, `model`, and so on) plus a system prompt containing:
  - objective, responsibilities, expertise
  - inputs and outputs
  - ownership boundaries
  - dependencies and constraints
  - validation criteria and the mandatory report format
- Writes `.claude/agents/orch-<run>-<name>.md` (run scope), `.claude/agents/<name>.md` (project) or `~/.claude/agents/<name>.md` (user). It **refuses to overwrite** any file it did not generate, and its own files only with `--force`.
- Registers the agent in `.claude/orchestrator/registry.json` (or the user registry) with status and history.

The Claude Code docs say agent files added mid-session are hot-reloaded within seconds. **In live tests the reload was asynchronous and slow:**

- Spawns made 0 to 35 s after writing the file returned "Agent type … not found".
- The same agent loaded later in the session.

So the skill does this:

- On "not found", it delegates the task straight away to `general-purpose`, with `orch.py agent prompt <name>` (an `<agent-definition name="…">` block) at the top of the prompt.
- It uses the native `subagent_type` again in later waves.

Ownership is still enforced for these fallback agents. The PreToolUse hook reads the subagent's first prompt from `<session transcript>/subagents/agent-<agent_id>.jsonl` and finds the generated agent name in it. That path layout was observed, not documented, so this is best-effort. If it changes, fallback agents become unrestricted. The `task done` ownership audit remains as a second check.

## How agents communicate

Agents do not talk to each other directly. The orchestrator is the hub.

1. **Contracts.** An early task writes shared interfaces to files (for example `contracts/`). Parallel agents build against them.
2. **Delegation message.** For each task, the Agent tool prompt contains the task id, context, contract paths, acceptance criteria, ownership reminder and retry feedback.
3. **ORCH_REPORT.** Each agent's final message ends with JSON containing `status`, `task`, `completed`, `files_changed`, `dependencies`, `issues`, `remaining` and `validation`.
4. **Verification.** The orchestrator runs the checks itself. Then `orch.py task done --report -` stores the report. It warns about missing fields, a status that is not done, and files outside the agent's ownership.
5. **Change requests.** An agent that needs a change outside its boundary lists it in `issues`. The orchestrator routes it to the owner with `orch.py task add`.
6. **Agent teams** (when enabled). Teammates can also message each other through `SendMessage`. State is still mirrored in `orch.py task`.

## State

- Each run lives in `.claude/orchestrator/runs/<id>/`, with its tasks, reports and `report.md`.
- The live page is `.claude/orchestrator/dashboard.html`. See [the dashboard](usage.md#live-dashboard).
- The agent registry is `.claude/orchestrator/registry.json` (project) or the user registry.
- Lessons are stored in `~/.claude/orchestrator/lessons.jsonl`.
- Native task tools: if your model has `TaskCreate`/`TaskList`, you can mirror tasks there. `orch.py` stays the persistent source of truth.

## Features and the hierarchy

For a plan with `features`, `run init` creates one feature orchestrator per feature (`<slug>-lead`, from the `feature-lead` seed role) and makes it the parent of that feature's agents. The main session starts and closes features, the feature orchestrators run the task loop for their own feature, and agents do one task each.

- `run.json` stays the only source of truth. It holds `features`, `feature_order`, `hierarchy` (`nested` or `flat`) and, per task, `feature`, `steps`, `claim` and `now`. Older runs without these keys still work.
- `plans/<slug>.md` and `plans/INDEX.md` are written from `run.json` after every command that changes it. They are never parsed back. Each starts with a marker comment holding the run id, and a file without that marker is never replaced. A failed write is logged in `hook_errors.log`.
- A hook limits what feature orchestrators and agents may run: orchestrators only the `task` and `feature update` commands of their own feature; agents only `feature update` on their own tasks; nobody but the main session runs `feature start|done` or `run` actions. Agents cannot edit plan files by hand. The hook works without the repo flow, through `bash -c`, and for fallback agents (found by the `<agent-definition>` header).
- Flat mode (nesting depth below 2) creates no orchestrators: the main session runs the features.

The full contract is in [design/feature-plans.md](design/feature-plans.md).

## Safety guards

- **No false "done".** `task done` runs each task's `verify` commands. It refuses if one fails, if the task was never started, or if the report does not say done.
- **Nothing silently lost.** Concurrent commands queue. A damaged state file recovers from the last good copy. A PR that was created but not recorded is picked up again.
- **Nothing silently off.** `orch.py doctor` (also run at `run init`) and `status` report hooks that failed or never ran.
- **Never blocked forever.** A task that runs out of retries moves to the backlog with everything that depends on it, and the wrap-up task still runs.

These are guards, not guarantees. A weak `verify` command still passes weak work, and hooks stop accidents, not a determined agent. The table of limits is in [configuration](configuration.md#limits-and-budgets).

## Layout

```
.claude-plugin/marketplace.json     marketplace listing both plugins
plugin/                             source tree AND the dev release (agent-orchestrator-dev)
plugin-lite/                        Markdown-only edition for Anthropic's plugin directory (written by hand)
plugin-everyday/                    GENERATED, committed: plugin/ + variants/everyday/ (do not edit by hand)
variants/everyday/                  overlay for the everyday release (+ exclude.txt)
scripts/build_variants.py           regenerates plugin-everyday/ (--check verifies it is in sync)
scripts/demo_dashboard.py           builds a dashboard from invented data
scripts/fetch_pokemon_sprites.py    downloads avatar artwork
plugin/.claude-plugin/plugin.json
plugin/hooks/hooks.json             UserPromptSubmit, SessionStart, PreToolUse, SubagentStart/Stop
plugin/skills/orchestrate/
  SKILL.md                          the orchestrator workflow
  reference/{protocol,environments,deploy}.md
  templates/{agent.md.tmpl,roles.json}
  config/defaults.json
  scripts/orch.py                   agent factory, registry, planner, task manager, env check, hooks
install.py                          plugin / skill+hooks / zip / uninstall
tests/                              unit tests (test_*.py) and tests/e2e/
docs/                               these docs; docs/design/ holds maintainer design notes
```

The nine separate scripts in the original proposal (create_agent, create_team, register, validate, list, remove, generate_plan, task_manager, validate_environment) are subcommands of one `orch.py`. They share one parser, one registry and one state format. This avoids nine copies of the same plumbing.

## Extending

- **New roles:** add them to `roles.json`. See [custom roles](configuration.md#custom-roles).
- **New agent prompt structure:** edit `templates/agent.md.tmpl`.
- **New CLI commands:** `orch.py` is a single stdlib module. Add a `cmd_*` function and a subparser, then add a test.
- **New hooks:** add a `hook_<name>` function and register it in `plugin/hooks/hooks.json`. Keep hooks fail-open (exit 0).
- **MCP:** give agents MCP tools by listing `mcp__<server>__<tool>` in their `tools`.
- **Changes to `plugin/` or `variants/`:** rebuild `plugin-everyday/`. See [CONTRIBUTING](../CONTRIBUTING.md#how-the-repo-is-laid-out).

## Testing

There are three tiers.

1. **Unit tests**, in `tests/test_*.py`. They need no network and no Claude. They cover the factory, validation, plans, state, hooks, packaging and the docs. Run them with `make test`.
2. **Plugin validation:** `claude plugin validate plugin` and `claude plugin validate plugin-everyday`.
3. **End-to-end tests**, in `tests/e2e/`. They run live acceptance scenarios T1 to T7 with the real `claude` CLI. They **cost real tokens** (they are budget-capped), and CI does not run them.

```bash
make test                                           # unit tests
claude plugin validate plugin
python3 tests/e2e/run_e2e.py T1 --workdir /tmp/e2e  # paid: live acceptance test T1
```

The e2e tests only count evidence from the stream-json transcript and the files on disk:

- Agent tool_use events
- hook-logged SubagentStart events
- run state
- scenario commands

Run them only for changes to the skill workflow or hooks. See [CONTRIBUTING](../CONTRIBUTING.md#running-tests).

With an `issues` block in the plan, a `community` feature adds a lead, contributors and QA agents that fix approved GitHub issues after the planned work. See [the contract](design/contributor-team.md).
