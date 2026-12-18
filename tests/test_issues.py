"""Backlog to GitHub and reading approved issues (docs/design/contributor-team.md sections 3 and 4)."""

import copy
import json
import re
import sys
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path[:0] = [str(TESTS), str(TESTS.parent / "plugin/skills/orchestrate/scripts")]
import orch  # noqa: E402
import test_orch as T  # noqa: E402

ME = "maintainer"
MARK = "<!-- agent-orchestrator:backlog id={} -->"
ITEM = "fix the parser"


class Gh(T.V2Base):
    """A fake GitHub: labels, issues (REST) and the GraphQL answers. Every call goes through run_gh."""

    def setUp(self):
        super().setUp()
        self.labels = [{"name": "bug"}, {"name": "agent-ok"}]
        self.issues = []  # REST issues, newest first like GitHub
        self.posts = []
        self.fail_post_at = None
        self.fail_page = None
        self.fake.gh_on("api user", ME + "\n")
        self.fake.gh_on("repos/o/r/labels", lambda a, i: json.dumps(self.page(self.labels, a)))
        self.fake.gh_on("repos/o/r/issues?", lambda a, i: json.dumps(self.page(self.issues, a)))
        self.fake.gh_on("--method POST", self.post)

    def page(self, rows, args):
        n = int(re.search(r"&page=(\d+)", args[1]).group(1))
        if self.fail_page == n:
            raise orch.OrchError("gh api: HTTP 500")
        return rows[(n - 1) * 100 : n * 100]

    def post(self, args, stdin):
        if self.fail_post_at == len(self.posts):
            raise orch.OrchError("gh api: boom")
        data = json.loads(stdin)
        self.posts.append(data)
        n = 100 + len(self.posts)
        self.issues.insert(0, {"number": n, "body": data["body"], "user": {"login": ME}})
        return json.dumps({"number": n})

    def add(self, text=ITEM, *extra):
        self.assertEqual(self.cli("backlog", "add", text, *extra)[0], 0)

    def writes(self):
        return [c for c, _ in self.fake.gh_calls if "--method" in c or "--input" in c]

    def publish(self, *args, rc=0):
        code, out, err = self.cli("backlog", "publish", *args)
        self.assertEqual(code, rc, err)
        return out, err


class BacklogPublish(Gh):
    def test_add_keeps_strings_and_stores_details(self):
        self.add(ITEM, "--context", "ctx", "--acceptance", "a1", "a2", "--start", "orch.py", "--label", "bug")
        run = self.run_json()
        self.assertEqual(run["backlog"], [ITEM])
        iid = orch.backlog_id(ITEM)
        self.assertEqual(len(iid), 12)
        self.assertEqual(run["backlog_meta"][iid]["acceptance"], ["a1", "a2"])
        self.assertIn(f"- {ITEM}\n", self.cli("backlog", "list")[1])

    def test_without_yes_nothing_changes_and_it_prints_the_issue(self):
        self.add(
            ITEM,
            "--context",
            "why",
            "--acceptance",
            "works",
            "--start",
            "see orch.py",
            "--label",
            "bug",
            "--label",
            "nope",
            "--label",
            "agent-ok",
        )
        before = self.run_json()
        out, _ = self.publish()
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.run_json(), before)
        iid = orch.backlog_id(ITEM)
        for want in (
            f"id: {iid}",
            f"title: {ITEM}",
            "labels: bug\n",
            "## Context\nwhy",
            "- works",
            "see orch.py",
            MARK.format(iid),
            "nope",
        ):
            self.assertIn(want, out)
        self.assertNotIn("labels: bug, agent-ok", out)

    def test_yes_creates_through_stdin_with_known_labels_only(self):
        evil = '$(touch /tmp/x); `id` "quoted" & more'
        self.add(evil, "--label", "bug", "--label", "agent-ok", "--label", "nope")
        self.publish("--yes")
        (post,) = self.posts
        self.assertEqual(post["labels"], ["bug"])
        self.assertEqual(post["title"], evil)
        self.assertTrue(post["body"].endswith(MARK.format(orch.backlog_id(evil))))
        self.assertFalse(any(evil in " ".join(c) for c, _ in self.fake.gh_calls))
        self.assertEqual(self.run_json()["backlog_meta"][orch.backlog_id(evil)]["issue"], 101)
        self.assertEqual(self.run_json()["backlog"], [evil])
        self.assertIn("(#101)", self.cli("backlog", "list")[1])

    def test_publishing_twice_creates_nothing_new(self):
        self.add()
        self.publish("--yes")
        self.publish("--yes")
        self.assertEqual(len(self.posts), 1)

    def test_a_lost_number_is_found_again_by_the_hidden_id_in_closed_issues_on_a_later_page(self):
        self.add()
        iid = orch.backlog_id(ITEM)
        filler = [{"number": 1000 + i, "body": "x", "user": {"login": "z"}, "state": "closed"} for i in range(150)]
        mine = {"number": 7, "body": "text\n\n" + MARK.format(iid), "user": {"login": ME}, "state": "closed"}
        self.issues = filler + [mine]
        self.publish("--yes")
        self.assertEqual(self.posts, [])
        self.assertEqual(self.run_json()["backlog_meta"][iid]["issue"], 7)
        pages = [c[1] for c, _ in self.fake.gh_calls if "issues?state=all" in " ".join(c)]
        self.assertTrue(any("page=2" in p for p in pages))

    def test_a_strangers_copy_of_the_hidden_id_or_a_pull_request_does_not_count(self):
        self.add()
        mark = MARK.format(orch.backlog_id(ITEM))
        self.issues = [
            {"number": 5, "body": mark, "user": {"login": "stranger"}},
            {"number": 6, "body": mark, "user": {"login": ME}, "pull_request": {}},
            {"number": 8, "body": "see " + mark + " inline", "user": {"login": ME}},
        ]
        self.publish("--yes")
        self.assertEqual(len(self.posts), 1)

    def test_a_failed_or_cut_short_read_creates_nothing(self):
        self.add()
        self.issues = [{"number": i, "body": "x", "user": {"login": "z"}} for i in range(1, 150)]
        self.fail_page = 2
        code, _, err = self.cli("backlog", "publish", "--yes")
        self.assertEqual(code, 1)
        self.assertIn("HTTP 500", err)
        self.assertEqual(self.posts, [])
        self.fail_page = None
        self.fake.gh_on("repos/o/r/issues?", "not json")
        self.assertEqual(self.cli("backlog", "publish", "--yes")[0], 1)
        self.assertEqual(self.posts, [])

    def test_the_number_is_saved_after_each_creation(self):
        self.add("first item")
        self.add("second item")
        self.fail_post_at = 1
        self.assertEqual(self.cli("backlog", "publish", "--yes")[0], 1)
        meta = self.run_json()["backlog_meta"]
        self.assertEqual(meta[orch.backlog_id("first item")]["issue"], 101)
        self.assertNotIn("issue", meta.get(orch.backlog_id("second item"), {}))
        self.fail_post_at = None
        self.publish("--yes")
        self.assertEqual(len(self.posts), 2)

    def test_secrets_are_refused_by_field_and_the_rest_go_on(self):
        self.add("mail me at bob@example.com")
        self.add("fine item", "--context", "see " + str(Path.home()) + "/x")
        self.add("token item", "--acceptance", "use ghp_" + "a" * 30)
        self.add("clean item")
        _, err = self.publish("--yes")
        self.assertIn("text holds an email address", err)
        self.assertIn("context holds the home folder path", err)
        self.assertIn("acceptance holds something that looks like a token", err)
        self.assertEqual([p["title"] for p in self.posts], ["clean item"])

    def test_only_and_the_options_are_checked(self):
        self.add("one")
        self.add("two")
        self.publish("--yes", "--only", orch.backlog_id("two"))
        self.assertEqual([p["title"] for p in self.posts], ["two"])
        self.assertEqual(self.cli("backlog", "publish", "--only", "000000000000")[0], 1)
        self.assertEqual(self.cli("backlog", "list", "--yes")[0], 1)
        self.assertEqual(self.cli("backlog", "list", "--context", "x")[0], 1)


class Hook(T.Base):
    def ask(self, cmd, agent=None):
        p = {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(self.proj)}
        if agent:
            p["agent_type"] = agent
        rc, out, err = self.cli("hook", "pretool", stdin=json.dumps(p))
        self.assertEqual(rc, 0, err)
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out.strip() else None

    def test_publish_yes_is_asked_in_the_main_session_and_denied_to_subagents(self):
        for cmd in (
            "python3 /x/orch.py backlog publish --yes",
            "python3 /x/orch.py backlog publish --only abc --yes",
            "python3 /x/orch.py backlog publish --yes --only abc",
            "python3 /x/orch.py backlog publish --only 'a;b' --yes",
            'python3 /x/orch.py backlog publish "--yes"',
            "python3 /x/orch.py 'backlog' publish --y",
            'python3 /x/orch.py backlog publish --ye"s"',
            "python3 /x/orch.py backlog \\\npublish --yes",
            "bash -c 'python3 /x/orch.py backlog publish --yes'",
            "python3 /x/orch.py backlog publish $FLAG",
            "X=1 python3 /x/orch.py backlog   publish\t--yes",
        ):
            self.assertEqual(self.ask(cmd), "ask", cmd)
            self.assertEqual(self.ask(cmd, "orch-demo-api"), "deny", cmd)
        for cmd in ("python3 /x/orch.py backlog publish", "python3 /x/orch.py backlog list --run yes", "ls --yes"):
            self.assertIsNone(self.ask(cmd), cmd)
            self.assertIsNone(self.ask(cmd, "orch-demo-api"), cmd)


class Lm(Gh):
    """`issues list`: GraphQL nodes with a timeline."""

    def node(self, **kw):
        n = {
            "__typename": "Issue", "number": 12, "title": "Crash", "body": "text", "state": "OPEN",
            "lastEditedAt": None, "url": "u", "labels": {"nodes": [{"name": "agent-ok"}]},
            "timelineItems": {"totalCount": 1, "pageInfo": {"hasNextPage": False}, "nodes": [self.ev("Labeled", 10)]},
        }  # fmt: skip
        n.update(kw)
        return n

    def ev(self, kind, sec, label="agent-ok"):
        e = {"__typename": kind + "Event", "createdAt": f"2026-01-01T10:00:{sec:02d}Z"}
        if kind != "RenamedTitle":
            e["label"] = {"name": label}
        return e

    def tl(self, *evs, **kw):
        return {"totalCount": len(evs), "pageInfo": {"hasNextPage": False}, "nodes": list(evs), **kw}

    def serve(self, *nodes, pages=None):
        pages = pages or [list(nodes)]

        def answer(args, _):
            q = " ".join(args)
            after = re.search(r"after=(\S+)", q)
            i = int(after.group(1)) if after else 0
            page = {"nodes": pages[i], "pageInfo": {"hasNextPage": i + 1 < len(pages), "endCursor": str(i + 1)}}
            return json.dumps({"data": {"repository": {"issues": page}}})

        self.fake.gh_on("api graphql", answer)

    def rows(self, *nodes, **kw):
        self.serve(*nodes, **kw)
        code, out, err = self.cli("issues", "list", "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def why(self, **kw):
        (row,) = self.rows(self.node(**kw))
        return row["reason"]

    def test_a_clean_issue_is_ready(self):
        (row,) = self.rows(self.node())
        self.assertEqual((row["number"], row["ready"], row["reason"]), (12, True, "ready"))
        self.assertIn("#12 ready  Crash", self.cli("issues", "list")[1])
        self.assertTrue(all(orch.gh_read_only(c) for c, _ in self.fake.gh_calls if "graphql" in c))

    def test_edits_before_the_label_are_fine_after_it_are_refused(self):
        rename = self.ev("RenamedTitle", 5)
        self.assertEqual(
            self.why(lastEditedAt="2026-01-01T10:00:09Z", timelineItems=self.tl(rename, self.ev("Labeled", 10))),
            "ready",
        )
        self.assertEqual(
            self.why(timelineItems=self.tl(self.ev("Labeled", 10), self.ev("RenamedTitle", 11))),
            "title renamed after the label",
        )
        self.assertEqual(self.why(lastEditedAt="2026-01-01T10:00:11Z"), "body edited after the label")

    def test_equal_timestamps_are_refused(self):
        self.assertEqual(self.why(lastEditedAt="2026-01-01T10:00:10Z"), "body edited after the label")
        self.assertEqual(
            self.why(timelineItems=self.tl(self.ev("Labeled", 10), self.ev("RenamedTitle", 10))),
            "title renamed after the label",
        )
        both = self.tl(self.ev("Unlabeled", 10), self.ev("Labeled", 10))
        self.assertEqual(self.why(timelineItems=both), "label events at the same time")

    def test_the_latest_label_event_counts(self):
        again = self.tl(
            self.ev("Labeled", 1), self.ev("RenamedTitle", 5), self.ev("Unlabeled", 8), self.ev("Labeled", 20)
        )
        self.assertEqual(self.why(lastEditedAt="2026-01-01T10:00:15Z", timelineItems=again), "ready")
        self.assertEqual(
            self.why(lastEditedAt="2026-01-01T10:00:25Z", timelineItems=again), "body edited after the label"
        )
        order = self.tl(
            self.ev("Labeled", 20), self.ev("RenamedTitle", 5), self.ev("Unlabeled", 8), self.ev("Labeled", 1)
        )
        self.assertEqual(self.why(timelineItems=order), "ready")
        self.assertEqual(
            self.why(timelineItems=self.tl(self.ev("Labeled", 1), self.ev("Unlabeled", 8))), "the label was removed"
        )
        other = self.tl(self.ev("Unlabeled", 30, "bug"), self.ev("Labeled", 10))
        self.assertEqual(self.why(timelineItems=other), "ready")

    def test_truncated_timeline_or_labels_gone(self):
        t = self.node()["timelineItems"]
        self.assertEqual(self.why(timelineItems={**t, "pageInfo": {"hasNextPage": True}}), "timeline cut short")
        self.assertEqual(self.why(timelineItems={**t, "totalCount": 150}), "timeline cut short")
        self.assertEqual(self.why(timelineItems={**t, "pageInfo": {}}), "timeline cut short")
        self.assertIn("not on it now", self.why(labels={"nodes": [{"name": "bug"}]}))
        self.assertEqual(self.why(timelineItems=self.tl()), "no record of the label being added")

    def test_missing_or_null_data_is_refused(self):
        for key in ("title", "body", "number", "state", "lastEditedAt", "labels", "timelineItems"):
            n = self.node()
            n.pop(key)
            self.assertNotEqual(orch.issue_refusal(n, "agent-ok"), "", key)
            self.assertNotEqual(
                orch.issue_refusal({**self.node(), key: None}, "agent-ok") if key != "lastEditedAt" else "x", "", key
            )
        bad = copy.deepcopy(self.node())
        bad["timelineItems"]["nodes"] = [
            {"__typename": "LabeledEvent", "createdAt": "yesterday", "label": {"name": "agent-ok"}}
        ]
        self.assertEqual(orch.issue_refusal(bad, "agent-ok"), "unreadable timeline")
        for junk in (None, [], "x", {}, {"__typename": "Issue"}):
            self.assertNotEqual(orch.issue_refusal(junk, "agent-ok"), "")
        (row,) = self.rows(None)
        self.assertFalse(row["ready"])

    def test_closed_and_pull_requests_are_refused(self):
        self.assertEqual(self.why(state="CLOSED"), "not open")
        self.assertEqual(self.why(__typename="PullRequest"), "a pull request, not an issue")
        self.fake.gh_on(
            "api graphql", json.dumps({"data": {"repository": {"issueOrPullRequest": {"__typename": "PullRequest"}}}})
        )
        n, why = orch.issue_fetch("o/r", 9, "agent-ok")
        self.assertEqual(why, "a pull request, not an issue")
        self.fake.gh_on("api graphql", json.dumps({"data": {"repository": {"issueOrPullRequest": None}}}))
        self.assertNotEqual(orch.issue_fetch("o/r", 9, "agent-ok")[1], "")

    def test_a_cut_short_or_failed_list_is_an_error_not_a_partial_list(self):
        self.serve(self.node(), pages=[[self.node()], [self.node(number=13)]])
        self.assertEqual([r["number"] for r in json.loads(self.cli("issues", "list", "--json")[1])], [12, 13])
        for answer in (
            json.dumps({"data": None, "errors": [{"message": "x"}]}),
            json.dumps({"data": {"repository": {"issues": {"nodes": [], "pageInfo": {"hasNextPage": True}}}}}),
            json.dumps({"data": {"repository": {"issues": {"nodes": []}}}}),
            json.dumps({"data": {"repository": None}}),
            "garbage",
        ):
            self.fake.gh_on("api graphql", answer)
            code, out, _ = self.cli("issues", "list", "--json")
            self.assertEqual((code, out), (1, ""), answer)

    def test_the_label_name_comes_from_config_and_titles_are_cleaned(self):
        (self.proj / ".claude/orchestrator").mkdir(parents=True, exist_ok=True)
        (self.proj / ".claude/orchestrator/config.json").write_text(json.dumps({"issues": {"label": "ok-to-fix"}}))
        node = self.node(title="evil\x1b[31m title", labels={"nodes": [{"name": "ok-to-fix"}]})
        node["timelineItems"] = self.tl(self.ev("Labeled", 10, "ok-to-fix"))
        (row,) = self.rows(node)
        self.assertTrue(row["ready"])
        self.assertNotIn("\x1b", row["title"])
        self.assertTrue(any("label=ok-to-fix" in " ".join(c) for c, _ in self.fake.gh_calls))
        self.assertEqual(orch.Ctx(self.proj).cfg["issues"]["max_per_run"], 3)


if __name__ == "__main__":
    unittest.main()
