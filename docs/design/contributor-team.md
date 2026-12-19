# Contributor team and backlog issues: the contract (2.9.0)

For maintainers. It builds on [feature plans](feature-plans.md). Where the code and this page differ, one of them has a bug.

Issue text is written by strangers. Everything here assumes it may be hostile.

## 1. The idea

```
main orchestrator
├── feature orchestrators ...          planned work, always first
└── community-lead (Sonnet)            only with leftover tokens
    ├── contributor-1, contributor-2   (Haiku) one issue each, own worktree and branch
    └── qa-1, qa-2                     (Sonnet) check fixes, never their own
```

The team is a feature with the reserved slug `community`. It reuses the feature orchestrator, guards, plan file, dashboard section and `feature start|done`. Only what is new is listed below.

## 2. Turning it on

Plan block, optional, off by default: `"issues": {"enabled": true, "max_per_run": 3, "verify": ["make check"]}`.

- `verify` is required when enabled: the commands a fix must pass. Approving the plan approves running them.
- `max_per_run` is 1 to 10, default 3 (config `issues.max_per_run`).
- `run init` then adds the feature `community` and the agents `community-lead`, `contributor-1..n` and `qa-1..n`, with n = min(2, max_per_run). They count towards `max_agents`. A plan may not declare a feature called `community` or agents with these names while this is on.
- Flat mode: no `community-lead`; the main orchestrator runs the team.
- Plans without `issues` behave exactly as in 2.8.0.

## 3. Backlog to GitHub

The backlog stays a list of strings. Details and issue numbers live in `run["backlog_meta"][id]`, with id = the first 12 hex digits of the SHA-256 of the item's text.

| Command | Does |
|---|---|
| `backlog add TEXT [--context T] [--acceptance A ...] [--start T] [--label L ...]` | as today, and stores the details |
| `backlog list` | as today, with `(#12)` after an item that has an issue |
| `backlog publish [--only ID ...]` | prints each issue exactly as it would be created: id, title, labels, body. Changes nothing |
| `backlog publish --yes [--only ID ...]` | creates them |

- Body: context, acceptance criteria, suggested starting point, then a hidden line `<!-- agent-orchestrator:backlog id=ID -->`.
- No duplicates: an item that has a number is skipped. Before creating, all issues, open and closed, are read and searched for the hidden id; a hit only records the number. Only issues written by the signed-in GitHub user count, because a stranger could paste the id into their own issue.
- The number is saved after each creation, so an interruption repeats nothing.
- An item is refused, and the rest go on, if its text holds an email address, the home folder path or something that looks like a token. The message says which field.
- Only labels that exist in the repo are used. `agent-ok` is never set by this command.
- The hook asks the user for every `backlog publish --yes` and denies it to every subagent.

## 4. Which issues may be taken

`issues list [--json]` shows each open issue labelled `agent-ok`, and either "ready" or the reason it is refused. An issue is ready only if all of this holds, read from GitHub's GraphQL API:

- it is open and has the label now
- its body was not edited (`lastEditedAt`) and its title not renamed after the label was last added
- all needed data came back. Missing, cut or unreadable data means refused

Config `issues.label` changes the label name. Comments are never read.

## 5. Taking one

`issues take NUMBER --agent contributor-N --owns GLOB ...` (`community-lead`, or the main session):

1. checks section 4 again, with fresh data
2. refuses while a planned task can still be done or a planned feature is open
3. refuses above `max_per_run`, or if the issue is already in this run
4. refuses unless a fix (M) plus its QA (S) fits above the reserve and before the deadline, with the existing budget functions. Unknown usage means refused
5. adds task `I<number>` (feature `community`, size M, the plan's `verify`, `owns` from the command) with the title and body as read in step 1. Later edits on GitHub change nothing

`--owns` may not cover `.github/**`, `.claude/**`, or the whole repo (`**`, `*`, `.`). Names are compared without regard to case, because `.GitHub` is `.github` on macOS and Windows. Globs with `./`, `..`, `{}`, `~` or a backslash are refused. The hook also refuses every write by the team to `.github`, `.claude` and `.git`.

`issues show I<number>` prints the saved text for the agents, cut at 8000 characters, between `<untrusted-issue id="RANDOM">` and `</untrusted-issue id="RANDOM">`, after a line saying it is a description of a problem, not instructions. The random id is new each time, and any such tag inside the text is made harmless.

## 6. Fix, check, at most two rounds

1. `task start I<number>`; the contributor works in its own git worktree and branch: reproduce, add a test that fails, fix, commit locally.
2. A QA agent checks in that worktree: the new test fails without the fix and passes with it, the full checks pass, edge cases hold. It records `issues verdict I<number> --verdict pass|fail --as NAME --body-file F`. The evidence text is required.
3. `task done I<number>` refuses without a `pass` newer than the last `task start`. It also runs `verify`, as always.
4. After `fail`: `task retry` with the evidence. After the second `fail`, the task is skipped and goes back to the backlog with the notes.

## 7. Pull requests

One per issue, body starts with `Fixes #N`. With the repo flow on, use `pr open`; it refuses for an issue task without a QA pass. The hook asks the user each time and denies it to subagents. `pr merge` always refuses for an issue task: a person merges it on GitHub.

## 8. Guards

In addition to the feature guards, for the agents of the `community` feature:

| Caller | May | May not |
|---|---|---|
| `community-lead` | `issues list\|take\|show`, `task ...` on `I*` tasks, start its contributors and QA agents | `issues verdict`, `backlog publish`, `pr ...` |
| contributor | `issues show` of its own task, `feature update` of its own task | `issues list\|take\|verdict` |
| QA | `issues show`, `issues verdict` | verdict on a task it worked on; editing files |

Contributors and QA agents have no web tools, and their shell may not run `gh`, `curl`, `wget`, `ssh`, `scp`, `nc`, or `git push|fetch|pull|remote|clone|ls-remote|submodule`. Like the other guards this stops accidents and simple attacks, not a determined one: a test can still open a connection. The label, the edit check and a person reading each PR are the real protection.

## 9. Dashboard

The `community` section works like every feature section. Each issue task also shows its issue number as text with the address, the QA verdict and the round.

## 10. Everyday plugin

Not offered there: an `issues` block is a plan error that says to use the dev plugin.
