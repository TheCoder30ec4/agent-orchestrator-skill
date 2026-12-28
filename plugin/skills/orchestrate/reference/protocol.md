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
  "parent": "backend-lead",            // optional: REAL nested delegation (that agent spawns this one); run init sets it for feature agents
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
{"title": "Task manager", "team": {"agents": [ ...specs ]}, "features": [ ...features ], "tasks": [ ...tasks ]}
```
````

`ORCH plan --check FILE` rejects any of the following:
- unknown agents or dependencies
- every feature rule listed under "Features" below
- duplicate task ids or titles
- dependency cycles
- teams larger than `max_agents`
- invalid specs
- overlapping ownership inside one wave, or between two features that do not depend on each other
- ownership globs that can never match: absolute, or starting with `~` or `./`, or containing `..`
- anything else `run init` would refuse (unknown model, nesting too deep, an agent file that is not ours)

It also computes the waves (topological levels, split by `max_parallel`) and the critical path.

## Features

`features` is an optional list in the plan. A task may carry `"feature": "<slug>"`.

| Feature key | Type | Needed |
|---|---|---|
| `slug` | `[a-z0-9][a-z0-9-]{0,29}`, not `index` | yes |
| `title`, `goal` | text | yes |
| `acceptance` | non-empty list of text | yes |
| `scope`, `non_goals`, `risks` | list of text | no (a missing one is a warning) |
| `depends_on` | list of slugs | no |
| `verify` | list of shell commands, run by `feature done` | no |

```json
{"slug": "login", "title": "Login", "goal": "Users can sign in",
 "scope": ["email and password"], "non_goals": ["social login"], "depends_on": [],
 "acceptance": ["POST /login returns a token"], "verify": ["pytest -q tests/login"], "risks": ["session fixation"]}
```

`plan --check` and `run init` report these errors:
- unknown key; missing or badly formed key; duplicate slug
- unknown slug on a task or in `depends_on`; a dependency cycle between features
- a feature without a task
- a writing agent's task (an agent with `owns`) without a feature; a writing agent with tasks in two features
- a task that depends on another feature's task when its feature does not declare that dependency, directly or through another feature
- agents plus feature orchestrators above `max_agents` (not counted in flat mode)
- a file `plans/<slug>.md` that exists and was not generated by this tool, or belongs to another run: use another slug

Read-only agents and the `orchestrator` may have tasks in any feature or none. A feature may have any number of agents. A plan without `features` works as before. When config `feature_plans` is true (dev plugin: true, everyday plugin: false), one feature is derived per writing agent that has a task: it gets a plan file and one warning, and **no** feature orchestrator.

**Plan files.** `run init` and every later state change write `plans/<slug>.md` (goal, scope, not included, tasks with steps, depends on, accepted when, risks, an agents table) and `plans/INDEX.md` in the project root. They are generated from `run.json` and never edited by hand; a hook denies edits by agents. The first line is a marker with the run id; a file without it is never replaced. A failed write after `run init` is logged in `hook_errors.log` and never fails the command.

**Shown status.** One rule for the files, `status` and the dashboard: `not started`, `in progress`, `blocked` (it, its orchestrator or a task is blocked, or a task failed), `in progress, awaiting check` (all tasks claimed done, but `task done` or `feature done` has not passed) and `done`. A derived feature needs no `feature done`: it is done when its tasks are. Progress is tasks done out of all tasks; a claim never counts as done.

### Feature orchestrators and flat mode

Seed role `feature-lead` (Sonnet; tools `Agent`, `Read`, `Grep`, `Glob`, `Bash`; no `owns`, no discipline). `run init` creates one per declared feature, named `<slug>-lead`, and sets it as `parent` of the feature's agents (an agent used by several features gets no parent). It runs the feature's tasks in dependency order, launches ready agents in one message, checks each result against the acceptance criteria by running things, runs `task done`, `task fail` and `task retry`, keeps its status current, never writes code, and ends with one ORCH_REPORT for the feature.

**Flat mode:** if `max_depth` is below 2, or `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` is a number below 2, no feature orchestrators are created. `run init`, `feature start`, `status` and `doctor` say why, and `run.json` records `hierarchy: "flat"` with `hierarchy_note`. The main orchestrator then runs the features itself.

With declared features, `task start` refuses when `max_parallel` tasks of agents are already in progress (`--force` skips it).

### Delegation message for a feature orchestrator

`ORCH feature start SLUG` prints the `subagent_type`, `model`, agent label and this message. Pass them to the Agent call, and add the `due by` times and contract paths.

```
Run feature `<slug>`: <title>. Goal: <goal>. Read <project>/plans/<slug>.md first. Tasks, in order:
- <ID> <title>: agent <orch-run-agent>, model <model>, depends on <ids or ->; accepted when: <criteria>
...
```

It ends with one ORCH_REPORT for the feature.

### Guards

Enforced by the PreToolUse hook for agents of a run with declared features, also when the repo flow is off, through `bash -c`, and for `general-purpose` fallback agents. The main session is not limited.

| Caller | May run | Denied |
|---|---|---|
| feature orchestrator | `task start\|done\|fail\|retry\|skip` and `feature update` in its own feature; `backlog add`; read-only commands | the same on another feature's tasks; `task add`, `feature start\|done`, every `run` action except `list` |
| community-lead | `issues list\|take\|show`, `task` actions on `I*` tasks, starting its contributors and QA agents | `issues verdict`, `backlog publish`, `pr ...` |
| contributor | `issues show` of its own task, `feature update` of its own task | `issues list\|take\|verdict` |
| QA agent | `issues show`, `issues verdict` (not on a task it worked on) | editing files |
| agent | `feature update` on its own tasks; read-only commands; its `pr` rights | every `task` action, `feature start\|done`, updates of other tasks or features, every `run` action except `list` |

A feature orchestrator may start only its own feature's agents: by their generated type, or as `general-purpose` with a prompt that contains the full output of `agent prompt NAME`. A summary is refused, because the hook could not tell who that agent is.

Any agent of the run is denied direct edits to a generated plan file. Fallback agents are recognised by the `<agent-definition name="...">` header first. Guards fail open on internal errors: they stop accidents, not intent.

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
# git ignores this folder except config.json and roles.json (its own .gitignore)
.claude/orchestrator/
├── active                    # id of the active run
├── registry.json             # generated agents: scope, run, spec, status, history
├── config.json               # optional project overrides of config/defaults.json
├── dashboard.html            # live page
├── dashboard-data.js         # the page's latest HTML, read by the page every 3 s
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
| `run list` / `run activate --run ID` / `run close [--status S] [--keep-agents]` | run lifecycle; `close` refuses `completed` (the default) while a task can still be done or a declared feature is not closed with `feature done` |
| `run extend [--hours H] [--left PCT]` | new deadline; restores cut tasks (asks the user) |
| `backlog add "text" [--context T] [--acceptance A ...] [--start T] [--label L ...]` / `backlog list` | findings left for later; the details go into the issue when published |
| `backlog publish [--only ID ...] [--yes]` | without `--yes` prints each issue and changes nothing; with it creates them on GitHub (asks the user; denied to subagents) |
| `issues list [--json]` | open issues labelled `agent-ok`, each "ready" or the reason it is refused |
| `issues take NUMBER --agent A --owns GLOB ... [--left PCT]` | check again, check budget and limits, add task `I<NUMBER>` |
| `issues show I<n>` | the saved issue text, marked as untrusted |
| `issues verdict I<n> --verdict pass\|fail --as NAME --body-file F` | QA only: record the check, evidence required |
| `team create --spec FILE [--run ID]` | add agents to a run mid-flight |
| `agent create --spec FILE [--scope run\|project\|user] [--force]` | single or batch agent creation |
| `agent validate [NAME\|PATH...] [--all]` | validate any agent file (generated or hand-written) |
| `agent list [--json]` / `agent remove NAME` / `agent prompt NAME` / `agent promote NAME --to user [--as N]` | registry ops |
| `task show ID [--json]` | read-only: the task's fields and last history entry; allowed for every caller |
| `task start\|done\|fail\|retry\|skip ID` / `task add ID --title T --agent A [--depends-on ..] [--blocker WHY] [--feature SLUG] [--model M] [--size S]` | task state; `add` needs `--blocker`; `start [--left PCT] [--force]` refuses a sized task that does not fit |
| `feature start SLUG` | main only: refuses until its dependencies are closed; prints how to launch its orchestrator and the delegation message |
| `feature update SLUG [--status in_progress\|blocked] [--now TEXT]` | the feature orchestrator or main: status and current work |
| `feature update TASK [--check N ...] [--add TEXT ...] [--status in_progress\|blocked\|done] [--now TEXT]` | the task's agent, its orchestrator or main: steps are numbered from 1; only for a task in progress; `--status done` is a claim, not completion |
| `feature done SLUG` | main only: refuses while a task can still be done; runs the feature's `verify` and refuses if one fails; closes as `done`, or `partial` if tasks were cut or failed for good |
| `feature list [--json]` | slug, status, progress, orchestrator, agents |
| `status [--full] [--json]` | execution report |
| `stats` | cross-run failures per role, agent lint |
| `lessons add --tag T "text"` / `lessons list [--tag T]` | reusable lessons |
| `hook prompt\|session\|pretool\|subagent\|statusline` | hook and status line entrypoints (stdin JSON from Claude Code) |
| `git detect [--run ID]` | Inspect repo, gh, protection and security; greenfield or brownfield (read-only, always available) |
| `git plan [--base B] [--var K=V..] [--write] [--apply --yes]` | Ruleset, repo files and settings commands; dry by default |
| `git health [--create-tasks]` | Main CI and alerts; exit 3 when unhealthy; `pending` lists workflows with a newer run that has not finished; creates main-guardian tasks |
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

## Issues block and the contributor team (2.9.0)

Optional plan block, off by default: `"issues": {"enabled": true, "max_per_run": 3, "verify": ["make check"]}`. `verify` is required when enabled and approving the plan approves running it. `run init` then adds the feature `community` and the agents `community-lead`, `contributor-1..n` and `qa-1..n` (n = min(2, max_per_run)); they count towards `max_agents`. A plan may not declare these names. In flat mode there is no `community-lead`. The everyday plugin refuses an `issues` block.

Flow: `issues take` adds task `I<n>`; the contributor fixes it in its own worktree; QA records a verdict; `task done` needs a `pass` newer than the last `task start`; after a second `fail` the task is skipped and goes back to the backlog. `pr open I<n>` needs a QA pass and asks the user; `pr merge` always refuses for issue tasks. `--owns` may not cover `.github/**`, `.claude/**` or the whole repo. Details: [contributor-team design](https://github.com/TheCoder30ec4/agent-orchestrator-skill/blob/main/docs/design/contributor-team.md).
