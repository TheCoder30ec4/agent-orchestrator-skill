# Plan files

They live in `plans/` in the project, are written by the main orchestrator only, and are updated after every change of status. Do not overwrite a file there that you did not write: choose another name.

Status words: `not started`, `in progress`, `blocked`, `done`, `cut`. A task is done only after its check passed.

## plans/INDEX.md

```markdown
# Plans

| Feature | Status | Tasks done | Plan |
|---|---|---|---|
| Sign-in | in progress | 1 of 3 | [sign-in](sign-in.md) |

## Backlog
- Remember the last used email
```

## One file per feature

```markdown
# Sign-in

Status: in progress

## Goal
People can sign in with email and password.

## Scope
- Session API
- Sign-in page

## Not included
- Social sign-in

## Depends on
- none

## Tasks
- [x] T1 Session API, owner api, files api/session/, check: the session tests pass
- [ ] T2 Sign-in page, owner ui, files web/signin/, depends on T1, check: the page tests pass

## Accepted when
- A wrong password is refused and a right one opens the board

## Risks
- Session length is not decided yet

## Agents
| Agent | Task | Model | Started | Status | Working on |
|---|---|---|---|---|---|
| api | T1 | haiku | 14:02 | done | |
| ui | T2 | haiku | 14:20 | in progress | form errors |

## Evidence
- T1: 14 tests passed, run by the main orchestrator at 14:18
```
