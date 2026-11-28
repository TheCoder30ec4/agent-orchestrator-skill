# Orchestration protocol reference

## Agent spec (input to the Agent Factory)

```json
{
  "name": "api",                       // short kebab-case id; becomes orch-<run>-api for run-scoped agents
  "extends": "backend",                // optional seed role from templates/roles.json (or your custom roles.json)
  "role": "Backend Engineer",          // display name
  "description": "One or two sentences: what it does (also used by Claude to route work).",
  "objective": "The single outcome this agent is responsible for.",
  "responsibilities": ["concrete duty", "..."],          // required, non-empty
  "expertise": ["..."],
  "tools": ["Read", "Grep", "Glob", "Write", "Edit", "Bash"],   // least privilege; omit = inherit all
  "disallowedTools": ["WebFetch"],
  "model": "haiku",                    // sonnet | opus | haiku | fable | inherit | claude-* id
  "skills": ["hallmark"],              // preloaded in full; at most 3
  "discipline": "ponycave",            // appends templates/ponycave.md to the prompt; null = off
  "permissionMode": "acceptEdits",     // optional; bypassPermissions blocked unless config allows
  "maxTurns": 60, "effort": "high", "isolation": "worktree", "color": "blue",
  "inputs": ["contracts/openapi.yaml"],
  "outputs": ["backend/** source", "backend tests"],     // required
  "depends_on": ["architect"],         // other agents in the team whose output it builds on
  "owns": ["backend/**"],              // globs it may write (enforced by the PreToolUse hook)
  "must_not_modify": ["contracts/**"], // globs it must never write (enforced)
  "constraints": ["no new dependencies without listing them in the report"],
  "validation": ["pytest backend passes", "all contract endpoints implemented"],  // required
  "parent": "backend-lead",            // optional: REAL nested delegation (that agent spawns this one)
  "group": "Backend Team"              // optional: visual grouping only
}
```

The spec becomes `.claude/agents/<name>.md`: native frontmatter (`name`, `description`, `tools`, `model`, …) plus a generated system prompt from `templates/agent.md.tmpl`.

Scopes:
- `run` (default): temporary, prefixed, removed by `run close`.
- `project`: `.claude/agents/`, reusable.
- `user`: `~/.claude/agents/`, reusable everywhere.

The factory never overwrites a file it did not generate. To regenerate one of its own files, pass `--force`.

## Task (in the plan)

```json
{"id": "T3", "title": "Implement task CRUD API", "agent": "api",
 "depends_on": ["T1"], "owns": ["backend/app/tasks/**"],
 "description": "what to do, precisely", "acceptance": ["pytest -q backend passes"], "weight": 2,
 "model": "haiku", "size": "M",
 "verify": ["pytest -q backend"]}
```

- `agent` is a team member's name, or `orchestrator` for work you do yourself (integration, final checks).
- `owns` narrows the agent's ownership for this task. Leave it out to use the agent's.
- `weight` is used for the critical path.
- `verify` is a list of shell commands run by `task done` in the project (or `--cwd` worktree). All must exit 0 within `verify_timeout` (600s). Required for code agents (those with a `discipline`). A follow-up added without `--verify` reuses the commands already approved for that agent.
- Unknown keys in the plan, a task or an agent are errors.
- Ownership globs: `**` crosses folders, `*` and `?` stay inside one; a directory name owns its contents. `must_not_modify` matches broadly.
- `model` (`haiku`, `sonnet`, `opus`, `fable`) overrides the agent's model. `task start` prints the model for the Agent call; from the third attempt it is one tier higher.
- `size` (`S`, `M`, `L`) is the expected usage cost; only sized tasks count against the budget.
- `priority` is `must` (default), `should` or `could`; a task inherits the priority of what depends on it. `minutes` overrides the timebox (default by size: 10, 20, 40).

## Plan block

Embed this in the plan markdown:

````markdown
```json orch-plan
{"title": "Task manager", "team": {"agents": [ ...specs ]}, "tasks": [ ...tasks ]}
```
````

`ORCH plan --check FILE` rejects any of the following:
- unknown agents or dependencies
- duplicate task ids or titles
- dependency cycles
- teams larger than `max_agents`
- invalid specs
- overlapping ownership inside one wave

It also computes the waves (topological levels, split by `max_parallel`) and the critical path.

## Delegation message template (the Agent tool `prompt`)

```
Task <ID>: <title>   (orchestration run <run-id>)

Context:
- <what already exists, decisions made, relevant files>
- Contracts: <paths>. Treat them as the source of truth; report mismatches instead of improvising.

Do:
<precise description>

Acceptance criteria (verify each, and report evidence):
- <criterion>

Boundaries: you may modify only <globs>. Anything else goes in `issues`.
<Retry only: previous attempt failed because: <feedback>. Previous report: <summary>.>

End your final message with the ORCH_REPORT block (task "<ID>").
```

## ORCH_REPORT (every agent's final message)

````
```ORCH_REPORT
{"status": "done|partial|failed|blocked", "task": "T3",
 "completed": ["..."], "files_changed": ["backend/app/tasks/routes.py"],
 "dependencies": ["contracts/openapi.yaml v1 — matched"],
 "issues": ["UI expects `dueDate`, contract says `due_date`: owner ui"],
 "remaining": [], "validation": [{"check": "pytest -q backend", "result": "pass", "evidence": "14 passed"}]}
```
````

Pass the report to `ORCH task done <id> --report -`. It checks:
- it **refuses** a task that is not in progress, has unfinished dependencies, reports a status other than done, or whose `verify` commands fail
- it warns about missing report fields, and about files outside ownership (from the report, and from what really changed in git)

Warnings mean you must look before you accept the work.

## Deadlines and budget

Each run records a clock: deadline, starting budget and how many tasks may be added (the larger of 3 or 20% of the plan).

- **Deadline:** `--hours` on `plan --check` / `run init` / `run extend`; otherwise the session reset time; otherwise 5 hours. `--hours 0` means no deadline.
- **Budget:** `--left`, else `claude -p "/usage"` (a local command; cached 60s), else the status line file, else unlimited. A reserve is kept for the manager.
- **Cutting:** at each `task start`, if what is left does not fit, `could` then `should` tasks are skipped into the backlog; a `must` only if it cannot fit on its own. The orchestrator's tasks are never cut.
- **Timebox:** `task start` records a due time; at `grace` times the timebox the `PreToolUse` hook denies that agent's edits and commands.
- **Estimates:** cost is `size_pct[size] × model_factor[model]`, replaced by the average of 3 or more measured runs.

Override with `budget` and `time` keys in `config.json` (each listed sub-key replaces the default):

```json
{"budget": {"size_pct": {"S": 3, "M": 8, "L": 18},
            "model_factor": {"haiku": 0.2, "sonnet": 1, "opus": 2.5, "fable": 4},
            "reserve_pct": 15, "stale_minutes": 30},
 "time": {"run_hours": 5, "size_minutes": {"S": 10, "M": 20, "L": 40},
          "grace": 1.5, "usage_cache_seconds": 60}}
```

These are estimates and guards, not enforced token limits.

## Run state on disk

```
.claude/orchestrator/
├── active                    # id of the active run
├── registry.json             # generated agents: scope, run, spec, status, history
├── config.json               # optional project overrides of config/defaults.json
├── roles.json                # optional project-specific seed roles
└── runs/<run-id>/
    ├── run.json              # team, tasks, statuses, attempts, reports (atomic writes)
    ├── events.jsonl          # SubagentStart/Stop (from hooks), task events, ownership denials
    ├── plan.md               # copy of the approved plan
    └── report.md             # written by status --full / run close
~/.claude/orchestrator/       # user-level: registry.json, config.json, roles.json, lessons.jsonl
```

## CLI reference

Commands that change state hold a per-project lock (`.claude/orchestrator/.lock`), so any agent may run them at the same time: they queue instead of overwriting each other. `env`, `plan`, `status`, `stats`, `lessons` and `hook` do not wait.

| Command | Purpose |
|---|---|
| `env [--json]` | environment and capability report with fallbacks |
| `doctor` | anything that would break a run or disable a protection |
| `dashboard [--open]` | write the live page `.claude/orchestrator/dashboard.html` (updated by commands and hooks; `"dashboard": false` turns it off) |
| `usage` | session limit and tokens used by this run, per agent |
| `init` | create `.claude/orchestrator/` and `.claude/agents/` |
| `plan --check FILE [--mermaid] [--json] [--left PCT]` | validate a plan; tree, waves, critical path, session split |
| `run init --from-plan FILE [--id ID]` | create agents and state; set active |
| `run list` / `run activate --run ID` / `run close [--status S] [--keep-agents]` | run lifecycle |
| `run extend [--hours H] [--left PCT]` | new deadline; restores cut tasks (asks the user) |
| `backlog add "text"` / `backlog list` | findings left for later |
| `team create --spec FILE [--run ID]` | add agents to a run mid-flight |
| `agent create --spec FILE [--scope run\|project\|user] [--force]` | single or batch agent creation |
| `agent validate [NAME\|PATH...] [--all]` | validate any agent file (generated or hand-written) |
| `agent list [--json]` / `agent remove NAME` / `agent prompt NAME` / `agent promote NAME --to user [--as N]` | registry ops |
| `task start\|done\|fail\|retry\|skip ID` / `task add ID --title T --agent A [--depends-on ..] [--model M] [--size S]` | task state; `start [--left PCT] [--force]` refuses a sized task that does not fit |
| `status [--full] [--json]` | execution report |
| `stats` | cross-run failures per role, agent lint |
| `lessons add --tag T "text"` / `lessons list [--tag T]` | reusable lessons |
| `hook prompt\|session\|pretool\|subagent\|statusline` | hook and status line entrypoints (stdin JSON from Claude Code) |
| `git detect [--run ID]` | Inspect repo, gh, protection and security; greenfield or brownfield (read-only, always available) |
| `git plan [--base B] [--var K=V..] [--write] [--apply --yes]` | Ruleset, repo files and settings commands; dry by default |
| `git health [--create-tasks]` | Main CI and alerts; exit 3 when unhealthy; creates main-guardian tasks |
| `git identity [AGENT] [--run ID]` | Per-agent commit identity (name, email, `commit_flags`, env, trailer); all team agents when AGENT is omitted |
| `pr open T [--type X] [--title T] [--summary S] [--draft] [--dry-run]` | Push the task branch and open or update its PR (author) |
| `pr review T --verdict approve\|changes [--body-file F\|-] [--dry-run]` | Post the review and set the `orch/review` status (reviewer) |
| `pr status T\|--all` | Checks, review, ownership and gate for a task's PR |
| `pr merge T [--yes] [--dry-run]` | Merge when the gate is met (orchestrator only); exit 3 when blocked |
| `deploy plan --answers F [--var K=V..] [--write] [--apply --yes]` | Deploy workflow, credential checklist and environment settings; never secrets, never deploys |

The v2 rows need `git.enabled` (except `git detect`), `gh` 2.40.0+ authenticated, and a GitHub remote. They print one JSON object on stdout. Exit codes: 0 success or gate met, 1 error, 2 usage (including `--apply` without `--yes`), 3 negative verdict (gate not met, escalated, unhealthy). Without `git.enabled`, v1 behaviour is unchanged.

## v2: repo flow (only when `git.enabled`)

Enable per run by adding `"git": {"enabled": true}` to the `orch-plan` block (optional other keys: `remote`, `default_branch`, `branch_prefix`, `max_review_rounds`, `merge_method`, `auto_merge`, `delete_branch`, `required_checks`, `required_approvals`, `codeql`, `dependabot`, `secret_scanning`, `sonar`, `health_fail_on`, `agent_identity`, `agent_name_format`, `agent_owner`, `agent_email_mode`, `agent_emails`, `agent_pokemon`). `deploy_requires_approval` is always true and cannot be disabled. Defaults and merge order are in `config/defaults.json`.

Extra task fields in `run.json` (a missing field reads as its default):

| Field | Meaning |
|---|---|
| `branch` | Task branch, `<prefix>/<run-id>/<task-id-lower>-<slug>`; set by `task start` |
| `pr` | Object with `number`, `url`, `state`, `escalated`, `head_sha`, `reviewed_sha`, `review`, `checks`, `gate`, `merged_sha`; null reads as state `none` |
| `review_rounds` | Reviews posted so far (any verdict) |
| `finding` | Dedupe key from `git health --create-tasks` (e.g. `cs-42`) |

`pr.state`: `none`, `open`, `changes_requested`, `approved`, `merged`, `closed`. `pr.review`: `none`, `approved`, `changes_requested`, `stale`. `pr.checks`: `pending`, `success`, `failure`, `none`. `gate` has `review`, `checks`, `ownership`, `mergeable`, `ready`.

Additional run keys: `git` (`config`, `repo`, `base_branch`, `mode`, `detect`) and `deploy` (`answers`, `plan`). `status --json` adds a `prs` map. `task done` warns when the PR is not merged.

Deploy answers file (`deploy plan --answers`):

```json
{"target": "vercel", "environments": ["staging", "production"], "approvers": ["alice"],
 "domain": null, "smoke_urls": {"staging": "https://x-staging.vercel.app", "production": "https://x.vercel.app"},
 "build_cmd": "npm run build", "output_dir": "dist", "app_name": null, "deploy_cmd": null,
 "variables": {"production": {"VERCEL_ORG_ID": "team_x", "VERCEL_PROJECT_ID": "prj_y"}},
 "self_service": false, "custom_credentials": []}
```

`target` is one of `pages`, `vercel`, `netlify`, `fly`, `render`, `railway`, `aws`, `gcp`, `azure`, `other`. Required: `smoke_urls` (all but `other`), `build_cmd` and `output_dir` (`pages`, `netlify`), `app_name` (`fly`, `railway`), `deploy_cmd` (`aws`, `gcp`, `azure`). See [deploy.md](deploy.md).

Roles added for v2: `reviewer` (read-only; verdict only through `pr review`), `security-gate`, `release-engineer`, `repo-architect`, `main-guardian`.

Bash guard (when `git.enabled`): denies force-push, pushes to base, raw `gh pr merge`, `--admin`, status or deployment-approval API calls, and (for subagents) `pr merge`, any `--apply`, self-review and opening another agent's PR. It asks before secret, variable, workflow-run, repo-edit and settings API changes. It is a seatbelt; the real enforcement is the GitHub ruleset and environment reviewers.
