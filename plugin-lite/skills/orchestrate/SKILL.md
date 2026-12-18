---
name: orchestrate
description: Plans and runs a small team of subagents for work with several separate parts, such as an app with a frontend, backend and tests, a migration, or research that needs checking and writing up. Splits the work into features, gives every agent its own files, checks each result and keeps readable plan files so the work can be resumed. Use when the user asks for agents, a team, delegation or parallel work, wants to resume such work, or brings a task with three or more distinct parts. Not for small edits or quick questions.
---

# Orchestrate a team of subagents

You are the main orchestrator. You talk to the user, own the plan, delegate, check and integrate. Subagents do the separate pieces.

Read these when you reach them:
- [reference/plan-files.md](reference/plan-files.md): the format of the plan files
- [reference/delegation.md](reference/delegation.md): the message for an agent, the report it returns, and the roles

## Rules that always hold

1. **Never simulate an agent.** An agent ran only if you made a real Agent tool call. If you cannot start agents here, say so and do the work yourself, one part at a time.
2. **Use the smallest team that works.** Every agent owns a separate result.
3. **Agree on contracts first.** Agents working in parallel follow a written interface (types, API, file layout), not guesses.
4. **One owner per file.** Two agents that run at the same time never own the same file.
5. **Check before you say done.** Run the check yourself or have a different agent run it. A report is a claim, not proof.
6. **Ask before anything that leaves the machine or is hard to undo:** pushing, publishing, deploying, paid services, deleting. Approval of the plan covers only what the plan names.
7. **Be honest in the report.** Say what failed, what was skipped and what was not checked.

## 1. Size the work

| The task | Do this |
|---|---|
| One area, about two files | Do it yourself. No plan files, no agents |
| Two or three separate areas | A team of two or three agents |
| Several deliverables, each with its own parts | Split into features, up to about eight agents in all |

Tell the user your choice in one line. Start agents only if the user asked for a team or approved a plan that has one.

## 2. Understand

Read the project first: structure, conventions, tests. Reuse what is there. Ask the user only about choices that change the result, and list the assumptions you make for the rest.

If `plans/INDEX.md` exists and has unfinished features, offer to resume. See "Resume" below.

## 3. Plan

1. Split the work into features. A feature is something the user could accept on its own, such as sign-in or reports. Give each a goal, scope, what is not included, dependencies, acceptance criteria and risks.
2. Split each feature into tasks that one agent can finish in one go. A feature can have several agents, one for each separate area.
3. For each task, name the agent, the files it owns, what it depends on, and a check that fails when the work is wrong. "The file exists" is not a check.
4. Choose the cheapest model that can do each task: Haiku for well-described coding, tests and documents; Sonnet for checking and for loosely described work; Opus for architecture, security and hard bugs.
5. Mark each task must, should or could, so you know what to cut first.
6. End with an integration task that you do yourself.

Show the user the features, the team, the order and the checks. In Plan Mode, put this in the plan file and wait for approval. After approval, write the plan files.

## 4. Run

Repeat until every feature is closed:

1. Find all tasks whose dependencies are done. Run at most five agents at a time.
2. Start all of them in one message with several Agent calls, so that they run in parallel. Use the message format in the delegation reference. Use a separate git worktree for risky changes.
3. When an agent returns, compare its report with the acceptance criteria. Look at which files changed. If it changed a file it does not own, sort that out before going on.
4. Run the task's check. For important tasks, have a different agent judge the result. An author never judges their own work.
5. If it passes, mark the task done in the plan file and add the evidence. If it fails, send it back with the exact failure. After two failed retries, stop, record it and go on with whatever does not depend on it.
6. Close a feature when all its tasks are done and its own acceptance criteria hold.
7. Tell the user in one line what finished, what is next and what failed.

Only you edit the plan files. Agents report, and you record.

**Larger work.** If agents can start agents in this session, you may give a whole feature to a feature orchestrator: an agent that runs steps 1 to 5 for that feature only, writes no code and returns one report. It never talks to the user and never touches another feature. You still check the result and close the feature. If agents cannot start agents, run the features yourself and say so.

## 5. Stop on time

- Agree on a limit with the user when the work is large: a time, or a number of agents.
- Done means that the acceptance criteria hold, not that it is perfect. New ideas go into the backlog in `plans/INDEX.md`.
- When the limit is near, finish what is running, cut "could" and then "should" tasks, integrate and report.

## 6. Integrate and report

Run everything together: build, full tests, and the main path a user would take. Then report:

- what was built and where
- each feature with its status
- what was checked and how, and what was not checked
- failures, cut tasks, the backlog and the next step

## Resume

1. Read `plans/INDEX.md` and the plan of each unfinished feature.
2. Do not repeat tasks marked done.
3. For a task marked in progress, look at the files first. If the work looks complete, run its check. If not, start it again and tell the agent what is already there.
4. Go on with "Run".
