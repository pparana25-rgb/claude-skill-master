"""Tests for plugins/skill-master/scripts/skillmaster.py (stdlib unittest).

Run from the repo root:  python3 -m unittest discover -s tests -v
"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "skill-master" / "scripts" / "skillmaster.py"
spec = importlib.util.spec_from_file_location("skillmaster", SCRIPT)
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)


def w(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")


def wj(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def skill(desc, name=None, extra=""):
    head = "---\n" + ("name: %s\n" % name if name else "") + "description: %s\n" % desc + extra + "---\n"
    return head + "# Title\n\nBody text.\n"


class Fixture:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "claude"
        self.project = base / "project"
        self.state = base / "state"
        acct = self.home / "plugins" / "synced" / "acct"
        wj(acct / "manifest.json", {"plugins": [
            {"name": "p1", "updatedAt": "2026-10-01T00:00:00Z", "description": "catalog alpha"},
            {"name": "p2", "updatedAt": "2026-09-01T00:00:00Z"},
            {"name": "p3", "updatedAt": "2026-09-01T00:00:00Z"},
        ]})
        wj(acct / "p1.meta.json", {"marketplace_name": "mkt"})
        p1 = acct / "p1"
        wj(p1 / ".claude-plugin" / "plugin.json",
           {"name": "alpha", "version": "1.2.3", "skills": ["./extra"], "commands": ["./commands/run.md"]})
        w(p1 / "skills" / "tdd" / "SKILL.md", skill(
            "Use when writing tests first: red green refactor test driven development loop", name="test-driven"))
        w(p1 / "skills" / "review" / "SKILL.md", """
            ---
            name: review
            description: >
              Review a pull request for correctness,
              security and style issues.
            when_to_use: before merging a branch
            ---
            # Review
            """)
        w(p1 / "extra" / "deploy" / "SKILL.md", skill("Deploy containers with docker compose to staging"))
        w(p1 / "commands" / "run.md", "---\ndescription: Run the alpha pipeline\n---\nDo it.\n")
        w(p1 / "commands" / "_partial.md", "shared partial, not a command\n")
        w(p1 / "agents" / "reviewer.md", "---\nname: Reviewer\ndescription: Code review agent\ntools:\n- Read\n- Grep\n---\nYou review.\n")
        wj(p1 / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}})
        wj(p1 / ".mcp.json", {"mcpServers": {"docs": {"type": "http", "url": "https://example.invalid/mcp"}}})
        p2 = acct / "p2"
        wj(p2 / ".claude-plugin" / "plugin.json", {"name": "beta"})
        w(p2 / "skills" / "legacy" / "SKILL.md", skill(
            "Old helper", extra="",
        ).replace("Body text.", "Calls claude-3-5-sonnet-20241022 via ${CLAUDE_PLUGIN_ROOT}/scripts/nope.py and [ref](refs/missing.md)"))
        p3 = acct / "p3"
        wj(p3 / ".claude-plugin" / "plugin.json", {"name": "gamma"})
        w(p3 / "skills" / "testing" / "SKILL.md", skill(
            "Use when writing tests first: test driven development with red green refactor"))
        sk = self.home / "skills" / "synced" / "acct"
        wj(sk / "manifest.json", {"skills": [{"skillId": "pptx", "name": "pptx", "source": "anthropic-example",
                                              "updatedAt": "2026-09-30T00:00:00Z"}]})
        w(sk / "pptx" / "SKILL.md", skill("Create PowerPoint presentation decks"))
        w(self.home / "skills" / "mine" / "SKILL.md", skill("My personal note taking helper"))
        wj(self.project / ".claude" / "settings.json", {"enabledPlugins": {"beta@synced": False}})
        w(self.project / ".claude" / "skills" / "projskill" / "SKILL.md", skill("Project specific release checklist"))

    def transcripts(self, events, name="s1.jsonl", sub=None):
        d = self.home / "projects" / "-project"
        path = (d / sub / "subagents" / name) if sub else (d / name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            for e in events:
                fh.write(json.dumps(e) + "\n")
        return path

    def ctx(self):
        return sm.Ctx(self.home, self.project, self.state)

    def run(self, *argv, stdin=None):
        args = ["--claude-home", str(self.home), "--project", str(self.project), "--state-dir", str(self.state)] + list(argv)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            if stdin is not None:
                with mock.patch.object(sys, "stdin", io.StringIO(stdin)):
                    code = sm.main(args)
            else:
                code = sm.main(args)
        return code, out.getvalue()

    def cleanup(self):
        self.tmp.cleanup()


def tool_use(name, inp, ts="2026-12-01T10:00:00.123Z", session="s1", sidechain=False):
    return {"type": "assistant", "timestamp": ts, "sessionId": session, "cwd": "/x/project", "isSidechain": sidechain,
            "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}


def user_cmd(cmd, ts="2026-12-01T09:00:00Z", session="s1"):
    return {"type": "user", "timestamp": ts, "sessionId": session, "cwd": "/x/project",
            "message": {"role": "user", "content": "<command-message>%s</command-message>\n<command-name>/%s</command-name>" % (cmd, cmd)}}


class FrontmatterTests(unittest.TestCase):
    def parse(self, text):
        return sm.parse_frontmatter(textwrap.dedent(text).lstrip("\n"))[0]

    def test_plain_quoted_and_escapes(self):
        fm = self.parse('---\nname: x\ndescription: "Line one\\nline \\"two\\""\nflag: true\n---\nbody')
        self.assertEqual(fm["name"], "x")
        self.assertEqual(fm["description"], 'Line one\nline "two"')
        self.assertIs(fm["flag"], True)

    def test_colon_in_plain_value_and_comment(self):
        fm = self.parse("---\ndescription: Use when: things happen # trailing comment\n---\n")
        self.assertEqual(fm["description"], "Use when: things happen")

    def test_folded_literal_and_multiline_plain(self):
        fm = self.parse("""
            ---
            a: >-
              folded one
              two

              para
            b: |
              keep
                indent
            c: plain start
              continues here
            ---
            """)
        self.assertEqual(fm["a"], "folded one two\npara")
        self.assertEqual(fm["b"], "keep\n  indent")
        self.assertEqual(fm["c"], "plain start continues here")

    def test_lists_and_nested(self):
        fm = self.parse("---\ntools:\n- Read\n- Grep\nskills: [a, 'b c']\nmeta:\n  k: v\n---\n")
        self.assertEqual(fm["tools"], ["Read", "Grep"])
        self.assertEqual(fm["skills"], ["a", "b c"])
        self.assertEqual(fm["meta"], {"k": "v"})

    def test_single_quotes_crlf_bom_and_no_frontmatter(self):
        fm, body = sm.parse_frontmatter("﻿---\r\nname: 'it''s'\r\n---\r\nbody\r\n")
        self.assertEqual(fm["name"], "it's")
        self.assertTrue(body.startswith("body"))
        self.assertEqual(sm.parse_frontmatter("# just markdown")[0], {})


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.inv = sm.build_inventory(self.fx.ctx())
        self.by_id = {i["id"]: i for i in self.inv["items"]}

    def tearDown(self):
        self.fx.cleanup()

    def test_ids_aliases_kinds(self):
        self.assertIn("alpha:tdd", self.by_id)
        self.assertEqual(self.by_id["alpha:tdd"]["aliases"], ["alpha:test-driven"])
        self.assertIn("alpha:deploy", self.by_id, "custom skills path is scanned")
        self.assertEqual(self.by_id["alpha:run"]["kind"], "command")
        self.assertNotIn("alpha:_partial", self.by_id, "underscore partials are not commands")
        self.assertEqual(self.by_id["alpha:Reviewer"]["kind"], "agent")
        self.assertEqual(self.by_id["alpha:Reviewer"]["aliases"], ["alpha:reviewer"])
        self.assertEqual(self.by_id["alpha:review"]["description"], "Review a pull request for correctness, security and style issues.")
        self.assertEqual(self.by_id["alpha:review"]["when_to_use"], "before merging a branch")

    def test_standalone_and_namespaces(self):
        self.assertEqual(self.by_id["anthropic-skills:pptx"]["origin"], "claude.ai")
        self.assertEqual(self.by_id["mine"]["origin"], "user")
        self.assertEqual(self.by_id["projskill"]["origin"], "project")

    def test_plugin_metadata_hooks_mcp_and_enabled(self):
        ps = {p["name"]: p for p in self.inv["plugins"]}
        a = ps["alpha"]
        self.assertEqual(a["key"], "alpha@synced")
        self.assertEqual(a["version"], "1.2.3")
        self.assertEqual(a["updated_at"], "2026-10-01T00:00:00Z")
        self.assertEqual(a["marketplace"], "mkt")
        self.assertEqual([h["event"] for h in a["hooks"]], ["SessionStart"])
        self.assertEqual(a["mcp_servers"][0]["target"], "https://example.invalid/mcp")
        self.assertTrue(a["enabled"])
        self.assertFalse(ps["beta"]["enabled"], "project settings disable beta@synced")
        self.assertGreater(a["listing_tokens"], 0)

    def test_issues(self):
        issues = " ".join(self.by_id["beta:legacy"]["issues"])
        self.assertIn("legacy-model-ids: claude-3-5-sonnet-20241022", issues)
        self.assertIn("scripts/nope.py", issues)
        self.assertIn("refs/missing.md", issues)
        self.assertEqual(self.by_id["alpha:tdd"]["issues"], [])

    def test_sync_off_disables_synced(self):
        wj(self.fx.home / "settings.json", {"syncClaudeAiPlugins": False})
        inv = sm.build_inventory(self.fx.ctx())
        self.assertTrue(all(not p["enabled"] for p in inv["plugins"]))

    def test_inventory_json_has_no_private_fields(self):
        code, out = self.fx.run("inventory", "--json")
        self.assertEqual(code, 0)
        self.assertNotIn('"_body"', out)


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()

    def tearDown(self):
        self.fx.cleanup()

    def results(self, *argv, stdin=None):
        code, out = self.fx.run("search", "--json", *argv, stdin=stdin)
        self.assertEqual(code, 0)
        return [r["id"] for r in json.loads(out)["results"]]

    def test_ranks_expected_and_excludes_disabled(self):
        ids = self.results("write", "tests", "first")
        self.assertIn(ids[0], ("alpha:tdd", "gamma:testing"))
        self.assertNotIn("beta:legacy", self.results("old", "helper"))
        self.assertIn("beta:legacy", self.results("--include-disabled", "old", "helper"))

    def test_stdin_query_is_not_shell_interpreted(self):
        ids = self.results("--stdin", stdin="review a pull request $(rm -rf /) `x`")
        self.assertEqual(ids[0], "alpha:review")

    def test_synonyms_and_agents(self):
        self.assertEqual(self.results("make", "a", "powerpoint")[0], "anthropic-skills:pptx")
        self.assertIn("alpha:Reviewer", self.results("--kind", "agent", "code", "review"))

    def test_feedback_flag_in_text_output(self):
        self.fx.run("feedback", "add", "--skill", "alpha:review", "--verdict", "outdated", "--note", "uses old API")
        code, out = self.fx.run("search", "pull", "request", "review")
        self.assertIn("NEG-FEEDBACK x1", out)
        self.assertIn(sm.DATA_NOTICE, out)


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()
        self.now = sm.now_utc()

    def tearDown(self):
        self.fx.cleanup()

    def ts(self, days_ago):
        return sm.iso(self.now - sm.dt.timedelta(days=days_ago))

    def test_counts_resolution_dedupe_and_window(self):
        self.fx.transcripts([
            tool_use("Skill", {"skill": "alpha:test-driven"}, ts=self.ts(1)),           # alias -> alpha:tdd
            tool_use("Skill", {"skill": "pptx"}, ts=self.ts(2)),                        # bare -> anthropic-skills:pptx
            user_cmd("alpha:run", ts=self.ts(1)),                                       # user slash command
            user_cmd("clear", ts=self.ts(1)),                                           # builtin command
            tool_use("Agent", {"subagent_type": "alpha:Reviewer", "prompt": "x"}, ts=self.ts(1)),
            tool_use("Agent", {"subagent_type": "Explore", "prompt": "x"}, ts=self.ts(1)),
            tool_use("mcp__plugin_alpha_docs__search", {"q": "x"}, ts=self.ts(1)),
            tool_use("Skill", {"skill": "workflow-authoring"}, ts=self.ts(1)),          # bundled -> builtin
            tool_use("Skill", {"skill": "nope:missing"}, ts=self.ts(1)),
            tool_use("Skill", {"skill": "alpha:tdd"}, ts=self.ts(90)),                  # outside window
        ])
        self.fx.transcripts([tool_use("Skill", {"skill": "gamma:testing"}, ts=self.ts(3), sidechain=True)],
                            name="agent-1.jsonl", sub="s1")
        code, out = self.fx.run("usage", "--json", "--days", "30")
        st = json.loads(out)
        items = {r["id"]: r for r in st["items"]}
        self.assertEqual(items["alpha:tdd"]["uses"], 1)
        self.assertEqual(items["anthropic-skills:pptx"]["uses"], 1)
        self.assertEqual(items["alpha:run"]["user"], 1)
        self.assertEqual(items["alpha:Reviewer"]["uses"], 1)
        self.assertEqual(items["gamma:testing"]["uses"], 1, "subagent transcripts are read")
        self.assertEqual(st["plugins"]["alpha"]["mcp_calls"], 1)
        self.assertEqual(st["plugins"]["alpha"]["uses"], 4)
        self.assertIn("agent:Explore", st["builtin"])
        self.assertIn("command:clear", st["builtin"])
        self.assertIn("skill:workflow-authoring", st["builtin"])
        self.assertEqual(st["unresolved"], {"skill:nope:missing": 1})
        self.assertNotIn("beta", st["unused_enabled_plugins"], "disabled plugins are not 'unused enabled'")
        self.assertEqual(st["ledger"]["added_now"], 15, "11 events + 4 session-day coverage markers")
        code, out = self.fx.run("usage", "--json", "--days", "30")
        self.assertEqual(json.loads(out)["ledger"]["added_now"], 0, "ledger dedupes")
        self.assertEqual(json.loads(out)["items"][0]["uses"], 1)

    def test_no_record_leaves_ledger_alone(self):
        self.fx.transcripts([tool_use("Skill", {"skill": "alpha:tdd"}, ts=self.ts(1))])
        self.fx.run("usage", "--json", "--no-record")
        self.assertFalse(self.fx.ctx().usage_file.exists())

    def test_ledger_keeps_history_after_transcripts_age_out(self):
        path = self.fx.transcripts([tool_use("Skill", {"skill": "alpha:tdd"}, ts=self.ts(1))])
        self.fx.run("usage", "--json")
        path.unlink()
        code, out = self.fx.run("usage", "--json")
        self.assertEqual(json.loads(out)["items"][0]["id"], "alpha:tdd")


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_add_sanitizes_and_resolves_alias(self):
        note = "broken\x1b[31m step‮ ghp_" + "a" * 30 + " " + "x" * 900
        code, out = self.fx.run("feedback", "add", "--skill", "alpha:test-driven", "--verdict", "OUTDATED",
                                "--agent", "worker", "--stdin", stdin=note)
        self.assertEqual(code, 0)
        rec = sm.read_jsonl(self.fx.ctx().feedback_file)[0]
        self.assertEqual(rec["skill"], "alpha:tdd")
        self.assertEqual(rec["verdict"], "outdated")
        self.assertNotIn("\x1b", rec["note"])
        self.assertNotIn("‮", rec["note"])
        self.assertIn("[redacted]", rec["note"])
        self.assertLessEqual(len(rec["note"]), 600)
        self.assertTrue(rec["known_skill"])

    def test_rejects_bad_input(self):
        with self.assertRaises(SystemExit):
            self.fx.run("feedback", "add", "--skill", "alpha:tdd", "--verdict", "meh", "--note", "x")
        with self.assertRaises(SystemExit):
            self.fx.run("feedback", "add", "--skill", "alpha:tdd", "--verdict", "wrong")  # note required
        with self.assertRaises(SystemExit):
            self.fx.run("feedback", "add", "--skill", "$(evil)", "--verdict", "wrong", "--note", "x")

    def test_unknown_skill_is_logged_with_warning_and_summary(self):
        code, out = self.fx.run("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "no skill for X")
        self.assertIn("logged", out)
        self.fx.run("feedback", "add", "--skill", "ghost:skill", "--verdict", "wrong", "--note", "bad")
        code, out = self.fx.run("feedback", "summary", "--json")
        summ = json.loads(out)
        self.assertEqual(summ["ghost:skill"]["verdicts"], {"wrong": 1})
        self.assertEqual(summ["none"]["verdicts"], {"missing": 1})


class OverlapReportDisableTests(unittest.TestCase):
    def setUp(self):
        self.fx = Fixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_overlap_cluster_found_across_plugins(self):
        code, out = self.fx.run("overlaps", "--json", "--cross-plugin", "--threshold", "0.3")
        clusters = json.loads(out)["clusters"]
        self.assertTrue(any({"alpha:tdd", "gamma:testing"} <= set(c["members"]) for c in clusters), clusters)

    def test_report_json(self):
        code, out = self.fx.run("report", "--json", "--save")
        rep = json.loads(out)
        self.assertEqual(rep["totals"]["plugins"], 3)
        names = [r["plugin"] for r in rep["plugins"]]
        self.assertIn("alpha", names)
        self.assertIn("alpha@synced", rep["hooks"])  # by plugin key: copies of one name do not collide
        self.assertTrue(any(x["id"] == "beta:legacy" for x in rep["issues"]))
        self.assertTrue(list((self.fx.state / "snapshots").glob("report-*.json")))
        code, out = self.fx.run("report")
        self.assertIn("| alpha |", out)

    def test_project_disable_dry_run_apply_revert(self):
        target = self.fx.project / ".claude" / "settings.json"
        before = target.read_text()
        code, out = self.fx.run("project-disable", "gamma@synced")
        self.assertIn('+{"enabledPlugins": {"beta@synced": false, "gamma@synced": false}}', out)
        self.assertEqual(target.read_text(), before, "dry run writes nothing")
        self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertFalse(json.loads(target.read_text())["enabledPlugins"]["gamma@synced"])
        self.fx.run("project-disable", "gamma@synced", "--revert", "--apply")
        self.assertNotIn("gamma@synced", json.loads(target.read_text())["enabledPlugins"])
        with self.assertRaises(SystemExit):
            self.fx.run("project-disable", "bad key")

    def test_project_disable_refuses_invalid_json(self):
        target = self.fx.project / ".claude" / "settings.json"
        target.write_text("{ not json")
        with self.assertRaises(SystemExit):
            self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertEqual(target.read_text(), "{ not json")


class StateDirTests(unittest.TestCase):
    def test_resolution_order(self):
        with tempfile.TemporaryDirectory() as t:
            home = Path(t)
            ch = home / ".claude"
            with mock.patch.dict(os.environ, {"SKILL_MASTER_HOME": str(home / "env")}):
                self.assertEqual(sm.resolve_state_dir(None, ch), (home / "env", "SKILL_MASTER_HOME"))
                self.assertEqual(sm.resolve_state_dir(str(home / "x"), ch)[1], "--state-dir")
            env = {k: v for k, v in os.environ.items() if k != "SKILL_MASTER_HOME"}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sm.Path, "home", return_value=home):
                reg = home / "claude-skill-master" / "registry"
                reg.mkdir(parents=True)
                (reg / sm.REGISTRY_MARKER).write_text("")
                self.assertEqual(sm.resolve_state_dir(None, ch), (reg, "registry checkout"))
                (reg / sm.REGISTRY_MARKER).unlink()
                with mock.patch.object(sm.Path, "is_file", lambda self: False):
                    self.assertEqual(sm.resolve_state_dir(None, ch), (ch / "skill-master", "default"))


if __name__ == "__main__":
    unittest.main()
