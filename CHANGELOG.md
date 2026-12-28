# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [2.11.0] - 2026-12-28

### Added
- `task show ID [--json]` prints one task. It changes nothing, so feature orchestrators and agents may run it too.
- A README in the dev and everyday plugin folders. It lists the hooks, the files written inside and outside the project, the commands run and when the network is used.

### Changed
- `task start` tells you to launch the planned judge before `task done`, `task done` warns when it did not run, and `status` and the report list the tasks that were not judged.
- `plan --check` warns when a team writes code in medium or large tasks and nobody read-only checks it.
- `task done` with a report that is not valid JSON now shows an example `ORCH_REPORT` for that task.

## [2.10.1] - 2026-12-28

### Fixed
- Claude could launch a small team without creating a run, so there were no file limits, no checked results and nothing to resume. The skill now requires `run init` before the first agent of a team.
- `run close` recorded a run as completed when a declared feature had not passed `feature done`, so the feature's own checks could be missed.
- Features derived from a plan without `features` stayed "in progress, awaiting check" after all their tasks were done.

## [2.10.0] - 2026-12-28

### Security
- Approval prompts could be bypassed. Abbreviated options (`--forc`), line continuations, quoted flags and a `;` inside a title hid `--force`, `--accept-unverified` and `--verify` from the hook. Commands are now parsed, and orch.py no longer accepts abbreviated options.
- The Bash guard missed `gh pr -R o/r merge`, merges through `gh api`, and commands behind `timeout`, `if` or `do`.
- A damaged bookkeeping file (`transcripts.json`, `fallback_agents.json`) switched off every ownership and command check.
- File ownership was not enforced when Claude Code was started in a subfolder of the repo, nor for a fallback agent whose transcript was still empty at its first command.
- Generated workflows used old actions, among them `sonarqube-scan-action` 4.2.1, which has two published high-severity advisories (GHSA-f79p-9c5r-xg88, GHSA-5xq9-5g24-4g6f). All are updated to current releases that run on Node 24.

### Added
- `task add --feature SLUG` adds a task to an open feature.
- `git health` lists workflows that have not finished on base in `pending`.
- `.claude/orchestrator/.gitignore`: run state stays out of commits; `config.json` and `roles.json` stay visible. `.claude/agents/.gitignore` does the same for a run's temporary `orch-*.md` agents; your own agents stay visible.

### Changed
- **Stricter:** `run close` refuses to record a run as completed while a task can still be done. Finish or skip it, or pass `--status aborted|failed`.
- **Stricter:** `plan --check` reports everything `run init` would refuse, so an approved plan no longer fails at the start. It also rejects ownership globs that can never match, and shared files between features that run in parallel.
- `team create` respects `max_agents` for the whole run, sets a default turn limit, and with `--force` updates the ownership the hooks check.
- `status` counts only done tasks as progress; skipped ones are shown separately.

### Fixed
- `run activate` without `--run` made the project forget its active run.
- Repeating `--depends-on`, `--owns` or `--acceptance` in `task add` kept only the last one.
- `task skip` could turn a done task into a skipped one and drop its dependents.
- `run extend` restored tasks of a feature that stayed closed.
- `git health` ignored the last finished result while a newer run was in progress, and `--create-tasks` skipped a CI failure when an earlier one had been fixed.
- File names with non-ASCII characters, and absolute paths in a worktree, were reported as outside ownership; for non-ASCII names `pr open` refused the pull request.
- Generated workflows were invalid YAML when a build, test or deploy command contained `: ` or ` #`.
- Malformed plans and JSON, a damaged lesson line, and an empty `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` ended in a traceback. One damaged run stopped `run list` and `stats`.
- A hook error was reported in every later run; only errors of the last day are shown now.
- The skill told Claude to run `task add` without the required `--blocker`.

## [2.9.0] - 2026-12-19

### Added
- `backlog publish`: turns backlog items into GitHub issues. Without `--yes` it only prints them; `--yes` asks you, and agents are refused. Publishing twice creates no duplicates, and items that hold an email address, a home folder path or something that looks like a token are refused. `backlog add` takes context, acceptance criteria, a starting point and labels.
- `issues list`: open issues with the `agent-ok` label. An issue whose title or body was edited after it was labelled is refused until you label it again.
- A contributor team, off unless the plan has an `issues` block: a `community-lead` with up to two contributors and two QA agents fixes approved issues after the planned work, only while a fix and its check fit the budget and the deadline, at most 3 per run by default.
- `issues take|show|verdict`. `task done` and `pr open` need a QA pass for an issue task, and a contributor cannot check its own fix. After two failed checks the issue goes to the backlog.
- Guards for the team: issue text is shown as untrusted text; contributors edit only the files their task owns, never `.github`, `.claude` or `.git`; common network and remote git commands are denied; `pr open` for an issue asks you, and `pr merge` refuses issue tasks.

### Changed
- The dashboard updates every 3 seconds without reloading the page, so scroll position, open agents, focus and text selection are kept. It reads `dashboard-data.js` next to the page, which works from `file://` with no network request. If the update fails, the page reloads as before.

### Fixed
- Token counts per task: a retried task now counts the tokens of all its attempts, and an agent that works on two tasks has its tokens split between them by time. The run total is unchanged.
- Token counts skip a transcript message that lacks one of the four usage fields, so a changed transcript format shows "unavailable" instead of a wrong total. Sample transcripts in `tests/fixtures/transcripts/` are checked by the tests.

## [2.8.0] - 2026-12-19

### Added
- Features: a plan may declare `features` (goal, scope, non_goals, depends_on, acceptance, verify, risks), and tasks name their `feature`. A feature can have many agents.
- Feature orchestrators: `run init` creates one `<slug>-lead` agent per feature (new `feature-lead` role). It runs and checks its feature. The main orchestrator starts every ready feature with `feature start`, launches all their orchestrators in one message, and closes each with `feature done`.
- `feature start|update|done|list` commands. Agents record steps and what they are doing with `feature update`. `feature done` runs the feature's `verify` commands.
- Generated plan files `plans/<slug>.md` and `plans/INDEX.md` in the project root, rewritten after every change. Agents may not edit them, and a file this tool did not generate is never replaced.
- Config `feature_plans` (dev plugin true, everyday plugin false): a plan without `features` gets one derived feature and plan file per writing agent, with no orchestrator.
- Flat mode: when `max_depth` or `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` is below 2, no feature orchestrators are created and the main orchestrator runs the features itself.
- Guards: feature orchestrators may run only their own feature's tasks and start only its agents; agents only `feature update` on their own tasks.
- The dashboard has a section per feature: the feature, its agents (click one to see what it is working on) and its plan.
- For contributors: a Makefile (`make check` runs everything CI runs), lint and format settings, CI on Python 3.8 and 3.14, a code of conduct, a pull request template and `scripts/demo_dashboard.py`.

### Changed
- With declared features, `task start` refuses while `max_parallel` agents are already working.
- The README is shorter; the details moved to `docs/`. The repo flow design document is no longer shipped in the dev plugin.

### Fixed
- Free text after an option (`lessons add --tag web "text"`) was rejected on older Python versions such as 3.8.
- The CLI examples in the docs failed in zsh, the default shell on macOS.

## [2.7.0] - 2026-11-29

### Added
- Live HTML dashboard per run (`dashboard [--open]`): session limit, deadline, progress, tokens, running tasks, plan, tokens by agent, backlog, activity and problems.
- `usage`: session limit and tokens used by the run, per agent.
- The dashboard has a terminal look: monospace, boxed panels and text progress bars.

### Changed
- The skill reports one line per wave in chat instead of status tables.

## [2.6.0] - 2026-11-29

### Added
- Run deadlines and budgets, read from `/usage`. `plan --check` prints a schedule with due times and what will not fit.
- Task `priority` and `minutes`. When work no longer fits, lower-priority tasks are cut to a backlog; `run extend` restores them.
- A hard stop: past 1.5 times its timebox an agent's edits and commands are denied.
- `backlog add|list`.

### Changed
- Tasks added mid-run need `--blocker "why"` and are capped (the larger of 3 or 20% of the plan).
- `changes` reviews past the round limit are refused; the limit is now 2.
- Raising a limit (`run extend`, `--force`, `--hours 0`) asks you; subagents are refused.
- `plan --check` shows a schedule instead of 2.4.0's session split. Small one-file requests are no longer nudged towards a team.

## [2.5.0] - 2026-11-29

### Added
- `verify` commands on tasks. `task done` runs them and refuses unless all pass. Required for code tasks.
- `doctor` command, also run at `run init`: reports anything that would break a run or turn a protection off.
- `task done --accept-unverified "reason"` (asks you), `task done --cwd <worktree>`, `task add --verify`.
- A backlog: tasks that can no longer be done, with their dependents, are listed in `status` and the report.
- `StopFailure` hook records what was running when a usage limit stopped a turn.

### Changed
- **Stricter:** plans with unknown keys are rejected; `task done` needs a started task, finished dependencies and a report that says done; `*` in `owns` no longer crosses folders (use `**`).
- Run agents get a turn limit from their largest task size (S 30, M 60, L 100) unless the spec sets `maxTurns`.

### Fixed
- Parallel tasks could both own a directory (`backend` and `backend/**`); `..` paths could pass the ownership audit.
- Ownership denied every edit made inside a git worktree; a run started from a subfolder kept state where hooks did not look.
- A PR created but not recorded left `pr open` stuck; one damaged `run.json` stopped every command; hook errors were invisible; the state lock could be waited on forever; a failed task left later tasks blocked forever.
- Read-only GitHub calls are retried on transient errors.

## [2.4.1] - 2026-11-28

### Fixed
- Concurrent commands no longer lose run state. Two processes (for example two reviewers running `pr review`) could each load `run.json`, change it and save, dropping PR records, verdicts and tasks. State-changing commands now take a per-project file lock, so they run one after another.

## [2.4.0] - 2026-11-28

### Added
- Task `model` and `size` fields. `task start` prints the model for the Agent call and goes one tier up from the third attempt.
- Budget planning: `plan --check` splits sized tasks into usage sessions, and `task start` refuses a task that does not fit (`--left`, `--force`). `python3 install.py statusline` records the usage limit for it; measured task costs replace the initial guesses.
- `judge` role (read-only, Sonnet) that verifies each task.
- Agent Pokemon names show in the team tree, the status table and `task start`, not only in commits.
- [ponycave](https://github.com/TheCoder30ec4/ponycave-skill) (MIT) built into the prompt of code-writing seed roles; `"discipline": null` turns it off.

### Changed
- Cheaper dev defaults: implementer roles run on Haiku, the reviewer on Sonnet; the manager is asked to run on Opus (`model: opus` in the skill).
- The skill picks up to 3 skills per agent and asks before installing any.

### Fixed
- Docs no longer claim that registering plus addresses at Gravatar gives GitHub commit avatars.
- An agent spec's `skills` list was written as one comma-joined string; it is now a YAML list.

## [2.3.1] - 2026-11-14

### Fixed
- gh invocations verified against the real CLI. `git detect` called `gh repo view -R OWNER/REPO`, which does not exist (the repo is positional), so every detect field came back null. Empty repos (`defaultBranchRef.name == ""`) now report `default_branch: null`, `empty: true`.
- `git plan` on an empty remote with no local commit now plans with a clear BLOCKED bootstrap warning in dry-run instead of failing; `--apply` still stops with `make an initial commit first`.

### Added
- argv-shape tests for every gh call site.

## [2.3.0] - 2026-11-14

### Changed
- Agent commit names now read `<Pokemon> <agent> agent` (for example `Pikachu reviewer agent`). Default `git.agent_name_format` is `{pokemon} {agent} agent`; `{owner}` still works. Emails are unchanged.

### Added
- Built-in role-to-Pokemon table with a deterministic, collision-free fallback pool; `git.agent_pokemon` overrides per agent. `git identity` prints `pokemon` and `dex`.
- `scripts/fetch_pokemon_sprites.py` downloads official artwork outside the repo for Gravatar avatars (personal use; artwork is Nintendo / Game Freak property and is never committed).

## [2.2.0] - 2026-11-14

### Added
- **Per-agent commit identity:** `git identity [AGENT]` prints each agent's author name (`<owner> <agent> agent`), plus-addressed email, `commit_flags` and `Co-authored-by` trailer. Config: `git.agent_identity`, `agent_name_format`, `agent_owner`, `agent_email_mode` (`plus`|`same`), `agent_emails`.
- `task start` prints the commit flags; `pr open` returns `identity_warnings`; squash `pr merge` adds `Co-authored-by` trailers for the other agents on the branch.

## [2.1.0] - 2026-11-14

Splits the project into two releases that share one engine.

### Added
- **Two plugins in one marketplace:** `agent-orchestrator-dev` (end-to-end projects: git repo, PRs, review, security, gated deploy) and `agent-orchestrator-everyday` (decks, HTML pages, documents, research, daily tasks; no git). Install one, not both.
- **`install.py plugin --variant dev|everyday`** (default `dev`), with `--local` (use the checkout, no auto-update) and `--no-auto-update`.
- **Auto-update support:** `install.py` enables `extraKnownMarketplaces.agent-orchestrator.autoUpdate` (with a `.bak` and a printed change) so new versions arrive on their own. Releases bump `version` in `plugin.json`.
- `scripts/build_variants.py` generates `plugin-everyday/` from `plugin/` plus `variants/everyday/`; `--check` fails if it is out of sync.

### Changed
- `orch.py` is name-agnostic: the plugin name is read from `.claude-plugin/plugin.json` at runtime (skill reference, plugin detection, hook messages).
- The plugin formerly named `agent-orchestrator` is now `agent-orchestrator-dev`; its skill is `/agent-orchestrator-dev:orchestrate`. Workflow unchanged.

## [2.0.0] - 2026-11-14

Adds an opt-in GitHub repo flow. With no repo given, or `git.enabled` false (the default), v1 behaves exactly as before.

### Added
- **Phase R (repo intake).** `git detect` classifies greenfield or brownfield; a deploy interview (AskUserQuestion); a repo plan and deploy plan approved together with the team plan.
- **`git` commands:** `git detect`, `git plan` (dry by default; `--write`, `--apply --yes`), `git health` (`--create-tasks`).
- **`pr` commands:** `pr open`, `pr review`, `pr status`, `pr merge`: author, reviewer, fix rounds (escalate to the user after `max_review_rounds`), a security gate, and a merge gated on the `orch/review` status plus required checks.
- **`deploy plan`:** renders deploy workflows, a credential checklist and environment settings. It never sets secrets, never triggers or approves a deploy; environments always require reviewers.
- **Bash guard** (PreToolUse): denies force-push, pushes to base, raw `gh pr merge`, `--admin` and self-review; asks before secret, variable, workflow and settings changes.
- **Roles:** `reviewer`, `security-gate`, `release-engineer`, `repo-architect`, `main-guardian`.
- **`git` config block**, task fields (`branch`, `pr`, `review_rounds`, `finding`), and GitHub templates (ruleset, CI, CodeQL, Dependabot, optional Sonar, deploy workflows for Pages, Vercel, Netlify, Fly, Render, Railway, AWS, GCP and Azure).
- **Docs:** `reference/deploy.md` (credentials by target), gh requirements in `reference/environments.md`.

### Changed
- `status` shows PR state and `status --json` gains a `prs` key, only when git is enabled.

## [1.0.0] - 2026-11-11

First public release.

### Added
- **`orchestrate` skill.** A Master Orchestrator workflow:
  - orient, size the work (direct, one specialist, or team), understand, architect;
  - design a dynamic team, plan, then execute in waves;
  - integrate, validate and resume.
- **Agent Factory (`orch.py agent` / `team` / `run init`).**
  - Turns JSON specs into native Claude Code subagent files in `.claude/agents/`.
  - Validates each spec: required fields, tools, model, permission mode, ownership conflicts, vague wording, team size and nesting depth.
  - Never overwrites hand-written agents.
  - Agents can be run-scoped (temporary), project-scoped or user-scoped, and promoted to reusable ones.
- **Seed role library** (`templates/roles.json`) of 18 starting points. Roles can be extended or overridden per user or project, and new specializations can be invented per task.
- **Planner (`orch.py plan`).**
  - Validates `orch-plan` blocks: cycles, unknown dependencies or agents, duplicate tasks, ownership clashes within a wave, and limits.
  - Computes parallel waves and the critical path.
  - Renders the team tree, plus a Mermaid diagram on request.
- **Persistent run state and task manager (`orch.py task` / `status`).**
  - Covers dependencies, retry limits and resume protection: completed tasks are never re-run.
  - Audits each `ORCH_REPORT` and the files it lists against the agent's ownership.
  - Execution reports are written to `report.md`.
- **Hooks.**
  - Plan Mode trigger (`UserPromptSubmit` with `permission_mode == "plan"`), and a hint outside Plan Mode for multi-part work.
  - Notice of an unfinished run at session start.
  - File-ownership enforcement for generated agents, including the general-purpose fallback.
  - Core-file protection.
  - Logging of every subagent start and stop.
- **Self-improvement.** `orch.py stats` (failing roles, definition lint) and `orch.py lessons`.
- **Environment detection.** `orch.py env` produces a capability table with fallbacks for CLI, VS Code, Desktop and claude.ai.
- **Installer (`install.py`).**
  - Plugin install via a local marketplace.
  - Skill plus hooks merged into `settings.json`, with a backup.
  - claude.ai ZIP.
  - Uninstall.
  - `authorize` / `unauthorize`, which manage your own CLAUDE.md opt-in for spawning agents.
- **Tests.**
  - 37 stdlib unit tests.
  - A live E2E runner (`tests/e2e/run_e2e.py`) with six acceptance scenarios. It counts only evidence from the transcript and the files on disk.

### Known limitations
- **Agent hot-reload is slow.** Claude Code loads newly written agent files asynchronously; in testing they weren't available 35 s after creation. The skill falls back to `general-purpose` with the generated definition inlined.
- **Fallback-agent ownership relies on an undocumented path.** The hook reads Claude Code's subagent transcript layout, which isn't documented.
- **Bash writes bypass the ownership hook.** Only Write/Edit tools are covered; shell writes are caught afterwards by the report audit.
- **Agent teams are interactive-only and experimental.** Only their detection is tested automatically.
- **The Plan Mode trigger fires on prompt submit**, not when you toggle the mode.

[Unreleased]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.11.0...HEAD
[2.11.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.10.1...v2.11.0
[2.10.1]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.10.0...v2.10.1
[2.10.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.9.0...v2.10.0
[2.9.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.7.0...v2.9.0
[2.7.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.6.0...v2.7.0
[2.6.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.5.0...v2.6.0
[2.5.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.4.1...v2.5.0
[2.4.1]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v2.4.0...v2.4.1
[2.4.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/compare/v1.0.0...v2.4.0
[1.0.0]: https://github.com/TheCoder30ec4/agent-orchestrator-skill/releases/tag/v1.0.0
