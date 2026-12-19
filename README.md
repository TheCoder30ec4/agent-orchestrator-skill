<div align="center">

<img src="docs/assets/logo.png" alt="agent-orchestrator logo: one central circle connected to five smaller ones" width="112" height="112">

# agent-orchestrator

**Turn Claude Code into a team of specialized agents, planned and checked for each task.**

[![CI](https://github.com/TheCoder30ec4/agent-orchestrator-skill/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/TheCoder30ec4/agent-orchestrator-skill/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/TheCoder30ec4/agent-orchestrator-skill?style=flat)](https://github.com/TheCoder30ec4/agent-orchestrator-skill/releases)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-3776AB?style=flat)](#requirements)
[![License: MIT](https://img.shields.io/github/license/TheCoder30ec4/agent-orchestrator-skill?style=flat)](LICENSE)
[![Good first issues](https://img.shields.io/github/issues-search/TheCoder30ec4/agent-orchestrator-skill?query=is%3Aopen%20label%3A%22good%20first%20issue%22&label=good%20first%20issues&color=7057ff)](https://github.com/TheCoder30ec4/agent-orchestrator-skill/contribute)
[![GitHub stars](https://img.shields.io/github/stars/TheCoder30ec4/agent-orchestrator-skill?style=social)](https://github.com/TheCoder30ec4/agent-orchestrator-skill/stargazers)

[Install](#install) | [Quick start](#quick-start) | [How it works](#how-it-works) | [Documentation](#documentation) | [Contributing](#contributing)

</div>

You describe a task. Claude sizes the work and designs the **smallest effective team of specialized subagents for that task**. It writes their agent definitions at runtime, plans the work in parallel waves, delegates it, checks every result, and tracks state so a run can resume.

There is no fixed team. A CSV script gets zero or one helper. A full-stack app gets an architect plus API, UI, schema, DevOps and QA agents. A research report gets researchers, a fact-checker and a writer. When no seed role fits, Claude invents a new specialization.

![The live dashboard for one run: deadline, progress, session limit and tokens at the top, then one feature with its orchestrator, its three agents, one of them opened to show its current work, and the feature's plan. The data is invented.](docs/assets/dashboard.png)

*The live dashboard (made from invented data).*

## Which plugin do I install?

The marketplace `agent-orchestrator` has two full plugins that share one engine (`orch.py`). **Install one, not both.** Both register hooks, so you would get every reminder twice.

| | `agent-orchestrator-dev` | `agent-orchestrator-everyday` |
|---|---|---|
| For | Tech users: end-to-end software projects | Non-tech users: decks, HTML pages, documents, research, daily tasks |
| Covers | Git repo, PRs, review, security, gated deploy | Plain-language, deliverable-first teams (typically 1-3 agents). No git |
| Skill | `/agent-orchestrator-dev:orchestrate` | `/agent-orchestrator-everyday:orchestrate` |

There is also `agent-orchestrator-lite`: the same way of working as Markdown instructions only, made for places that do not allow hooks or scripts, such as Anthropic's plugin directory. It has no live dashboard, run state or guards, so nothing is enforced by software. See [plugin-lite](plugin-lite/README.md).

The examples below use the dev plugin. For everyday, replace `agent-orchestrator-dev` with `agent-orchestrator-everyday`.

## Requirements

- Claude Code (last tested on 2.1.332)
- Python 3.8 or newer, available as `python3`
- No pip dependencies
- For the dev plugin's GitHub repo flow only: `git` and `gh` 2.40.0 or newer. See [GitHub flow](docs/github-flow.md).

## Install

**With Claude Code commands (recommended).** The CLI, VS Code and Desktop share the result.

```bash
claude plugin marketplace add TheCoder30ec4/agent-orchestrator-skill
claude plugin install agent-orchestrator-dev@agent-orchestrator        # or agent-orchestrator-everyday@agent-orchestrator
```

Then restart Claude Code, or run `/reload-plugins`.

**With the install script.** It does the same, and it also turns on auto-update.

```bash
git clone https://github.com/TheCoder30ec4/agent-orchestrator-skill ~/agent-orchestrator && cd ~/agent-orchestrator
python3 install.py plugin --variant dev          # default; or --variant everyday
```

Claude Code leaves auto-update off for third-party marketplaces. The script enables it for this one and tells you what it changed in your settings. More options (`--local`, `--no-auto-update`, no-plugin install, claude.ai ZIP) are in [usage](docs/usage.md#install-options-and-auto-update).

To try it without installing, run `claude --plugin-dir ~/agent-orchestrator/plugin`.

## Quick start

1. Restart Claude Code, then run `/model opus`. The manager should use Opus for the whole run. Cheaper models do the work.
2. Describe your project and start the skill:

   ```
   /agent-orchestrator-dev:orchestrate Build a task manager with auth, DB, React UI, Docker and tests
   ```

   You can also press Shift+Tab to switch to Plan Mode and describe the project. A hook then loads the skill for you.
3. Claude sizes the task. Small tasks stay direct. For bigger ones it shows the team and the plan, with each task's due time. **It asks before it spawns any agent.** Your approval of the plan counts as the yes. To skip the question every time, see [authorizing agent spawning](docs/usage.md#authorizing-agent-spawning).
4. Agents run in waves. Each ends with a report, and the orchestrator checks the work before it marks a task done. When the run ends you get a final report.
5. Watch progress in the dashboard. Claude opens it when the run starts, and it refreshes by itself. The file is `.claude/orchestrator/dashboard.html` in your project. It only displays: approvals and questions stay in Claude Code.

To continue an interrupted run, use `/agent-orchestrator-dev:orchestrate resume`.

## How it works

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
   │  5 execute ── orch.py run init → .claude/agents/orch-<run>-*.md (native subagents)
   │        ── per wave: task start → parallel Agent calls → ORCH_REPORT → verify → task done/fail/retry
   │  6 integrate + validate ── tests, e2e, fix tasks routed to the owners
   ▼
Final report  (orch.py status --full → report.md, run close)
```

| Piece | Implemented as |
|---|---|
| **Skill** (`orchestrate`) | Workflow and judgement: sizing, decomposition, team design, validation |
| **Subagents** | Agent files written at runtime to `.claude/agents/`. Each has its own context, tools and model |
| **Hooks** | Plan Mode trigger, resume notice, file ownership and core protection, spawn logging |
| **Script** (`orch.py`) | Deterministic work only: validation, file generation, registry, plan maths, state, reports |

The orchestrator is the main session, not a separate agent. Only the main session can talk to you and approve plans. Agents do not talk to each other. They report to the orchestrator. See [architecture](docs/architecture.md) for the details.

## Approved issues

Optionally, a plan can add a small team that fixes GitHub issues you labelled `agent-ok`, after the planned work, and backlog items can be published as issues. You approve each pull request and merge it yourself. See [usage](docs/usage.md#approved-issues-and-the-contributor-team).

## Features and the hierarchy

For work with several separate deliverables, the plan is split into features, each with a goal, acceptance criteria and its own agents. One feature orchestrator runs and checks each feature, so the main session stays lean.

```
you
└── main orchestrator          the only one that talks to you
    ├── login-lead             feature orchestrator: runs and checks one feature
    │   ├── login-api          agents: one task each
    │   └── login-ui
    └── reports-lead
        └── reports-api
```

Each feature gets a generated plan in `plans/<slug>.md`, plus `plans/INDEX.md`, and a section in the dashboard. If nesting is switched off, the main orchestrator runs the features itself (flat mode). Small work still gets no team. See [usage](docs/usage.md#features-and-feature-orchestrators).

## What stops a run going wrong

- **No false "done".** `task done` runs each task's `verify` commands. It refuses if one fails, if the task was never started, or if the report does not say done.
- **Nothing silently lost.** Concurrent commands queue. A damaged state file recovers from the last good copy.
- **Nothing silently off.** `orch.py doctor` and `status` report hooks that failed or never ran.
- **Never blocked forever.** A task that runs out of retries moves to the backlog, and the wrap-up task still runs.
- **Every run has a deadline, a budget and limits** on agents, parallel work and review rounds.

These are guards, not guarantees. A weak `verify` command still passes weak work, and hooks stop accidents, not a determined agent. Costs and times are estimates.

## Documentation

| Page | What is in it |
|---|---|
| [Usage](docs/usage.md) | Install options and auto-update, the CLI, Plan Mode, authorizing spawns, features, the dashboard, VS Code, Desktop, claude.ai |
| [Configuration](docs/configuration.md) | Global and project config, custom roles, limits and budgets |
| [GitHub flow](docs/github-flow.md) | Repo setup, PR loop, deploy, agent commit identity, Pokemon names, avatars |
| [Architecture](docs/architecture.md) | Agent generation, communication, state, repo layout, extending, testing |
| [Troubleshooting](docs/troubleshooting.md) | Common problems and fixes |
| [CHANGELOG](CHANGELOG.md) | Release history and known limitations. Release notes are also on the [Releases](https://github.com/TheCoder30ec4/agent-orchestrator-skill/releases) page |

## Contributing

Bug reports, ideas and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, the workflow and what to include in an issue. Everyone taking part must follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately through the Security tab, not in a public issue.

## Star the project

If this plugin helps you, a [star on GitHub](https://github.com/TheCoder30ec4/agent-orchestrator-skill) helps other people find it.

## License

[MIT](LICENSE)
