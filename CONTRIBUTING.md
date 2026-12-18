# Contributing and issue guidelines

Thanks for helping improve agent-orchestrator. Everyone taking part must follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Contents

- [Development setup](#development-setup)
- [How the repo is laid out](#how-the-repo-is-laid-out)
- [Finding something to work on](#finding-something-to-work-on)
- [Before opening an issue](#before-opening-an-issue)
- [Which issue type](#which-issue-type)
- [Branches and pull requests](#branches-and-pull-requests)
- [Commit style](#commit-style)
- [Running tests](#running-tests)
- [Transcript samples](#transcript-samples)
- [Working on the dashboard](#working-on-the-dashboard)
- [Releasing (maintainers)](#releasing-maintainers)

## Development setup

You need Python 3.8 or newer and `git`. For `make check` you also need [uv](https://docs.astral.sh/uv/), because ruff runs through `uvx`. Without uv, `make` uses the `ruff` you have installed. The Makefile pins the ruff version (see `RUFF_VERSION` in `Makefile`). The plugin itself has no dependencies.

```bash
git clone https://github.com/<your-username>/agent-orchestrator-skill
cd agent-orchestrator-skill
git config blame.ignoreRevsFile .git-blame-ignore-revs   # hides the formatting commit from git blame
make check                                               # the same checks CI runs
```

`make help` lists all commands:

| Command | What it does |
|---|---|
| `make lint` | report code problems |
| `make format` | fix formatting and import order |
| `make format-check` | report files that `make format` would change |
| `make test` | run the unit tests, one process per file |
| `make build` | regenerate `plugin-everyday/` |
| `make build-check` | fail if `plugin-everyday/` is out of date |
| `make check` | lint, format-check, build-check and test |

To try your checkout in Claude Code without installing it:

```bash
claude --plugin-dir "$PWD/plugin"             # the dev plugin
claude --plugin-dir "$PWD/plugin-everyday"    # the everyday plugin
```

## How the repo is laid out

- `plugin/` is the source tree and the dev release (`agent-orchestrator-dev`). Edit it here.
- `plugin/skills/orchestrate/scripts/orch.py` is the one CLI. It uses the standard library only.
- `plugin/skills/orchestrate/SKILL.md` is the workflow. `plugin/hooks/hooks.json` registers the hooks.
- `variants/everyday/` is the overlay for the everyday release.
- `plugin-lite/` is written by hand and has its own version. Anthropic's plugin directory refuses hooks, scripts and commands from authors without Verified status, so it may hold only Markdown, its manifest, the license and the icon. `tests/test_directory_edition.py` checks this.
- `plugin-everyday/` is **generated** from `plugin/` and `variants/`. Never edit it by hand. Run `make build` and commit the result.
- `install.py` installs the plugin. `scripts/` has the build script and dashboard tools.
- `tests/` has the unit tests. `tests/e2e/` has live tests that cost tokens.
- `docs/` has the documentation. `docs/design/` has maintainer design notes.

The [architecture page](docs/architecture.md#layout) has the full tree.

## Finding something to work on

Look at the [issues](https://github.com/TheCoder30ec4/agent-orchestrator-skill/issues) labeled `good first issue` for small, clear tasks. Issues labeled `help wanted` are ones the maintainers would like help with. Comment on the issue before you start, so two people do not do the same work. If you have a new idea, open a feature request first and wait for a reply before you write a lot of code.

## Before opening an issue
1. **Search existing issues**, including closed ones.
2. **Update** to the latest release and re-check.
3. **Collect diagnostics:**
   - `python3 <plugin>/skills/orchestrate/scripts/orch.py env` (capability table)
   - `claude --version`
   - for a failed run: `orch.py status --full` (writes `.claude/orchestrator/runs/<id>/report.md`)
   - for hook problems: start Claude with `ORCH_HOOK_LOG=/tmp/orch-hooks.jsonl` and attach the relevant lines
4. **Remove anything private** before pasting: API keys, tokens, file paths with your name, customer data. Transcripts and hook logs can contain prompt text and file contents.

## Which issue type
| You have | Use |
|---|---|
| Something broken or behaving differently from the docs | **Bug report** |
| An idea for new behaviour, roles, hooks or commands | **Feature request** |
| A question about usage or setup | Read [troubleshooting](docs/troubleshooting.md) first. If it does not help, open a **Bug report** with your `orch.py env` output |
| A security problem, e.g. a hook bypass or permission escalation | **Do not open a public issue.** Use GitHub's private vulnerability reporting (Security tab > Report a vulnerability). |

A good bug report has:
- one problem per issue;
- exact steps to reproduce;
- expected vs. actual behaviour;
- your surface: CLI, VS Code, Desktop or claude.ai;
- your install method: plugin, skill or ZIP.

Please don't report model judgement as a bug unless it contradicts the skill's rules. For example, Claude choosing direct mode for a task you think needs a team is judgement, not a bug. If it does contradict a rule, quote the rule.

## Branches and pull requests

1. Fork the repo on GitHub and clone your fork.
2. Create a branch from `main`. Use a short name with a prefix, for example `fix/hook-exit-code`, `feat/dashboard-filter` or `docs/install-steps`.
3. Make your change. Keep it small and focused, and do one thing per pull request.
4. Run `make check`. It must pass.
5. Push your branch to your fork and open a pull request against `main`. Fill in the template and link the issue.

Before you ask for review:

- Use the standard library only: no new dependencies for `orch.py` or `install.py`.
- Add or adjust a test for any logic change (see [Running tests](#running-tests)).
- Run `claude plugin validate plugin` and `claude plugin validate plugin-everyday`.
- If you touched `plugin/` or `variants/`, run `make build` and commit the regenerated `plugin-everyday/`.
- Keep `SKILL.md` under 500 lines and hooks fail-open (exit 0 on internal errors).
- Update `CHANGELOG.md` under **[Unreleased]**.
- Do not include secrets, tokens or private data in code, tests or screenshots.
- Live E2E runs (`tests/e2e/run_e2e.py`) cost real tokens. Run them only for changes to the skill workflow or hooks, and include the results.

CI runs the same checks as `make check`, on Python 3.8 and 3.14. Fix any failure before review.

## Commit style

Use [conventional commits](https://www.conventionalcommits.org/): a type, a colon, then a short message in the imperative mood.

```
fix: accept free text after an option on Python 3.8 to 3.11
feat: show the deadline on the dashboard
docs: explain the install steps
```

Common types are `fix`, `feat`, `docs`, `test`, `refactor`, `style`, `chore` and `ci`. Keep each commit small and focused. Explain why in the body if it is not obvious.

## Running tests

The tests use `unittest` from the standard library. Run all of them with `make test`.

```bash
python3 -m unittest tests/test_dashboard.py                                                          # one test file
python3 -m unittest tests.test_dashboard.DashboardTests.test_text_from_agents_is_escaped             # one test
```

Add tests next to the code they cover. Logic in `orch.py` and the hooks goes in `tests/test_orch.py`, or in the closest `tests/test_*.py` file for the dashboard, limits, reliability and variants. `tests/test_docs.py` checks that links, heading anchors and `make` targets in the docs exist, so run `make test` after you edit any `.md` file. The test tiers are described in [architecture](docs/architecture.md#testing).

## Transcript samples

Token counts and the safety check for fallback agents read Claude Code's transcript files. That format is not documented and can change. `tests/fixtures/transcripts/` holds short, invented samples in the same shape: a main session file, a subagent file, and a file with a renamed usage field. `tests/test_dashboard.py` (`SampleTranscriptTests`) runs the counting on them, so a format change fails `make test`.

To record a new sample:

1. Copy the lines you need from a real transcript, a session `.jsonl` and its `<session>/subagents/agent-*.jsonl`, into a scratch folder outside the repo. Keep only a few lines per file.
2. Replace all personal content. Keep the shape: the field names, the `usage` objects, the `message.id` and `timestamp` fields, and the `<agent-definition name="...">` tag.
   - prompts, replies, tool inputs and outputs: `PLACEHOLDER_...` text
   - paths, `cwd`, project names, user names, host names: `/PLACEHOLDER/project`
   - session, agent and tool ids: made-up values such as `00000000-0000-4000-8000-...`
   - numbers may be real; they are not personal, but use small values
3. Check that nothing personal is left. `tests/test_dashboard.py` fails on `/Users/` or `/home/` in a sample. Search the copy for your name, your company, email addresses and tokens too.
4. Put the file under `tests/fixtures/transcripts/` and add a test that states the totals you expect by hand.

Never commit a real transcript as it is. It contains your prompts, paths and file contents.

## Working on the dashboard

To change the dashboard, you do not need to run agents. `scripts/demo_dashboard.py` builds the page from invented data:

```bash
python3 scripts/demo_dashboard.py --open
```

Use `--out DIR` to choose where the files go. If you change how the dashboard looks, update `docs/assets/dashboard.png` too.

## Releasing (maintainers)

Edit `plugin/` (shared engine + dev release) or `variants/everyday/` (everyday overlay). Never edit `plugin-everyday/` by hand: it is generated.

1. Run `make build` to regenerate `plugin-everyday/`, then `make check` (must pass, and this includes the `build-check` step).
2. Bump `version` in `plugin/.claude-plugin/plugin.json`, `variants/everyday/.claude-plugin/plugin.json` and `VERSION` in `orch.py`, all to the same value. Set it only in `plugin.json`, not in `marketplace.json`. Auto-update detects releases by this `version`, so every release must bump it.
3. Move the **[Unreleased]** entries into a new version section in `CHANGELOG.md`.
4. Push, then tag `vX.Y.Z` and publish a GitHub release using that version's changelog section as the release notes.
