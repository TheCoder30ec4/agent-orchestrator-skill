#!/usr/bin/env python3
"""Build a dashboard from invented data, to work on its design without running agents.

python3 scripts/demo_dashboard.py [--out DIR] [--open]
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

ORCH = Path(__file__).resolve().parent.parent / "plugin" / "skills" / "orchestrate" / "scripts" / "orch.py"
AGENTS = [
    {"name": "schema", "extends": "architect", "owns": ["contracts/**"]},
    {"name": "api", "extends": "backend", "owns": ["api/**"]},
    {"name": "ui", "extends": "frontend", "owns": ["web/**"]},
    {"name": "guide", "extends": "docs", "owns": ["docs/**"]},
]
OK = [f'"{sys.executable}" -c "pass"']
FEATURES = [
    {
        "slug": "board",
        "title": "Task board",
        "goal": "People can add, move and finish tasks on one board.",
        "scope": ["Task API", "Board view with three columns"],
        "non_goals": ["Sign-in", "Sharing a board"],
        "acceptance": ["A task moved on the board is still there after a reload"],
        "verify": OK,
        "risks": ["Two people may move the same task at once"],
    },
    {
        "slug": "guide",
        "title": "User guide",
        "goal": "A new user can set up a board without help.",
        "scope": ["Setup", "First board"],
        "non_goals": ["API reference"],
        "depends_on": ["board"],
        "acceptance": ["Every step was followed once on a clean machine"],
        "risks": ["Screens may still change"],
    },
]
TASKS = [
    {"id": "T1", "title": "Define the task schema", "agent": "schema", "size": "S", "feature": "board"},
    {
        "id": "T2",
        "title": "Build the task API",
        "agent": "api",
        "depends_on": ["T1"],
        "size": "M",
        "verify": OK,
        "feature": "board",
    },
    {
        "id": "T3",
        "title": "Build the board view",
        "agent": "ui",
        "depends_on": ["T1"],
        "size": "M",
        "verify": OK,
        "feature": "board",
    },
    {
        "id": "T4",
        "title": "Write the user guide",
        "agent": "guide",
        "depends_on": ["T2", "T3"],
        "size": "S",
        "feature": "guide",
    },
    {"id": "T5", "title": "Integrate and test", "agent": "orchestrator", "depends_on": ["T4"], "size": "S"},
]
REPORT = {"status": "done", "task": "T1", "completed": ["schema"], "files_changed": ["contracts/task.json"]}
TOKENS = {"schema": 61_000, "api": 184_000, "ui": 142_000, "board-lead": 48_000}


def transcript(path, tokens, first=""):
    """A minimal Claude Code transcript: enough for token counting."""
    usage = {"input_tokens": tokens // 20, "output_tokens": tokens // 10, "cache_read_input_tokens": tokens * 17 // 20}
    stamp = time.strftime("%Y-%m-%dT%H:%M:%S.999Z", time.gmtime(time.time() + 1))
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [{"prompt": first}, {"timestamp": stamp, "message": {"id": path.stem, "usage": usage}}]
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


def build(out):
    project, home = out / "project", out / "home"
    project.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "CLAUDE_CONFIG_DIR": str(home), "CLAUDE_PROJECT_DIR": str(project), "ORCH_NO_USAGE": "1"}

    def orch(*args, stdin=""):
        cmd = [sys.executable, str(ORCH), "--project", str(project), *args]
        r = subprocess.run(cmd, input=stdin, env=env, capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"{' '.join(args)} failed:\n{r.stdout}{r.stderr}")

    (home / "orchestrator").mkdir(parents=True, exist_ok=True)
    limits = {
        "ts": time.time(),
        "five_hour": {"used_percentage": 38, "resets_at": time.time() + 3 * 3600},
        "seven_day": {"used_percentage": 21},
    }
    (home / "orchestrator" / "limits.json").write_text(json.dumps(limits))
    tasks = [{**t, "acceptance": ["its checks pass"]} for t in TASKS]
    plan = {"title": "Task board app", "team": {"agents": AGENTS}, "features": FEATURES, "tasks": tasks}
    orch("run", "init", "--from-plan", "-", "--id", "demo", stdin=json.dumps(plan))
    main = out / "session.jsonl"
    transcript(main, 230_000)
    for name, tokens in TOKENS.items():
        transcript(out / "session" / "subagents" / f"agent-{name}.jsonl", tokens, f"orch-demo-{name}")

    def hook(event, **payload):
        orch("hook", event, stdin=json.dumps({"transcript_path": str(main), "cwd": str(project), **payload}))

    def start(task, agent, path):
        orch("task", "start", task)
        hook("subagent", hook_event_name="SubagentStart", agent_id=agent, agent_type=f"orch-demo-{agent}")
        target = {"file_path": str(project / path)}
        hook("pretool", agent_type=f"orch-demo-{agent}", tool_name="Edit", tool_input=target)

    def update(name, now, *steps, done=()):
        if steps:
            orch("feature", "update", name, "--add", *steps)
        orch("feature", "update", name, "--now", now, *(["--check", *map(str, done)] if done else []))

    orch("feature", "start", "board")
    start("T1", "schema", "contracts/task.json")
    orch("task", "done", "T1", "--report", "-", stdin=json.dumps(REPORT))
    start("T2", "api", "api/routes.py")
    start("T3", "ui", "web/board.tsx")
    update("T2", "Writing tests for moving a task", "Create the table", "Add the routes", "Test them", done=(1, 2))
    update("T3", "Building the drag handle", "Draw three columns", "Move a task by drag and keyboard", done=(1,))
    update("board", "Waiting for the API and the board view, then checking both")
    orch("backlog", "add", "Add keyboard shortcuts to the board")
    orch("usage")  # count the tokens now instead of showing the cached empty count
    orch("dashboard")
    return project / ".claude" / "orchestrator" / "dashboard.html"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", help="an empty or new folder (default: a temporary one)")
    ap.add_argument("--open", action="store_true", help="open the page in the browser")
    a = ap.parse_args()
    out = Path(a.out or tempfile.mkdtemp(prefix="orch-demo-")).resolve()
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} is not empty")
    page = build(out)
    print(page)
    if a.open:
        webbrowser.open(page.as_uri())


if __name__ == "__main__":
    main()
