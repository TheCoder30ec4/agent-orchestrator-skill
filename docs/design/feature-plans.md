# Feature plans and feature orchestrators: design contract (2.8.0)

The code, the skill text and the dashboard are built against this file. `ORCH` is `python3 "<skill>/scripts/orch.py"`.

## 1. Hierarchy

```
user
└── main orchestrator            the main session; the only one that talks to the user
    ├── login-lead               feature orchestrator: runs and checks one feature
    │   ├── login-api            agents: one task each, in the files they own
    │   └── login-ui
    └── reports-lead
        └── reports-api
```

Tested live on Claude Code 2.1.332: a run agent can start other run agents in parallel, wait for them and report. Hooks see the inner agents' own `agent_type` and `agent_id`, and all transcripts are in one flat `subagents/` folder.

## 2. Plan block

`features` is an optional list in the plan; `feature` is an optional key on a task.

| Feature key | Type | Needed |
|---|---|---|
| `slug` | `[a-z0-9][a-z0-9-]{0,29}`, not `index` | yes |
| `title`, `goal` | text | yes |
| `acceptance` | list of text | yes |
| `scope`, `non_goals`, `risks` | list of text | no (a missing one is a warning) |
| `depends_on` | list of slugs | no |
| `verify` | list of shell commands, same rules as a task's `verify` | no |

`plan --check` and `run init` report these **errors**: unknown key; missing or badly formed key; duplicate slug; unknown slug on a task or in `depends_on`; a dependency cycle between features; a feature without a task; a writing agent's task without a feature; a writing agent with tasks in two features; a task that depends on another feature's task when its feature does not declare that dependency, directly or through another feature; agents plus feature orchestrators above `max_agents`; a plan file that may not be replaced (section 4).

A writing agent is one with `owns`. Read-only agents and the `orchestrator` may have tasks in any feature or in none. A feature may have any number of agents.

**Plans without `features`** keep working exactly as before. When config `feature_plans` is true (dev plugin: true, everyday plugin: false), one feature is derived per writing agent that has a task: slug and title from the agent and its role, goal from its `objective`, acceptance from its tasks. A derived feature is marked `derived`, gets a plan file, gets **no** feature orchestrator, and causes one warning. If its slug is taken, `-2`, `-3` and so on is added.

## 3. Run state

`run.json` stays the only source of truth. Plan files are written from it and are never parsed.

- `run["features"]`: `{slug: {title, goal, scope, non_goals, depends_on, acceptance, verify, risks, derived, lead, status, started, finished, claim, now, now_ts, verification}}`, and `run["feature_order"]`. `status` is `pending`, `in_progress`, `done` or `partial` (closed with tasks in the backlog). `lead` is the agent's base name or null.
- `run["hierarchy"]`: `nested` or `flat`, and `run["hierarchy_note"]` with the reason when flat.
- Each task gains `feature` (or null), `steps` (`[{"text", "done"}]`, empty at first), `claim` (`in_progress`, `blocked`, `done` or null), `now` and `now_ts`. `task start` clears `claim` and `now`.
- A run made by an older version has none of these keys: every reader must cope.

**Shown status** (one function, used by the files, `status` and the dashboard):

| Shown | Feature | Agent or task |
|---|---|---|
| not started | nothing has started | pending |
| in progress | anything started, not closed | in progress |
| blocked | it, its orchestrator or any of its tasks is blocked, or a task failed | `claim` is `blocked`, or the task failed |
| in progress, awaiting check | all tasks done, `feature done` has not passed | `claim` is `done`, `task done` has not passed |
| done | `feature done` passed | `task done` passed |

Progress is tasks done out of all tasks in the feature. A claim never counts as done.

## 4. Files

Written by `run init`, and again after every command that changes the run (next to the existing dashboard write in `main`):

In the project root (not under `.claude/`), so people can find and commit them:

- `plans/<slug>.md`: title, status and progress, goal, scope, not included, tasks as a checklist (a box per task, ticked only when the task is done, with its steps below it), depends on, accepted when, risks, then `## Agents`: a table with one row per agent (the orchestrator first): name, role, started, status, working on, last update.
- `plans/INDEX.md`: a table of this run's features (link, status, progress, orchestrator), then links to generated plans of earlier runs.

Rules: the first line is a marker comment with the run id, like the one generated agent files have, and it says the file is generated and which command changes it. A file without our marker is never replaced. `run init` stops, before it creates anything, if `plans/<slug>.md` exists without the marker or belongs to another run; it names the file and asks for another slug. `INDEX.md` follows the marker rule only. Writes are atomic. After `run init`, a failed plan write never fails the command: it is recorded in `hook_errors.log` like a failed dashboard write. Text from plans and agents is put on one line and cannot break the table or the marker.

Changed plan files of this run never count as "outside ownership".

## 5. Commands

| Command | Who | Effect |
|---|---|---|
| `feature start SLUG` | main | Refuses until the features it depends on are closed. Marks it started and prints how to launch its orchestrator: `subagent_type`, `model`, agent label, plan file, and a ready delegation message listing its tasks in order with agent, model, dependencies and acceptance. When flat, it says that the main orchestrator runs the feature itself |
| `feature update SLUG [--status in_progress\|blocked] [--now TEXT]` | that feature's orchestrator, main | Its own status and current work |
| `feature update TASK [--check N ...] [--add TEXT ...] [--status in_progress\|blocked\|done] [--now TEXT]` | the task's agent, its orchestrator, main | Steps are numbered from 1. Refused unless the task is in progress |
| `feature done SLUG` | main | Refuses while a task can still be done. Runs the feature's `verify` before taking the lock, as `task done` does, and refuses if one fails. Status `done`, or `partial` if tasks were cut or failed for good |
| `feature list [--json]` | anyone | Slug, status, progress, orchestrator, agents |

`TEXT` is cut at 200 characters. A name that is both a slug and a task id is a task.

## 6. Feature orchestrators

- Seed role `feature-lead` in `roles.json`: Sonnet, tools `Agent`, `Read`, `Grep`, `Glob`, `Bash`, no `owns`, no `discipline`. `run init` creates one per declared feature, named `<slug>-lead`, and makes it the `parent` of the feature's agents (an agent used by several features stays without a parent). They use the existing team, registry, Pokemon and cleanup code.
- Its prompt tells it to: run the feature's tasks in dependency order; `task start`, launch all ready agents in one message with the model and label that were printed; **check each result against the acceptance criteria by running things**; `task done` or `task fail` and `task retry` with specific feedback; keep its status current; never write code; stop and report `blocked` when retries run out, a decision is needed or another feature must change; end with one ORCH_REPORT for the feature. If an agent type is not found, it uses `general-purpose` with the exact output of `ORCH agent prompt NAME` first.
- **Flat mode:** if `max_depth` is below 2 or `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` is below 2, no orchestrators are created. `run init`, `feature start`, `status` and `doctor` say so with the reason.
- With declared features, `task start` refuses when `max_parallel` tasks of agents are already in progress. It says to wait for one to finish.

## 7. Guards (PreToolUse hook)

For agents of the active run when it has declared features. The main session is not limited by this section.

| Caller | May run | Denied |
|---|---|---|
| feature orchestrator | `task start\|done\|fail\|retry\|skip` and `feature update` in its own feature; `backlog add`; read-only commands | the same on another feature's tasks; `task add`, `feature start\|done`, every `run` action except `list` |
| agent | `feature update` on its own tasks; read-only commands; its existing `pr` rights | every `task` action, `feature start\|done`, updates of other tasks or features, every `run` action except `list` |

- Any agent of the run: direct edits to a generated plan file are denied, with a message that names `feature update`.
- This must also work when the repo flow is off (`bash_guard` returns early today), through `bash -c`, and for `general-purpose` fallback agents.
- **Fallback identity:** an orchestrator's first message lists its agents' names, so "longest known name in the message" finds the wrong agent. Look for `<agent-definition name="...">` first and fall back to today's rule. The same goes for `named_in`.
- Guards fail open on internal errors, like the rest, and stop accidents, not intent.

## 8. Agent prompt

`agent.md.tmpl` gains a short section, only for agents of a run with features: the plan file to read first, and the exact command for adding steps, ticking them and saying what it is doing, "when you start, when you move to the next step, and when you are blocked".
