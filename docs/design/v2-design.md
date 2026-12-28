# agent-orchestrator v2 design contract

The cli, templates and docs agents all build against this file. Where it disagrees with `.claude/orchestrator/plans/v2.md`, this file wins. Deliberate deviations from that plan are listed in section 12. If you find a gap, report it under `issues`. Do not improvise.

Words used here:
- **base**: the protected branch, `main` unless detected or configured otherwise.
- **author**: the team agent that owns a task.
- **gate**: the merge conditions in section 3.8.
- **ORCH**: `python3 "<skill>/scripts/orch.py"`.

---

## 1. Configuration (`config/defaults.json`)

Add exactly one new top-level key, `git`. No other top-level keys change. Deploy inputs come from the interview answers (section 7). The only deploy key is `deploy_requires_approval`, which cannot be turned off.

```json
"git": {
  "enabled": false,
  "remote": "origin",
  "default_branch": "main",
  "branch_prefix": "orch",
  "max_review_rounds": 3,
  "merge_method": "squash",
  "auto_merge": true,
  "delete_branch": true,
  "required_checks": ["ci", "codeql", "orch/review"],
  "required_approvals": 0,
  "codeql": true,
  "dependabot": true,
  "secret_scanning": true,
  "sonar": false,
  "health_fail_on": ["critical", "high"],
  "deploy_requires_approval": true,
  "agent_identity": true,
  "agent_owner": "",
  "agent_name_format": "{pokemon} {agent} agent",
  "agent_email_mode": "plus",
  "agent_emails": {},
  "agent_pokemon": {}
}
```

| Key | Type | Default | Meaning |
|---|---|---|---|
| `git.enabled` | bool | `false` | Master switch. When false, every v2 behaviour is off (section 9). |
| `git.remote` | str | `"origin"` | The remote used for push, fetch and repo identity. |
| `git.default_branch` | str | `"main"` | The fallback base branch. `git detect` records the repo's real default branch (`defaultBranchRef`) in `run.json.git.base_branch`, and that recorded value wins. Effective base: `--base`, then `run.json.git.base_branch`, then `git.default_branch`. |
| `git.branch_prefix` | str | `"orch"` | Task branches are named `<prefix>/<run-id>/<task-id-lower>-<slug>` (section 2). |
| `git.max_review_rounds` | int ≥ 1 | `3` | The number of reviews posted before a `changes` verdict escalates to the user. |
| `git.merge_method` | `squash`, `merge` or `rebase` | `"squash"` | Used by `pr merge` and the ruleset's `allowed_merge_methods`. |
| `git.auto_merge` | bool | `true` | If true, the orchestrator may run `pr merge` as soon as the gate is met. If false, `pr merge` also needs `--yes`, which means the user approved this merge. This is not GitHub's `--auto`. |
| `git.delete_branch` | bool | `true` | Passes `--delete-branch` on merge and enables `--delete-branch-on-merge` in the repo settings. |
| `git.required_checks` | list[str] | `["ci", "codeql", "orch/review"]` | Check and status context names that must be green. `codeql` is dropped automatically when `git.codeql` is false. |
| `git.required_approvals` | int ≥ 0 | `0` | `required_approving_review_count` in the ruleset. It defaults to 0 because one gh account cannot approve its own PRs. The review gate is the `orch/review` status (section 3.6). |
| `git.codeql` | bool | `true` | Write `codeql.yml` and require `codeql`. |
| `git.dependabot` | bool | `true` | Write `dependabot.yml` and enable Dependabot alerts. |
| `git.secret_scanning` | bool | `true` | Enable secret scanning and push protection where the plan allows it. |
| `git.sonar` | bool | `false` | Write the optional `sonar.yml`. Sonar is never a required check. |
| `git.health_fail_on` | list of `critical`, `high`, `medium`, `low` | `["critical", "high"]` | Code-scanning and Dependabot severities that make `git health` unhealthy. Every open secret-scanning alert is unhealthy, whatever this list says. |
| `git.agent_identity` | bool | `true` | Agent commits are authored under the agent's own name and email (section 3.10). False turns identity off everywhere. |
| `git.agent_name_format` | str | `"{pokemon} {agent} agent"` | Display name template. `{agent}` is the team agent's base name; `{pokemon}` and `{owner}` also available. |
| `git.agent_pokemon` | object | `{}` | agent name to Pokemon name; overrides the built-in choice. Plain text, no newlines or `${{`. |
| `git.agent_owner` | str | `""` | `{owner}`. Empty means `git config user.name`, then `"orch"`. |
| `git.agent_email_mode` | `plus` or `same` | `"plus"` | `plus`: `<local>+<agent>@<domain>` from `git config user.email`. `same`: every agent uses that exact email. Empty user email falls back to `<agent>@agents.invalid` with a warning. |
| `git.agent_emails` | object | `{}` | agent name to email; highest priority. Use it for addresses of separate accounts. |
| `git.deploy_requires_approval` | bool, only `true` allowed | `true` | Deploy is always gated by the user. Generated environments always get required reviewers, and `deploy plan --apply` always needs `--yes`. Setting it to `false` is a config error: `plan --check` rejects it, and any v2 command exits 1 with `git.deploy_requires_approval cannot be disabled`. |

**Merge rule (a cli change in `Ctx._config`).** Today a top-level key is replaced as a whole. For dict-valued keys (only `git` for now), merge one level deep instead:

```
defaults.git ⊕ user config.git ⊕ project config.git ⊕ active run's run.json["git"]["config"]
```

**Per-run enablement.** An `orch-plan` block may carry an optional `"git": {...}` object that uses the same keys. `run init` copies it into `run.json["git"]["config"]`. The normal way to turn v2 on is `"git": {"enabled": true}` in the approved plan, so the user's plan approval also approves the switch. `plan --check` rejects unknown `git` keys and wrong types or enums. When git is enabled and no team agent has `"extends": "reviewer"`, it adds this warning: `git.enabled but no reviewer in team`.

**Effective-config helper.** `git_cfg(ctx, run=None) -> dict` is the single function that every v2 command and the hook use.

---

## 2. Run and task state (`run.json`)

### 2.1 Run-level additions (present only when git is enabled)

```json
"git": {
  "config": {},
  "repo": "owner/name",
  "base_branch": "main",
  "mode": "greenfield",
  "detect": {}
},
"deploy": {"answers": {}, "plan": {}}
```

- `config` holds the `git` overrides from the plan.
- `repo`, `base_branch` and `mode` are set by `git detect`. `mode` is `greenfield`, `brownfield` or `none`.
- `detect` holds the last `git detect` JSON.
- The `deploy` object is written by `deploy plan` when a run is active.

### 2.2 Task fields

New fields go on `run.json["tasks"][id]`. Old runs load fine: a missing field reads as its default.

| Field | Type | Default | Set by |
|---|---|---|---|
| `branch` | str or null | `null` | `task start`, when git is enabled and the agent is not `orchestrator` |
| `pr` | object or null | `null`, read as state `none` | `pr open`, then updated by `pr review`, `pr status` and `pr merge` |
| `review_rounds` | int | `0` | `pr review`: plus 1 per review posted, whatever the verdict |
| `finding` | str or null | `null` | `git health --create-tasks` (the dedupe key, e.g. `cs-42`) |

**Branch name.** `<branch_prefix>/<run-id>/<task-id-lower>-<slug>`. `slug` is the task title lowercased, with every run of `[^a-z0-9]` turned into `-`, outer `-` trimmed, and the result cut to 40 characters. Example: `orch/agentorche-d0d4/t3-implement-task-crud-api`.

**`pr` object:**

```json
{"number": 12, "url": "https://github.com/o/r/pull/12",
 "state": "open", "escalated": false,
 "head_sha": "abc123...", "reviewed_sha": null,
 "review": "none",
 "checks": "pending",
 "gate": {"review": false, "checks": false, "ownership": true, "mergeable": true, "ready": false},
 "merged_sha": null, "updated": "2026-11-14T10:00:00+0000"}
```

**`pr.state` values.** This is the orchestrator's lifecycle. It is not GitHub's raw state.

| State | Meaning | Entered by |
|---|---|---|
| `none` | No PR yet. `task.pr` is null, and outputs report the state as `"none"`. | Default |
| `open` | Opened, or pushed again with no current verdict | `pr open`, or `pr status` when a new head sha voids the old verdict |
| `changes_requested` | The latest review is `changes` | `pr review --verdict changes` |
| `approved` | The latest review is `approve` and `reviewed_sha == head_sha` | `pr review --verdict approve` |
| `merged` | Merged on GitHub | `pr merge`, or `pr status` when it sees `mergedAt` |
| `closed` | Closed without merging | `pr status` |

Other enums:
- `pr.review`: `none`, `approved`, `changes_requested` or `stale`. `stale` means the review was for an older head sha.
- `pr.checks`: `pending`, `success`, `failure` or `none`. `none` means no required checks are configured.

`pr.escalated` (bool, default `false`) is a flag, not a state. `pr review` sets it to true when a `changes` verdict arrives with `review_rounds >= max_review_rounds`, and the state stays `changes_requested`. Escalation is informational: the orchestrator must ask the user before running another round. Later `pr review` calls still work, and an `approve` clears the flag.

### 2.3 Changes to v1 commands (only when git is enabled)

- `task start ID` sets `branch` if it is null. It appends `\nbranch: <branch> (base <base>)` to its stdout message.
- `task done ID` adds a warning (it does not block) when `pr` is set and `pr.state != "merged"`: `warning: PR #<n> is <state>, not merged`.
- `status` text adds ` PR #<n> <state>` after tasks that have a PR. `status --json` adds a top-level `"prs": {"<task-id>": <pr object>}`. The existing keys do not change.

---

## 3. CLI specification

### 3.1 Conventions for every v2 command

- **Parsers.** Add three new parsers: `git` (with action `detect`, `plan` or `health`), `pr` (with action `open`, `review`, `status` or `merge`) and `deploy` (with action `plan`). Each takes `--run ID`. The default is the active run, and commands marked "run optional" work without one.
- **stdout.** On exit 0 or 3, stdout is exactly one JSON object, `json.dumps(indent=2)`. v2 commands have no `--json` flag. On exit 1 or 2, stdout is empty and stderr is `error: <message>` (the v1 style).
- **Exit codes:**

  | Code | Meaning |
  |---|---|
  | 0 | Success, healthy, or gate met |
  | 1 | Error: precondition failed, git disabled, not a repo, gh or git failed, invalid input |
  | 2 | Usage: an argparse error, or `--apply` without `--yes` (or `--yes` without `--apply`) |
  | 3 | Negative verdict, with details in the JSON: gate not met (`pr merge`), `escalated: true` (`pr review`), unhealthy (`git health`) |

- **Git switch.** Every command except `git detect` first checks the effective `git.enabled`. When it is false, it exits 1 with `git integration is off: add "git": {"enabled": true} to the plan or .claude/orchestrator/config.json`.
- **gh preconditions.** gh is installed (`gh --version`, version 2.40.0 or later) and authenticated (`gh auth status`). The repo is a GitHub remote. Otherwise exit 1 with a specific message: `gh not installed`, `gh not authenticated: run gh auth login`, or `remote origin is not a GitHub repo`.
- **gh invocation.** Use a single seam, `run_gh(args, input=None) -> subprocess.CompletedProcess`, and a matching `run_git(args)`. Tests patch these, and nothing calls the network in tests. Rules:
  - Always pass `-R owner/name` (or use an explicit `repos/{owner}/{repo}` path for `gh api`).
  - Set the environment `GH_PROMPT_DISABLED=1` and `GH_NO_UPDATE_NOTIFIER=1`.
  - Use a 60s timeout.
  - A non-zero exit raises `OrchError("gh <subcommand>: <first stderr line>")`.
  - Never pass `--admin`, `--force` or a secret value.
- **`--dry-run`.** Accepted by `pr open`, `pr review` and `pr merge`. With it, the command makes read-only calls only, changes neither GitHub nor local state, and adds `"dry_run": true, "commands": [{"argv": [...]}]` to its normal output. `git plan` and `deploy plan` are dry by default.
- **Event log.** Every state-changing v2 command logs to `events.jsonl` as `git_<action>`, `pr_<action>` or `deploy_plan`.
- **Template rendering** follows section 6.

### 3.2 `git detect [--run ID]`

This command only reads, and it ignores `git.enabled`. The run is optional. If a run is active, the result is stored in `run.json["git"]` (`repo`, `base_branch`, `mode`, `detect`). That is a local write only.

**Calls:**
- git:
  - `git rev-parse --is-inside-work-tree`
  - `git remote get-url <remote>`
  - `git rev-list --count HEAD`
  - `git ls-files`
  - `git branch -r`
- gh:
  - `gh --version`
  - `gh auth status`
  - `gh repo view o/r --json nameWithOwner,defaultBranchRef,visibility,isEmpty,viewerPermission,deleteBranchOnMerge,squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`
  - `gh api repos/o/r` (for `security_and_analysis`)
  - `gh api repos/o/r/rulesets`
  - `gh api repos/o/r/branches/<base>/protection` (404 means none)
  - `gh pr list -R o/r --state open --json number --limit 100`
- Local files:
  - `.github/workflows/*.y*ml`
  - CODEOWNERS (`.github/`, the root, or `docs/`)
  - `.github/pull_request_template.md`
  - `.github/dependabot.y*ml`

**Output:**

```json
{"git_repo": true,
 "gh": {"installed": true, "authenticated": true, "version": "2.62.0"},
 "remote": {"name": "origin", "url": "git@github.com:o/r.git", "github": true},
 "repo": "o/r", "visibility": "public", "permission": "ADMIN",
 "default_branch": "main", "base_branch": "main", "empty": false,
 "mode": "brownfield",
 "signals": {"commits": 120, "tracked_files": 340, "branches": 6, "open_prs": 2,
             "workflows": [".github/workflows/test.yml"], "codeowners": null,
             "pr_template": null, "dependabot": null},
 "protection": {"rulesets": [{"id": 1, "name": "main", "target": "branch", "enforcement": "active"}],
                "branch_protection": false},
 "merge_settings": {"squash": true, "merge": true, "rebase": true, "delete_branch_on_merge": false},
 "security": {"advanced_security": "disabled", "secret_scanning": "enabled",
              "push_protection": "disabled", "dependabot_alerts": null},
 "enabled": false,
 "warnings": []}
```

- `mode`:
  - `none` if not a git repo.
  - `greenfield` if commits ≤ 1, tracked files ≤ 5 and there are no workflows.
  - `brownfield` otherwise.
- Fields that cannot be determined are `null`.
- `enabled` is the effective `git.enabled`.

**Exit and failure modes.** Exit 0 whenever inspection completes, including the "not a repo" case (`mode: "none"`). A missing gh, no auth, a non-GitHub remote, gh older than 2.40 and API 403/404 responses do not fail the command. Each becomes `null` fields plus a `warnings` entry. Exit 1 only on an unexpected error, such as unreadable state. Dry-run does not apply.

### 3.3 `git plan [--run ID] [--base BRANCH] [--var NAME=VALUE ...] [--write] [--apply --yes]`

This computes the repo setup. The run is optional. With no flags it is a pure dry run: it reads GitHub and prints the plan.

- `--write` renders the repo template files into the working tree. Existing files are never overwritten. It makes no commit and no push: the files reach base through a normal PR, usually a repo-architect task.
- `--apply --yes` runs the `commands`, which change remote settings. It exists only for after the user said yes to the exact command list. It never writes files. Passing only one of `--apply` or `--yes` is exit 2: `refusing to apply settings without --apply --yes (user approval)`.

**Steps.** Run detect internally, then build:

1. `files`, from `templates/github/` (section 6):

   | Template | Target path | Included when |
   |---|---|---|
   | `CODEOWNERS` | `.github/CODEOWNERS` | always |
   | `pull_request_template.md` | `.github/pull_request_template.md` | always |
   | `workflows/ci.yml` | `.github/workflows/ci.yml` | always |
   | `workflows/codeql.yml` | `.github/workflows/codeql.yml` | `git.codeql` |
   | `dependabot.yml` | `.github/dependabot.yml` | `git.dependabot` |
   | `workflows/sonar.yml` | `.github/workflows/sonar.yml` | `git.sonar` |

   Each file's `action` is `create`, or `skip-exists` if the target path already exists.

2. `ruleset`. Load `templates/github/ruleset.main.json` and patch exactly these fields:
   - `conditions.ref_name.include`: `["~DEFAULT_BRANCH"]` when base is the default branch, otherwise `["refs/heads/<base>"]`.
   - `pull_request.parameters.required_approving_review_count`: `git.required_approvals`.
   - `pull_request.parameters.allowed_merge_methods`: `[git.merge_method]`.
   - `required_status_checks.parameters.required_status_checks`: `[{"context": c}]` for each effective required check.
   - Remove the `required_linear_history` rule when `merge_method == "merge"`.

3. `commands`, in this order. Each is an object: `{"id", "argv", "why", "status": "pending|satisfied|skipped"}`. A command already satisfied according to detect is `satisfied` and does not run.

   | id | argv (shape) | Condition |
   |---|---|---|
   | `bootstrap` | `git push -u <remote> HEAD:<base>` | Remote `isEmpty`. Needs a local commit: dry-run marks the step BLOCKED with a warning `make an initial commit first`; `--apply` exits 1 with that message. |
   | `merge-settings` | `gh repo edit o/r --enable-squash-merge --delete-branch-on-merge` (plus the flag for `merge_method` if it is not squash) | Missing settings. Brownfield only enables and never disables. |
   | `security` | `gh api -X PATCH repos/o/r --input -` with stdin `{"security_and_analysis": {"secret_scanning": {"status": "enabled"}, "secret_scanning_push_protection": {"status": "enabled"}}}` | `git.secret_scanning` and not already enabled |
   | `dependabot-alerts` | `gh api -X PUT repos/o/r/vulnerability-alerts` | `git.dependabot` |
   | `ruleset` | `gh api -X POST repos/o/r/rulesets --input <tmpfile>`, or `-X PUT repos/o/r/rulesets/<id>` if a ruleset named `orch-main` exists | See the brownfield rules |

   The ruleset goes last so that `bootstrap` is not blocked.

4. `vars`: the token values used (section 6.2). Token names are listed in `missing_vars`. In dry-run they do not fail. With `--write`, any missing var is exit 1: `missing --var: TEST_CMD, ...`.

**Brownfield rules.** These never touch a ruleset or classic branch protection that is not named `orch-main`. If base already has other protection, `ruleset` gets `status: "skipped"` and an entry in `skipped: [{"what": "ruleset", "reason": "existing protection 'X' on main kept"}]`. Existing workflows are kept, with this warning: `required_checks must match existing job names: <list>`. History is never rewritten.

**Output:**

```json
{"repo": "o/r", "base_branch": "main", "mode": "greenfield", "applied": false,
 "ruleset": {},
 "files": [{"path": ".github/workflows/ci.yml", "template": "workflows/ci.yml", "action": "create", "written": false}],
 "commands": [{"id": "ruleset", "argv": ["gh", "api", "-X", "POST", "repos/o/r/rulesets", "--input", "-"],
               "why": "protect main: PR + checks + linear history", "status": "pending"}],
 "vars": {"CODEOWNER": "@alice"}, "missing_vars": ["TEST_CMD"],
 "skipped": [], "warnings": [], "results": null}
```

With `--apply --yes`:
- `results` is `[{"id", "ok", "stderr"}]` and `applied` is true when all commands succeeded.
- Commands run sequentially and stop at the first failure.
- A rerun is idempotent, because satisfied steps are skipped.

**Failure modes:**

| Condition | Exit | Message or field |
|---|---|---|
| git disabled, not a repo, or a gh precondition fails | 1 | Section 3.1 messages |
| `permission` is not `ADMIN` and `--apply` was given | 1 | `needs admin on o/r; ask the owner to run the listed commands`. No command runs. Dry-run still exits 0, with a warning. |
| Private repo with `advanced_security != enabled` | 0 | `codeql` is dropped from the workflow files and required checks. Warning: `CodeQL needs GitHub Advanced Security on private repos; skipped` |
| Ruleset API 403 or 422 because of the plan tier (private free repo) | 1 on apply | `rulesets unavailable on this plan; main is protected only by the local Bash guard`. Earlier results are kept in the output. |
| A step fails | 1 | Output JSON is still printed to stdout with `results`, so the caller sees what was applied. This is the only exit-1 case with stdout. |
| `--write` with missing vars | 1 | `missing --var: ...` |

### 3.4 `git health [--run ID] [--create-tasks]`

This reads GitHub only. The run is optional unless `--create-tasks` is given.

**Calls:**
- `gh run list -R o/r --branch <base> --limit 20 --json databaseId,workflowName,status,conclusion,headSha,url,createdAt`. Take the latest finished run per `workflowName`; one with a newer unfinished run is also listed in `pending`.
- `gh api "repos/o/r/code-scanning/alerts?state=open&ref=refs/heads/<base>&per_page=100"`
- `gh api "repos/o/r/dependabot/alerts?state=open&per_page=100"`
- `gh api "repos/o/r/secret-scanning/alerts?state=open&per_page=100"`

A 403 or 404 from an alert source sets `available: false` for that source. It is not an error.

**Rules:**
- A CI run is failing when its conclusion is `failure`, `timed_out` or `startup_failure`.
- A code-scanning or Dependabot alert is blocking when its severity is in `git.health_fail_on`. Code scanning uses `rule.security_severity_level`, falling back to `rule.severity`. Dependabot uses `security_advisory.severity`.
- Every open secret-scanning alert is blocking.
- `healthy` means no failing CI and no blocking alerts.

**Finding ids:**
- `ci-<workflow-slug>`
- `cs-<number>`
- `dep-<number>`
- `secret-<number>`

**`--create-tasks`.** For each finding that does not yet have a task with the same `finding` (a CI failure that started after that task was finished counts as new), add task `H<n>` (the next free number):
- agent: `main-guardian`
- title: `Fix <summary>`
- acceptance: `["<finding id> resolved on <base> (git health)"]`
- finding: the finding id

If no team agent is named `main-guardian` or extends it, exit 1: `add a main-guardian agent first (team create)`.

**Output:**

```json
{"repo": "o/r", "base_branch": "main", "healthy": false, "pending": [],
 "ci": [{"workflow": "ci", "status": "completed", "conclusion": "failure", "sha": "abc", "url": "..."}],
 "alerts": {"code_scanning": {"available": true, "open": 3, "blocking": [{"number": 42, "severity": "high", "rule": "js/sql-injection", "path": "api/db.js", "url": "..."}]},
            "dependabot": {"available": true, "open": 1, "blocking": []},
            "secret_scanning": {"available": false, "open": 0, "blocking": []}},
 "findings": [{"id": "cs-42", "kind": "code_scanning", "summary": "js/sql-injection in api/db.js", "url": "..."}],
 "tasks_created": ["H1"]}
```

**Exit:** 0 when healthy, 3 when unhealthy, 1 on errors (section 3.1, or a `gh run list` failure).

### 3.5 `pr open TASK [--run ID] [--type TYPE] [--title T] [--summary TEXT] [--draft] [--dry-run]`

The author runs this to push its branch and open the PR, or to push again. Authors always push through `pr open`, never with raw `git push`.

**Preconditions (exit 1 on failure):**

| Condition | Message |
|---|---|
| Task exists | `unknown task T` |
| Status is `in_progress` | `T is <status>; pr open needs in_progress` |
| `branch` is set | `T has no branch; task start sets it` |
| The branch exists locally (`git rev-parse --verify <branch>`) | `branch <b> not found; create it: git switch -c <b> <remote>/<base>` |
| The branch is ahead of base | `nothing to open: <b> has no commits ahead of <base>` |
| Every file in `git diff --name-only <remote>/<base>...<branch>` is inside the task's ownership (task `owns`, else the agent's `owns`; same `owned_by` as v1) | `files outside T's ownership: a, b` |

**Calls:**
1. `git fetch <remote> <base>`
2. `git push -u <remote> <branch>`. Never force. A non-fast-forward rejection is exit 1: `push rejected (non-fast-forward); merge or rebase <base> locally, never force-push`.
3. `gh pr create -R o/r --base <base> --head <branch> --title <title> --body-file <tmp> [--draft]`

**Title and body:**
- `--type` is one of `feat|fix|docs|chore|refactor|test|ci|build|perf`. The default is `feat`.
- The default title is `<type>: <task title> [<TASK>]`. The squash commit takes this title, so it must be a conventional commit.
- The body is `templates/github/pull_request_template.md` rendered with the task values (section 6.2).

**Idempotency.** If `task.pr` exists with `state` not in `merged` or `closed`, only steps 1 and 2 run, the output has `"existing": true`, `state` resets to `open`, and `head_sha` updates. That is how the author pushes review fixes.

**Output:**

```json
{"task": "T3", "branch": "orch/r1/t3-task-crud", "pushed": true, "existing": false,
 "pr": {"number": 12, "url": "...", "state": "open", "head_sha": "abc"}, "warnings": []}
```

It records `task.pr`, using the shape in section 2.2. Exit codes are 0 or 1.

### 3.6 `pr review TASK --verdict approve|changes [--body-file FILE|-] [--run ID] [--dry-run]`

The reviewer runs this. The hook denies it to the task's own author (section 4).

**Preconditions (exit 1):**
- `task.pr` is set: `T has no PR`.
- The state is not `merged` or `closed`: `PR #n is <state>`.
- `--verdict changes` needs a non-empty body: `changes verdict needs --body-file`. The body is read from FILE, or from stdin for `-`.

**Calls:**
1. `gh pr view <n> -R o/r --json headRefOid`, which gives the current head sha.
2. `gh pr review <n> -R o/r --comment --body-file <tmp>`. The body starts with the marker line `<!-- orch-review task=<TASK> round=<k> verdict=<approve|changes> sha=<head> -->`. It always uses `--comment` and never `--approve` or `--request-changes`: GitHub rejects self-approval with one account, and the reviewer must never satisfy human-approval rules.
3. `gh api -X POST repos/o/r/statuses/<head> -f state=<success|failure> -f context=orch/review -f description="<TASK> round <k>: <verdict>"`. This is the native, required `orch/review` check.

**State update:**
- `review_rounds += 1`, so `k` is the new value.
- `reviewed_sha` is set to the head sha.
- `approve` sets `review: approved` and `state: approved`.
- `changes` sets `review: changes_requested` and `state: changes_requested`, plus `escalated: true` if `review_rounds >= git.max_review_rounds`.
- `approve` sets `escalated: false`.

**Output:**

```json
{"task": "T3", "pr": 12, "round": 2, "max_rounds": 3, "verdict": "changes",
 "state": "changes_requested", "escalated": false, "head_sha": "abc", "status_context": "orch/review"}
```

**Exit:** 0, or 3 when `escalated` is true (the orchestrator must ask the user before running another round), or 1.

### 3.7 `pr status (TASK | --all) [--run ID]`

This reads GitHub and updates the recorded `task.pr`. The orchestrator polls it.

**Call:** `gh pr view <n> -R o/r --json number,url,state,isDraft,headRefOid,baseRefName,mergeable,mergeStateStatus,statusCheckRollup,files,mergedAt,mergeCommit`

**Evaluation:**
- **Checks.** Normalise each rollup entry to `{name, state}`. The name is `name` for check runs and `context` for status contexts. The state is one of:
  - `success`: SUCCESS
  - `skipped`: SKIPPED
  - `neutral`: NEUTRAL
  - `failure`: FAILURE, CANCELLED, TIMED_OUT, ACTION_REQUIRED, ERROR or STARTUP_FAILURE
  - `pending`: anything else
- **Summary.** `failure` if any required check failed. `success` if all required checks are present with state success, skipped or neutral. `pending` otherwise: a missing required check counts as pending.
- **Review.** `approved` when the `orch/review` context on the head is `success` and `reviewed_sha == headRefOid`. `stale` when there is a recorded verdict but the head moved; then `state` goes back to `open`. Otherwise `changes_requested` or `none`, from the record.
- **Ownership.** `files[].path` checked against the task's ownership.
- **Gate fields:**
  - `review`: review is approved.
  - `checks`: the summary is success.
  - `ownership`: no files outside the task's ownership.
  - `mergeable`: `mergeable != "CONFLICTING"`, not draft, and `mergeStateStatus` not in `BLOCKED` or `DIRTY`.
  - `ready`: all of the above.
- `state` becomes `merged` if `mergedAt` is set, and `closed` if GitHub's state is CLOSED.

**Output (one task):**

```json
{"task": "T3", "pr": {"number": 12, "state": "approved", "head_sha": "abc"},
 "checks": {"summary": "pending", "required": [{"name": "ci", "state": "success"}, {"name": "codeql", "state": "pending"}], "other": []},
 "review": "approved", "files_outside_ownership": [],
 "gate": {"review": true, "checks": false, "ownership": true, "mergeable": true, "ready": false},
 "blocked_by": ["check pending: codeql"]}
```

`--all` gives `{"prs": [<one-task objects>]}` for every task with `pr` set and not `merged` or `closed`.

**Exit:** 0 (this command reports and does not judge), or 1 when there is no PR, the task is unknown, or gh fails.

### 3.8 `pr merge TASK [--run ID] [--yes] [--dry-run]`

Only the main session may run this. The hook denies it to subagents.

**The gate.** Run `pr status TASK` fresh. Then:
- `gate.ready` must be true.
- If `git.auto_merge` is false, `--yes` is also required: `auto_merge is off: merge needs --yes (user approval)`.
- Failing non-required checks produce warnings only.

**Call:** `gh pr merge <n> -R o/r --<merge_method> [--delete-branch] --match-head-commit <head_sha>`. `--match-head-commit` guarantees that the merged commit is the reviewed one. Never `--admin` or `--auto`.

After merging, `gh pr view <n> --json mergeCommit` gives `merged_sha`, and the state becomes `merged`. It does **not** mark the task done; the orchestrator still runs `task done --report`.

**Output:**

```json
{"task": "T3", "pr": 12, "merged": true, "method": "squash", "merge_commit": "def",
 "gate": {"review": true, "checks": true, "ownership": true, "mergeable": true, "ready": true},
 "blocked_by": [], "warnings": []}
```

**Exit:**
- 0 when merged.
- 3 when the gate is not met (`merged: false`, `blocked_by` filled). This includes a head that moved since review (`blocked_by: ["head changed since review; re-review"]`) and the missing `--yes`.
- 1 when `gh pr merge` fails (a conflict, the ruleset refused it, or the head mismatched at merge time; the message is the gh stderr), or on section 3.1 errors.

### 3.9 `deploy plan --answers FILE|- [--run ID] [--var NAME=VALUE ...] [--write] [--apply --yes]`

This turns the interview answers (section 7) into a deploy workflow, a credential checklist and environment settings commands. The run is optional.

- With no flags it prints only.
- `--write` renders the workflow files. Existing files are never overwritten.
- `--apply --yes` runs `settings_commands`. Passing only one of the two is exit 2, as in `git plan`.

The command **never** sets a secret, never reads or prints a secret value, never triggers a deployment and never approves one.

**Validation (exit 1 with `invalid answers: <field>: <why>`):**
- The answers follow the schema in section 7.2.
- `target` is known.
- Every required field for that target is present.
- `environments` is non-empty. For `pages` it is forced to `["github-pages"]`, with a warning if the user gave anything else.

**Files.** Render one file per environment, from the template in the section 6.1 target table, to `.github/workflows/deploy-<env>.yml`. For `target: other`, render no files and add the warning `no template for target 'other'; release-engineer writes the deploy workflow`.

**Credentials.** Take the catalog entries for the target (section 7.3), one per environment for environment-scoped items. `present` comes from these calls; on 403 it is `null`:
- `gh secret list -R o/r --env <env> --json name`
- `gh variable list -R o/r --env <env> --json name`

Names only are read.

**settings_commands:**

| id | argv | When |
|---|---|---|
| `env-<env>` | `gh api -X PUT repos/o/r/environments/<env> --input -`, with stdin `{"reviewers": [{"type": "User", "id": <id>}], "deployment_branch_policy": {"protected_branches": true, "custom_branch_policies": false}}` | Every environment. Reviewer ids come from `gh api users/<login> --jq .id` for each entry in `approvers`. |
| `pages-source` | `gh api -X POST repos/o/r/pages -f build_type=workflow` (or `-X PUT` if Pages already exists) | `pages` |
| `pages-domain` | `gh api -X PUT repos/o/r/pages -f cname=<domain>` | `pages` with `domain` set |
| `var-<env>-<NAME>` | `gh variable set NAME -R o/r --env <env> --body <value>` | Catalog `kind: variable` entries whose value is in `answers.variables`. These are non-secret ids only. |

Secrets are never in `settings_commands`. Each one appears in `credentials[].store` as a command the **user** runs in their own terminal: `gh secret set NAME -R o/r --env <env>`. That command prompts for the value, and no `--body` is ever generated.

**Output:**

```json
{"target": "vercel", "template": "workflows/deploy-vercel.yml", "environments": ["staging", "production"],
 "files": [{"path": ".github/workflows/deploy-production.yml", "action": "create", "written": false}],
 "credentials": [{"name": "VERCEL_TOKEN", "kind": "secret", "scope": "environment", "environment": "production",
                  "required": true, "obtain": "vercel.com > Account Settings > Tokens > Create",
                  "store": "gh secret set VERCEL_TOKEN -R o/r --env production", "present": false}],
 "settings_commands": [{"id": "env-production", "argv": ["gh", "api", "-X", "PUT", "repos/o/r/environments/production", "--input", "-"], "why": "required reviewers gate every deploy", "status": "pending"}],
 "approval_required": true, "missing_vars": [], "warnings": [], "results": null}
```

**Exit and failure modes:**
- Exit 0 on success.
- Exit 1 for invalid answers; missing vars with `--write`; any `--apply` step failing (stdout still carries `results`, as in `git plan`); or approver logins that cannot be resolved.
- Exit 2 for usage errors.
- Exit 0 with a warning when required-reviewer protection is unavailable (private repo on the free plan): `environment reviewers need a paid plan on private repos; deploys are NOT gated by GitHub. Use workflow_dispatch only and ask the user before each run`.

There is no `deploy run` command. Deploys happen when the generated workflow runs (on push to base, or on `workflow_dispatch`), and each run waits for an environment reviewer, the human, to approve it in GitHub.

---

### 3.10 `git identity [AGENT] [--run ID]`

Needs `git.enabled`. `AGENT` is a team agent's base name; without it, every team agent except `orchestrator` is listed. Exit 1 if `git.agent_identity` is false or the agent is unknown.

Name: `agent_name_format` with `{pokemon}`, `{owner}` (`git.agent_owner`, else `git config user.name`, else `orch`) and `{agent}`. Pokemon, in priority order: `git.agent_pokemon[agent]`; the built-in `ROLE_POKEMON` table keyed by the agent's `extends` role, then by its own name; otherwise a deterministic pick (`zlib.crc32` of the name) from a pool of 20 with linear probing, so no two agents in a run share one (a role-mapped agent whose Pokemon is already taken also falls back to the pool). Each identity carries `pokemon` and `dex`. Email, in priority order: `agent_emails[agent]`; `same` mode gives the user's email; otherwise plus-addressing `<local>+<agent>@<domain>` (agent part sanitised to `[a-z0-9._-]`); with no `git config user.email`, `<agent>@agents.invalid` and a warning. The email is printed only here and is used only in local git commands.

```json
{"identities": [{"agent": "api", "pokemon": "Machamp", "dex": 68, "name": "Machamp api agent", "email": "ch.v+api@example.com",
  "trailer": "Co-authored-by: Machamp api agent <ch.v+api@example.com>",
  "commit_flags": ["-c", "user.name=Machamp api agent", "-c", "user.email=ch.v+api@example.com"],
  "env": {"GIT_AUTHOR_NAME": "Machamp api agent", "GIT_AUTHOR_EMAIL": "ch.v+api@example.com"}}],
 "warnings": []}
```

Avatars: `scripts/fetch_pokemon_sprites.py` (standalone, not part of the plugin) downloads official artwork from the PokeAPI sprites repo to `~/.claude/orchestrator/avatars/<pokemon>.png` (`--all`, `--pokemon`, `--dry-run`; it imports the table from `orch.py` and refuses a destination inside the checkout). Nothing displays them automatically; upload one as the profile picture of the account an agent commits as. Sprites are third-party copyrighted artwork (Nintendo / Game Freak): personal use only, kept out of the repo on purpose; the plugin ships names, never images.

Agents commit with `git <commit_flags> commit`, using conventional commits plus the `Orch-Task` trailer and no Claude co-author trailer. `task start` prints `commit with: git <flags> commit`. `pr open` adds `identity_warnings` (commit author emails on `<base>..HEAD` other than the task agent's; empty when fine or identity is off). `pr merge` with squash adds `--body` with `Co-authored-by` trailers for the other agents who authored commits on the branch (output key `co_authors`).

**Avatars.** Git sets only a name and email. GitHub links a commit to an account by email, so plus addresses are not linked unless the user adds them to the account: the commit shows the agent's name with a default avatar. A distinct avatar per agent needs a separate account per agent address. In `same` mode all agents appear as the user's own account.

---

## 4. PreToolUse Bash guard

### 4.1 `hooks.json`

Keep the existing `Write|Edit|MultiEdit|NotebookEdit` entry byte-identical. Append a second entry to the `PreToolUse` array:

```json
{ "matcher": "Bash",
  "hooks": [ { "type": "command", "command": "python3 \"${CLAUDE_PLUGIN_ROOT}/skills/orchestrate/scripts/orch.py\" hook pretool", "timeout": 10 } ] }
```

`hook_pretool` dispatches as follows:
- `tool_name == "Bash"` goes to `bash_guard(ctx, p)`.
- The write tools keep the v1 code path unchanged.
- Any other tool returns.

`bash_guard` returns silently, with no output, unless the effective `git.enabled` is true and the cwd is inside a git repo. That makes it a no-op for v1.

### 4.2 Parsing

1. Take `tool_input.command`.
2. Split it into segments on `&&`, `||`, `;`, `|`, `&` and newlines (outside quotes), then `shlex.split` each segment.
3. In each segment, skip leading `VAR=value` assignments and any `sudo`, `command`, `env` or `exec`.
4. For `bash|sh|zsh -c STR` and `eval STR`, parse STR recursively, up to a depth of 3.
5. `git` may carry global options before its subcommand (`-C dir`, `-c k=v`, `--git-dir=...`). Skip them.
6. If `shlex` fails on a segment that contains `push`, `merge`, `secret` or `pending_deployments`, return **ask** (fail closed), with the reason `could not parse command`.

The **base** for these rules is `run.json.git.base_branch`, then `git.default_branch`. A bare `git push` targets the current branch, from local `git rev-parse --abbrev-ref HEAD` in the payload `cwd`. No network calls are allowed in the hook.

### 4.3 Rules

The first match wins. Deny means `permissionDecision: "deny"`, and every reason is prefixed with `agent-orchestrator: `. Each deny is logged as a `git_guard_denied` event with the command.

| # | Who | Command pattern | Decision | Reason text |
|---|---|---|---|---|
| D1 | anyone | `git push` with `-f`, `--force`, `--force-with-lease`, `--force-if-includes`, `--mirror`, or any refspec starting with `+` | deny | `force-push is never allowed` |
| D2 | anyone | `git push` whose destination is base: a refspec `base`, `*:base`, `:base`, `HEAD:base`, `refs/heads/base`; `--all`; `--delete base`; or a bare `git push` / `git push <remote>` while the current branch is base | deny | `pushing to <base> is not allowed; open a PR: orch.py pr open <task>` |
| D3 | anyone | `gh pr merge ...` (raw) | deny | `merge through orch.py pr merge <task>, which requires an approved review and green checks` |
| D4 | anyone | Any `gh` command with `--admin` | deny | `--admin bypasses protection; not allowed` |
| D5 | anyone | `gh api` whose path contains `/statuses/` or `/pending_deployments`, or `gh run approve`/`gh api` that approves deployments | deny | `review status and deployment approvals are set only by orch.py / the user` |
| D6 | subagent (`agent_type` set) | `orch.py pr merge`, `orch.py git plan ... --apply`, `orch.py deploy plan ... --apply` | deny | `only the orchestrator (main session) may do this, after user approval` |
| D7 | subagent | `orch.py pr review <T>` where the caller's base name equals task T's `agent` | deny | `authors cannot review their own PR` |
| D8 | subagent | `orch.py pr open <T>` where the caller's base name differs from task T's `agent` | deny | `you can only open PRs for your own tasks` |
| A1 | anyone | `gh secret set/delete`, `gh variable set/delete`, `gh workflow run`, `gh repo edit`, `gh release create`, and `gh api -X POST/PUT/PATCH/DELETE` (or `--method`) on a `repos/*/` path containing `rulesets`, `/protection`, `environments`, `pages`, `actions/secrets`, `actions/variables`, `collaborators` or `/alerts/` | ask | `repo setting / secret / deploy change: needs explicit user approval` |

- The caller's base name is resolved through `run.names` and `fallback_identity`, the same as for ownership.
- Main-session `orch.py` invocations of `pr merge`, `git plan --apply --yes` and `deploy plan --apply --yes` are allowed by the hook. Their own gates (gate, `--yes`) apply, and the gh calls they make run in a subprocess the hook never sees, which is intended.
- **Limit.** The guard is a seatbelt. A determined shell can get around it. The real enforcement is the GitHub ruleset and the environment reviewers.

---

## 5. Roles (`templates/roles.json` additions)

These are seed roles, used through `"extends"`. Each one needs the v1 required fields (`role`, `description`, `objective`, `responsibilities`, `outputs`, `validation`) and must pass `orch agent validate`. The `owns` column is a suggested default for plan authors. Seeds carry no `owns`.

| Key | role | model | tools | disallowedTools | Suggested owns | Key constraints |
|---|---|---|---|---|---|---|
| `reviewer` | Code Reviewer | opus | Read, Grep, Glob, Bash | Write, Edit, MultiEdit, NotebookEdit | `[]` (read-only) | Review with `gh pr diff <n>` and `gh pr view`. Check the diff against the task acceptance and the contracts. The verdict goes **only** through `orch.py pr review T --verdict ...`. Never push, merge or edit files. Comments are actionable, with a file:line, a problem and a fix. |
| `security-gate` | Security Gate | opus | Read, Grep, Glob, Write, Edit, Bash | none | `.github/workflows/codeql.yml`, `.github/workflows/sonar.yml`, `.github/dependabot.yml`, `SECURITY.md` | Owns the security workflow configs and triages code-scanning, Dependabot and secret alerts (`git health`). Fixes go through PRs. Dismissing an alert is a settings change that needs user approval (guard A1). Never weaken a check to make it pass. |
| `release-engineer` | Release Engineer | sonnet | Read, Grep, Glob, Write, Edit, Bash | none | `.github/workflows/ci.yml`, `.github/workflows/deploy-*.yml`, `docs/deploy.md` | Renders and adjusts CI and deploy workflows (`deploy plan --write`), the post-deploy smoke test and the rollback doc. Never deploys, never sets secrets, never approves a deployment. |
| `repo-architect` | Repository Architect | sonnet | Read, Grep, Glob, Write, Edit, Bash | none | `.github/CODEOWNERS`, `.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/**` | Runs `git plan` (dry run) and `git plan --write`, then proposes the settings commands to the orchestrator. Never runs `--apply`. Brownfield: keeps existing conventions and never rewrites history or protection. |
| `main-guardian` | Main Branch Guardian | sonnet | Read, Grep, Glob, Write, Edit, Bash | none | Per task (narrowed to the files a finding touches) | Fixes findings from `git health` through hotfix branches and the same PR loop. Smallest fix, plus a regression test. Never pushes to base. |

---

## 6. Templates (`templates/github/`)

### 6.1 Exact files

```
templates/github/
├── ruleset.main.json
├── CODEOWNERS
├── pull_request_template.md
├── dependabot.yml
└── workflows/
    ├── ci.yml
    ├── codeql.yml
    ├── sonar.yml
    ├── deploy-pages.yml
    ├── deploy-vercel.yml
    ├── deploy-netlify.yml
    ├── deploy-container.yml
    ├── deploy-aws-oidc.yml
    ├── deploy-gcp-oidc.yml
    └── deploy-azure-oidc.yml
```

Each target maps to one template:

| Target | Template |
|---|---|
| `pages` | `deploy-pages.yml` |
| `vercel` | `deploy-vercel.yml` |
| `netlify` | `deploy-netlify.yml` |
| `fly` | `deploy-container.yml` (with `CONTAINER_HOST=fly`) |
| `render` | `deploy-container.yml` (with `CONTAINER_HOST=render`) |
| `railway` | `deploy-container.yml` (with `CONTAINER_HOST=railway`) |
| `aws` | `deploy-aws-oidc.yml` |
| `gcp` | `deploy-gcp-oidc.yml` |
| `azure` | `deploy-azure-oidc.yml` |
| `other` | none |

### 6.2 Tokens and rendering

- **Inline token.** `__ORCH_<NAME>__`, where NAME matches `[A-Z0-9_]+`. Tokens are valid plain YAML scalars and markdown, so unrendered templates still parse.
  - Values must be single-line and must not contain `${{` (expression-injection hygiene). A value that breaks this is exit 1: `invalid value for <NAME>`.
- **Line token.** A line that holds only indentation and `# __ORCH_<NAME>__`. The whole line is replaced by a multi-line value, and each value line gets that indentation. An empty value removes the line.
- **Errors.** An unknown or unfilled token is a render error, listed in `missing_vars`, unless the command defines a fallback for it.
- **GitHub expressions.** `${{ secrets.NAME }}` and `${{ vars.NAME }}` are literal GitHub expressions in templates. They are never tokens.
- **Value precedence.** `--var NAME=VALUE`, then the inferred value, then the default. `NAME` in `--var` is given without the `__ORCH_` and `__` wrapper.
- **Fixed GitHub names.** CI and CodeQL jobs need stable check names: in `ci.yml`, job id `ci` with `name: ci`; in `codeql.yml`, job id `codeql` with `name: codeql`, a single job, no matrix. These must match `git.required_checks`.
- **Pinning.** Every `uses:` is pinned to an exact existing release tag, such as `actions/checkout@v7.0.1`, never a moving major or a branch. Dependabot's `github-actions` entry keeps them current.
- **Permissions.** Workflows set top-level `permissions: contents: read` and widen per job only where needed (`id-token: write` for OIDC, `pages: write` for Pages, `security-events: write` for CodeQL).
- **Environments.** Every deploy job sets `environment: __ORCH_ENVIRONMENT__`, which is the human approval gate. Triggers are `on: push: branches: [__ORCH_BASE_BRANCH__]` plus `workflow_dispatch`. The last step is a smoke test: `curl -fsS --retry 5 --retry-delay 10 __ORCH_SMOKE_URL__`.

| File | Tokens (inferred or default source) |
|---|---|
| `ruleset.main.json` | **None.** Static, valid JSON. The CLI patches the named fields (section 3.3). Content: `name: "orch-main"`, `target: "branch"`, `enforcement: "active"`, `conditions.ref_name.include: ["~DEFAULT_BRANCH"]`, `bypass_actors: []`. Rules: `deletion`; `non_fast_forward`; `required_linear_history`; `pull_request` (`required_approving_review_count: 0`, `dismiss_stale_reviews_on_push: true`, `require_code_owner_review: false`, `require_last_push_approval: false`, `required_review_thread_resolution: false`, `allowed_merge_methods: ["squash"]`); `required_status_checks` (`strict_required_status_checks_policy: false`, `do_not_enforce_on_create: true`, `required_status_checks: [{"context": "ci"}, {"context": "codeql"}, {"context": "orch/review"}]`). |
| `CODEOWNERS` | `__ORCH_CODEOWNER__` (default: `@` + `gh api user --jq .login`). Content: `* __ORCH_CODEOWNER__`. |
| `pull_request_template.md` | `__ORCH_TASK_ID__`, `__ORCH_TASK_TITLE__`, `__ORCH_RUN_ID__`, `__ORCH_ACCEPTANCE__` (markdown `- [ ] item` list), `__ORCH_SUMMARY__` (`--summary`, default `_pending_`). Sections: Task, Acceptance, Summary (ORCH_REPORT), Checklist, and the trailer line `Orch-Task: __ORCH_RUN_ID__/__ORCH_TASK_ID__`. When `git plan --write` renders it for `.github/`, every token falls back to `<!-- fill in -->`. |
| `dependabot.yml` | Line token `# __ORCH_DEPENDABOT_UPDATES__`, generated from the lockfiles present: `package.json` gives npm, `requirements*.txt` or `pyproject.toml` gives pip, `go.mod` gives gomod, `Cargo.toml` gives cargo, `pom.xml` gives maven, `Gemfile` gives bundler, `Dockerfile` gives docker. Each entry is `directory: "/"` with a weekly schedule. The `github-actions` entry is fixed in the template. |
| `workflows/ci.yml` | `__ORCH_BASE_BRANCH__`, `__ORCH_INSTALL_CMD__`, `__ORCH_BUILD_CMD__`, `__ORCH_TEST_CMD__`. None of the three commands has a default, because a CI that passes trivially is a fake gate. Triggers: `pull_request` and `push` to base. |
| `workflows/codeql.yml` | `__ORCH_BASE_BRANCH__`, `__ORCH_CODEQL_LANGUAGES__` (inferred from `gh api repos/o/r/languages`: JavaScript/TypeScript gives `javascript-typescript`, Python gives `python`, Go gives `go`, Java/Kotlin gives `java-kotlin`, C# gives `csharp`, Ruby gives `ruby`, C/C++ gives `c-cpp`, Swift gives `swift`; always add `actions`; comma-joined). |
| `workflows/sonar.yml` | `__ORCH_BASE_BRANCH__`. Uses `${{ secrets.SONAR_TOKEN }}`, `${{ vars.SONAR_ORGANIZATION }}` and `${{ vars.SONAR_PROJECT_KEY }}`. Job name `sonar`, never required. |
| `deploy-pages.yml` | `__ORCH_BASE_BRANCH__`, `__ORCH_ENVIRONMENT__` (=`github-pages`), `__ORCH_BUILD_CMD__`, `__ORCH_OUTPUT_DIR__`, `__ORCH_SMOKE_URL__` |
| `deploy-vercel.yml` | Common tokens (base branch, environment, smoke URL) plus `__ORCH_VERCEL_PROD_FLAG__` (`--prod` for `production`, otherwise empty) |
| `deploy-netlify.yml` | Common tokens plus `__ORCH_BUILD_CMD__`, `__ORCH_OUTPUT_DIR__`, `__ORCH_NETLIFY_PROD_FLAG__` (`--prod` or empty) |
| `deploy-container.yml` | Common tokens plus `__ORCH_CONTAINER_HOST__` (`fly`, `render` or `railway`, from `target`) and `__ORCH_APP_NAME__` (the Fly app or Railway service; for render the fallback is `-`). It holds three host steps, each guarded by `if: ${{ '__ORCH_CONTAINER_HOST__' == '<host>' }}`. **fly:** a setup-flyctl action, then `flyctl deploy --remote-only --app __ORCH_APP_NAME__` with `FLY_API_TOKEN: ${{ secrets.FLY_API_TOKEN }}`. **render:** `curl -fsS -X POST "${{ secrets.RENDER_DEPLOY_HOOK_URL }}"`. **railway:** a pinned Railway CLI, then `railway up --service __ORCH_APP_NAME__` with `RAILWAY_TOKEN: ${{ secrets.RAILWAY_TOKEN }}`. All pinned versions stay in the template. |
| `deploy-aws-oidc.yml` | Common tokens plus `__ORCH_DEPLOY_CMD__`. Uses `${{ vars.AWS_ROLE_ARN }}` and `${{ vars.AWS_REGION }}`. |
| `deploy-gcp-oidc.yml` | Common tokens plus `__ORCH_DEPLOY_CMD__`. Uses `${{ vars.GCP_WORKLOAD_IDENTITY_PROVIDER }}` and `${{ vars.GCP_SERVICE_ACCOUNT }}`. |
| `deploy-azure-oidc.yml` | Common tokens plus `__ORCH_DEPLOY_CMD__`. Uses `${{ vars.AZURE_CLIENT_ID }}`, `${{ vars.AZURE_TENANT_ID }}` and `${{ vars.AZURE_SUBSCRIPTION_ID }}`. |

**Auto values.**
- Every renderer: `REPO`, `BASE_BRANCH`, `RUN_ID`.
- `deploy plan` adds `ENVIRONMENT`, filled per rendered file.
- Answer fields map onto tokens: `build_cmd` to `BUILD_CMD`, `output_dir` to `OUTPUT_DIR`, `app_name` to `APP_NAME`, `deploy_cmd` to `DEPLOY_CMD`, `smoke_urls[env]` to `SMOKE_URL`.

---

## 7. Deploy interview and credential checklist

### 7.1 Questions

The interview uses AskUserQuestion, which allows at most 4 questions per call and 2 to 4 options each, plus "Other". It runs before the plan is approved, in two calls.

**Call 1:**
1. **Category**: "Where should this deploy?" The options are Static site (Pages / Netlify / Vercel), Container host (Fly / Render / Railway), Cloud (AWS / GCP / Azure) and Not now. "Not now" skips the rest of the interview, and no deploy is planned.
2. **Environments**: Production only, or Staging + Production.
3. **Approvers**: "Who approves each deploy in GitHub?" The options are Me (the gh-authenticated user) and Me + others (Other: comma-separated logins).
4. **Domain**: Provider default URL, or a custom domain (Other: the domain).

**Call 2:**
5. **Provider** within the category (3 options).
6. **Build/run**: for static targets, the build command and output dir (offer the detected values as options). For Fly/Railway, the app or service name. For clouds, the deploy command, for example `aws s3 sync dist s3://<bucket> --delete`, `gcloud run deploy <svc> --source .` or `az webapp deploy ...`.
7. **Smoke URL** for each environment. Default: the provider URL or `https://<domain>`.
8. **Credentials**. Show the checklist from `deploy plan` (section 7.3), then: "Secrets are set by you with `gh secret set` (value prompted, never shown to Claude). Non-secret ids (OIDC role/ids, project ids) can be set by the orchestrator after your approval." The options are OK, or I'll set everything myself.

### 7.2 Answers file (`deploy plan --answers`)

```json
{"target": "vercel",
 "environments": ["staging", "production"],
 "approvers": ["alice"],
 "domain": null,
 "smoke_urls": {"staging": "https://x-staging.vercel.app", "production": "https://x.vercel.app"},
 "build_cmd": "npm run build",
 "output_dir": "dist",
 "app_name": null,
 "deploy_cmd": null,
 "variables": {"production": {"VERCEL_ORG_ID": "team_x", "VERCEL_PROJECT_ID": "prj_y"}},
 "self_service": false,
 "custom_credentials": []}
```

Fields:
- `target`: one of `pages`, `vercel`, `netlify`, `fly`, `render`, `railway`, `aws`, `gcp`, `azure` or `other`.
- `approvers`: the default is the authenticated user.
- `self_service: true`: the user sets the variables too, so no `var-*` commands are generated.
- `custom_credentials`: for `other`. Each entry is `{"name", "kind", "obtain"}`.

| Field | Default | Required for |
|---|---|---|
| `smoke_urls` | `{}` | All targets except `other`, one per environment |
| `build_cmd` | `null` | `pages`, `netlify` |
| `output_dir` | `null` | `pages`, `netlify` |
| `app_name` | `null` | `fly`, `railway` |
| `deploy_cmd` | `null` | `aws`, `gcp`, `azure` |
| `variables` | `{}` | Never; values for catalog `kind: variable`, keyed by environment |
| `self_service` | `false` | Never |
| `custom_credentials` | `[]` | Never; used by `other` |

### 7.3 Credential catalog

The CLI constant and the docs agent's `reference/deploy.md` use exactly these names.

Each checklist item has this shape (same as the `deploy plan` output):

```
{name, kind: secret|variable|trust, scope: environment|repository, environment, required, obtain, store, present}
```

`reference/deploy.md` has one section per target. Each section has this table:

| Name | Kind | Scope | Where to obtain (console path or CLI) | How to store (exact command; values never shown) | Least privilege / expiry |
|---|---|---|---|---|---|

After the table, each section has these subsections: OIDC trust setup (clouds only), First deploy, Rollback, and Smoke test.

Catalog:

| Target | Items (kind) |
|---|---|
| pages | No credentials. It uses `GITHUB_TOKEN` with `pages: write` and `id-token: write`. Setup consists of the `pages-source` and `pages-domain` settings commands, plus a DNS CNAME that the user creates. |
| vercel | `VERCEL_TOKEN` (secret), `VERCEL_ORG_ID` (variable), `VERCEL_PROJECT_ID` (variable). The ids come from `.vercel/project.json` after `vercel link`. |
| netlify | `NETLIFY_AUTH_TOKEN` (secret: User settings > Applications > Personal access tokens), `NETLIFY_SITE_ID` (variable: Site configuration > Site details) |
| fly | `FLY_API_TOKEN` (secret: `fly tokens create deploy -a <app>`, app-scoped) |
| render | `RENDER_DEPLOY_HOOK_URL` (secret: Service > Settings > Deploy Hook) |
| railway | `RAILWAY_TOKEN` (secret: Project Settings > Tokens, a project token) |
| aws | `AWS_ROLE_ARN` (variable), `AWS_REGION` (variable). Trust: an IAM OIDC provider for `token.actions.githubusercontent.com`, audience `sts.amazonaws.com`, and a role trust policy with `sub` = `repo:<owner>/<repo>:environment:<env>`. |
| gcp | `GCP_WORKLOAD_IDENTITY_PROVIDER` (variable), `GCP_SERVICE_ACCOUNT` (variable). Trust: a Workload Identity pool with the provider condition `assertion.repository=='<owner>/<repo>'`, and `roles/iam.workloadIdentityUser` on the service account. |
| azure | `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` (variables). Trust: a federated credential on the app registration with subject `repo:<owner>/<repo>:environment:<env>`. |
| sonar (optional, from `git.sonar`) | `SONAR_TOKEN` (secret, repository scope), `SONAR_ORGANIZATION` (variable), `SONAR_PROJECT_KEY` (variable) |

All cloud targets use OIDC only and never long-lived access keys. If the user offers keys, refuse to template them and point to the trust setup.

---

## 8. End-to-end flow (for SKILL.md; the docs agent writes the prose)

**Phase R.** This runs when a GitHub remote exists or the user supplies a repo.
1. `git detect`.
2. Ask whether to enable the repo flow. If yes, the plan gets `"git": {"enabled": true}`.
3. Run the deploy interview (section 7).
4. Run `git plan` (dry) and `deploy plan` (print-only). Put their `commands`, `settings_commands`, `files` and credential checklist into the plan file.
5. The user approves the plan. That approval is the yes for those exact commands.
6. After approval:
   - Run `git plan --apply --yes`.
   - The repo-architect task runs `git plan --write` and opens a PR. The release-engineer runs `deploy plan --write`.
   - The user sets the secrets.
   - Run `deploy plan --apply --yes` for environments and variables.

**PR loop per task:**
1. `task start T`, which records the branch.
2. The author runs `git switch -c <branch> <remote>/<base>`, commits with conventional commits plus the trailer `Orch-Task: <run>/<T>`, and runs `pr open T`.
3. The reviewer runs `pr review T --verdict ...`.
4. If the verdict is `changes`, the author fixes and runs `pr open T` again.
5. Repeat until `approve`. Exit 3 (`escalated: true`) means ask the user.
6. The orchestrator polls `pr status T` until `gate.ready`.
7. The orchestrator runs `pr merge T`, then `task done T --report -`.
8. Run `git health` after each merge and before `run close`. If unhealthy, run `git health --create-tasks`, and the main-guardian tasks go through the same loop.

**Deploy.** A merge to base triggers the deploy workflows. Each one waits in GitHub for an environment reviewer. The orchestrator tells the user that a deploy is waiting and never approves it.

---

## 9. Backward compatibility (v1 unchanged)

When the effective `git.enabled` is false (the default), or the project is not a git repo:

- All v1 commands produce byte-identical output. The `task start`, `task done` and `status` additions in section 2.3 are skipped. `status --json` has no `prs` key.
- `run init` writes no `git` or `deploy` objects unless the plan has them. A v1 `run.json` without the new task fields loads and works.
- `hook pretool` for Bash prints nothing and exits 0. Write-tool behaviour is unchanged.
- `git plan`, `git health`, `pr *` and `deploy plan` exit 1 with the "git integration is off" message. `git detect` still works, read-only.
- `plan --check` on a v1 plan (no `git` key) gives the same result as before.
- `tests/e2e` scenarios and the existing `tests/test_orch.py` pass unchanged.
- **Cost.** Matching Bash adds one Python start per Bash call (about 50ms), and `bash_guard` returns right after reading config. That cost is accepted.

---

## 10. Test expectations (for the cli agent)

- Mock `run_gh` and `run_git` only, with no network calls. Record the argv for assertions.
- Each command gets at least a success test and its main failure mode. For `pr merge`, that is the gate unmet (exit 3), the missing `--yes` when `auto_merge` is false, and that `--match-head-commit` is passed.
- Guard rules D1 to D8 and A1 each get a positive and a negative case. Include chained commands (`a && git push origin main`), `git -C x push`, `bash -c "git push -f"`, and a bare `git push` on base.
- Rendering:
  - Unknown tokens make `missing_vars` non-empty.
  - A newline or `${{` in a value is rejected.
  - The line token works.
  - All unrendered templates parse as YAML/JSON. Use JSON parsing for `ruleset.main.json`. YAML parsing is optional if PyYAML is absent; report the YAML check as not run.
- Version: set `VERSION = "2.0.0"`.

---

## 11. CLI reference rows (for `protocol.md`)

| Command | Purpose |
|---|---|
| `git detect [--run ID]` | Inspect repo, gh, protection and security; greenfield or brownfield (read-only, always available) |
| `git plan [--base B] [--var K=V..] [--write] [--apply --yes]` | Ruleset, repo files and settings commands; dry by default |
| `git health [--create-tasks]` | Main CI and alerts; exit 3 when unhealthy; creates main-guardian tasks |
| `pr open T [--type X] [--title T] [--summary S] [--draft] [--dry-run]` | Push the task branch and open or update its PR (author) |
| `pr review T --verdict approve\|changes [--body-file F\|-] [--dry-run]` | Post the review and set the `orch/review` status (reviewer) |
| `pr status T\|--all` | Checks, review, ownership and gate for a task's PR |
| `pr merge T [--yes] [--dry-run]` | Merge when the gate is met (orchestrator only); exit 3 when blocked |
| `deploy plan --answers F [--var K=V..] [--write] [--apply --yes]` | Deploy workflow, credential checklist and environment settings; never secrets, never deploys |

---

## 12. Deviations from `plans/v2.md` (decided here)

1. **`deploy-netlify.yml`, `deploy-gcp-oidc.yml` and `deploy-azure-oidc.yml` are added.** The coordinator's list named only `deploy-aws-oidc`, but the decisions name GCP and Azure OIDC as targets. Fly, Render and Railway share `deploy-container.yml`, with one host step per host.
2. **`dependabot.yml` lives at `templates/github/dependabot.yml`** and renders to `.github/dependabot.yml`. It is not a workflow.
3. **The review gate is the `orch/review` commit status, not a GitHub approval.** A single gh account cannot approve its own PR, so `required_approvals` defaults to 0.
4. **`strict_required_status_checks_policy: false`.** Requiring branches to be up to date would serialise parallel PRs. `git health` on base catches integration breakage.
5. **Raw `gh pr merge` is always denied.** The only route is `orch.py pr merge`, which enforces the gate. This meets "deny unless approved + checks green" without network calls in the hook.
6. **`git plan --write`, `deploy plan --write` and `deploy plan --apply --yes` are added.** Templates need consistent token filling, and environment creation is a settings change that needs the same approval path as `git plan --apply`.
