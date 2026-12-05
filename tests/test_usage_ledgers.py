"""Tests for usage mining and the append-only ledgers in skillmaster.py.

Run from the repo root:  python3 -m unittest discover -s tests -v

Every test builds a throwaway Claude home, project and state dir. Nothing here reads or writes
the real ~/.claude, ~/.claude.json or the repo's registry/.
"""
import _pyio
import contextlib
import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "skill-master" / "scripts" / "skillmaster.py"
spec = importlib.util.spec_from_file_location("skillmaster_usage_ledgers", SCRIPT)
sm = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sm)

NOW = sm.now_utc()


def wj(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj), encoding="utf-8")


def wt(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def ago(days=0, hours=0, minutes=0):
    return sm.iso(NOW - sm.dt.timedelta(days=days, hours=hours, minutes=minutes))


def ms_ago(days):
    return int((NOW - sm.dt.timedelta(days=days)).timestamp() * 1000)


def tool_use(name, inp, ts, session="s1", cwd="/x/project", **extra):
    ev = {"type": "assistant", "timestamp": ts, "sessionId": session, "cwd": cwd,
          "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": name, "input": inp}]}}
    ev.update(extra)
    return ev


def user_text(text, ts, session="s1", cwd="/x/project", **extra):
    ev = {"type": "user", "timestamp": ts, "sessionId": session, "cwd": cwd,
          "message": {"role": "user", "content": text}}
    ev.update(extra)
    return ev


def slash(cmd):
    """What Claude Code writes when the user types /cmd."""
    return "<command-message>%s</command-message>\n<command-name>/%s</command-name>" % (cmd, cmd)


def ledger_keys(path):
    return [sm._event_key(r) for r in sm.read_jsonl(path)]


class Home:
    """A throwaway Claude home (plugins, transcripts, .claude.json), project and state dir."""

    def __init__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.home = self.base / "claude"
        self.project = self.base / "project"
        self.state = self.base / "state"
        self.project.mkdir(parents=True)
        self.acct = self.home / "plugins" / "synced" / "acct"
        self._names = []

    def cleanup(self):
        self._tmp.cleanup()

    @property
    def ledger(self):
        return self.state / "usage-events.jsonl"

    @property
    def feedback(self):
        return self.state / "feedback.jsonl"

    def plugin(self, name, skills=(), commands=(), agents=(), hooks=(), mcp=()):
        root = self.acct / name
        wj(root / ".claude-plugin" / "plugin.json", {"name": name})
        for s in skills:
            wt(root / "skills" / s / "SKILL.md", "---\nname: %s\ndescription: The %s skill\n---\n# %s\n" % (s, s, s))
        for c in commands:
            wt(root / "commands" / (c + ".md"), "---\ndescription: The %s command\n---\nDo it.\n" % c)
        for a in agents:
            wt(root / "agents" / (a + ".md"), "---\nname: %s\ndescription: The %s agent\n---\nYou help.\n" % (a, a))
        if hooks:
            wj(root / "hooks" / "hooks.json",
               {"hooks": {ev: [{"hooks": [{"type": "command", "command": "true"}]}] for ev in hooks}})
        if mcp:
            wj(root / ".mcp.json", {"mcpServers": {m: {"type": "http", "url": "https://example.invalid/mcp"} for m in mcp}})
        self._names.append(name)
        wj(self.acct / "manifest.json", {"plugins": [{"name": n} for n in self._names]})
        return root

    def transcript(self, events, rel="-x-project/s1.jsonl", mtime_days_ago=None):
        path = self.home / "projects" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8", newline="\n") as fh:
            for e in events:
                fh.write((e if isinstance(e, str) else json.dumps(e)) + "\n")
        if mtime_days_ago is not None:
            t = time.time() - mtime_days_ago * 86400
            os.utime(str(path), (t, t))
        return path

    def run(self, *argv, stdin=None):
        args = ["--claude-home", str(self.home), "--project", str(self.project), "--state-dir", str(self.state)]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if stdin is None:
                code = sm.main(args + list(argv))
            else:
                with mock.patch.object(sys, "stdin", io.StringIO(stdin)):
                    code = sm.main(args + list(argv))
        return code, out.getvalue(), err.getvalue()

    def usage(self, *argv):
        code, out, err = self.run("usage", "--json", *argv)
        if code != 0:
            raise AssertionError("usage failed: " + err)
        return json.loads(out)

    def env(self):
        """Environment for a subprocess run: every home and config variable points into the temp dir."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("PYTHONUTF8", "PYTHONIOENCODING", "CLAUDE_PROJECT_DIR")}
        fake_home = self.base / "fake-user-home"
        fake_home.mkdir(exist_ok=True)
        env.update({"HOME": str(fake_home), "USERPROFILE": str(fake_home),
                    "CLAUDE_CONFIG_DIR": str(self.home), "SKILL_MASTER_HOME": str(self.state)})
        return env


# --------------------------------------------------------------------------- ledger writes and reads

class LedgerWriteTests(unittest.TestCase):
    """correctness:3 (cut-off last line), portability:6 write side (LF only), security:6 file modes."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd", "review"))
        self.good = json.dumps({"skill": "alpha:review", "verdict": "helpful", "note": "", "ts": ago(1)})

    def tearDown(self):
        self.h.cleanup()

    def feedback_add(self):
        code, out, err = self.h.run("feedback", "add", "--skill", "alpha:tdd", "--verdict", "wrong", "--note", "a note")
        self.assertEqual(code, 0, err)
        self.assertIn("logged", out)

    def feedback_skills(self):
        return [r.get("skill") for r in sm.read_jsonl(self.h.feedback)]

    def test_feedback_after_a_cut_off_last_line_is_not_lost(self):
        self.h.state.mkdir(parents=True)
        self.h.feedback.write_bytes((self.good + '\n{"skill": "alpha:rev').encode("utf-8"))
        self.feedback_add()
        self.assertEqual(self.feedback_skills(), ["alpha:review", "alpha:tdd"])

    def test_feedback_after_a_missing_final_newline_keeps_both_records(self):
        self.h.state.mkdir(parents=True)
        self.h.feedback.write_bytes(self.good.encode("utf-8"))  # a hand edit dropped the final newline
        self.feedback_add()
        self.assertEqual(self.feedback_skills(), ["alpha:review", "alpha:tdd"])

    def test_usage_ledger_after_a_cut_off_line_keeps_new_events_and_counts_the_bad_line(self):
        self.h.state.mkdir(parents=True)
        self.h.ledger.write_bytes(b'{"kind": "skill", "name": "alpha:re')
        path = self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        st = self.h.usage()
        self.assertEqual(st["ledger"]["skipped_lines"], 1)
        path.unlink()  # Claude Code's cleanup: from now on only the ledger knows
        st = self.h.usage("--no-record")
        self.assertEqual([i["id"] for i in st["items"]], ["alpha:tdd"])

    def test_ledger_lines_are_lf_only_even_where_the_platform_newline_is_crlf(self):
        # _pyio's text layer honours os.linesep, so this imitates Windows on any OS.
        path = self.h.state / "x.jsonl"
        with mock.patch.object(sm, "open", _pyio.open, create=True), mock.patch.object(os, "linesep", "\r\n"):
            sm.append_jsonl(path, [{"a": 1}, {"b": "é"}])
        self.assertEqual(path.read_bytes(), '{"a": 1}\n{"b": "é"}\n'.encode("utf-8"))

    def test_cli_writes_lf_only_utf8(self):
        self.feedback_add()
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.h.usage()
        for f in (self.h.feedback, self.h.ledger):
            data = f.read_bytes()
            self.assertNotIn(b"\r", data, f)
            self.assertTrue(data.endswith(b"\n"), f)
            for line in data.decode("utf-8").splitlines():
                self.assertIsInstance(json.loads(line), dict)

    def test_readers_skip_and_count_unparseable_lines(self):
        self.h.state.mkdir(parents=True)
        self.h.feedback.write_bytes(("﻿" + self.good + "\nnot json\n[1, 2]\n" + self.good + "\n").encode("utf-8"))
        stats = {}
        self.assertEqual(len(sm.read_jsonl(self.h.feedback, stats)), 2, "a BOM from a Windows editor is tolerated")
        self.assertEqual(stats["skipped"], 2)
        code, out, err = self.h.run("feedback", "summary", "--json")
        self.assertEqual(json.loads(out)["alpha:review"]["verdicts"], {"helpful": 2})
        self.assertIn("skipped 2 unreadable line", err)

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_new_state_dir_and_ledgers_are_owner_only(self):
        self.feedback_add()
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.h.usage()
        for p in (self.h.state, self.h.feedback, self.h.ledger):
            self.assertEqual(stat.S_IMODE(p.stat().st_mode) & 0o077, 0, "%s is readable by others" % p)


# --------------------------------------------------------------------------- concurrency

RACE_RUNNER = ("import runpy, sys, time; t = float(sys.argv[1]); time.sleep(max(0.0, t - time.time())); "
               "sys.argv = sys.argv[2:]; runpy.run_path(sys.argv[0], run_name='__main__')")


class LedgerConcurrencyTests(unittest.TestCase):
    """portability:4 and correctness:2: concurrent runs must not double-append or double-count."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd", "review"))

    def tearDown(self):
        self.h.cleanup()

    def test_duplicated_ledger_lines_are_counted_once(self):
        path = self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.h.usage()
        data = self.h.ledger.read_bytes()
        self.h.ledger.write_bytes(data + data)  # what a race (or a merge keeping both sides) leaves behind
        path.unlink()
        st = self.h.usage("--no-record")
        self.assertEqual(st["items"][0]["uses"], 1)
        self.assertEqual(st["plugins"]["alpha"]["uses"], 1)
        self.assertEqual(st["ledger"]["events"], len(data.splitlines()))

    def test_lock_admits_one_holder_at_a_time(self):
        target = self.h.state / "usage-events.jsonl"
        self.h.state.mkdir(parents=True)
        first = sm.LedgerLock(target)
        self.assertTrue(first.acquire())
        self.assertFalse(sm.LedgerLock(target, wait=0.2).acquire())
        first.release()
        self.assertFalse(first.path.exists())
        second = sm.LedgerLock(target, wait=0.2)
        self.assertTrue(second.acquire())
        second.release()

    def test_a_lock_left_by_a_killed_run_is_broken(self):
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.h.state.mkdir(parents=True)
        lock = self.h.state / "usage-events.jsonl.lock"
        lock.write_text("12345-dead\n")
        old = time.time() - 3600
        os.utime(str(lock), (old, old))
        st = self.h.usage()
        self.assertTrue(st["ledger"]["recorded"])
        self.assertGreater(st["ledger"]["added_now"], 0)
        self.assertIn("alpha:tdd", [r.get("name") for r in sm.read_jsonl(self.h.ledger)])
        self.assertFalse(lock.exists())

    def test_a_live_lock_makes_usage_skip_recording_instead_of_racing(self):
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.h.state.mkdir(parents=True)
        lock = self.h.state / "usage-events.jsonl.lock"
        lock.write_text("12345-alive\n")
        with mock.patch.object(sm, "LOCK_WAIT_SECONDS", 0.3):
            code, out, err = self.h.run("usage", "--json")
        st = json.loads(out)
        self.assertFalse(st["ledger"]["recorded"])
        self.assertEqual(st["items"][0]["id"], "alpha:tdd", "the run still reports from the transcripts")
        self.assertFalse(self.h.ledger.exists())
        self.assertTrue(lock.exists(), "another run's lock is not removed")
        self.assertIn("not recording", err)

    def test_feedback_waits_for_the_lock_then_appends(self):
        self.h.state.mkdir(parents=True)
        holder = sm.LedgerLock(self.h.feedback)
        self.assertTrue(holder.acquire())
        with mock.patch.object(sm, "LOCK_WAIT_SECONDS", 0.3):
            code, out, err = self.h.run("feedback", "add", "--skill", "alpha:tdd", "--verdict", "helpful")
        self.assertEqual(code, 0, err)
        self.assertIn("locked", err, "the user is told the append ran without the lock")
        self.assertEqual([r["skill"] for r in sm.read_jsonl(self.h.feedback)], ["alpha:tdd"], "feedback is never dropped")
        holder.release()

    def test_a_run_that_reads_while_another_appends_does_not_double_append(self):
        # Deterministic interleaving: a second run starts and finishes between the first run's ledger
        # read and its append, which is exactly the window two parallel processes hit.
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        ctx = sm.Ctx(self.h.home, self.h.project, self.h.state)
        real_read, nested = sm.read_jsonl, []

        def racing_read(path, *args, **kwargs):
            recs = real_read(path, *args, **kwargs)
            if Path(path) == self.h.ledger and not nested:
                nested.append(True)
                sm.collect_usage(ctx, 30)  # the other run
            return recs

        with mock.patch.object(sm, "read_jsonl", racing_read), \
                mock.patch.object(sm, "LOCK_WAIT_SECONDS", 0.2, create=True):
            sm.collect_usage(ctx, 30)
        keys = ledger_keys(self.h.ledger)
        self.assertTrue(keys)
        self.assertEqual(len(keys), len(set(keys)), "an event was appended twice")

    def test_concurrent_usage_runs_do_not_double_append(self):
        # Real processes started at the same instant. A big existing ledger widens the read-to-append
        # window, as on a machine with months of history (6 runs over 30k lines raced 5 of 5 times
        # before the fix).
        self.h.state.mkdir(parents=True)
        old = [{"kind": "skill", "name": "alpha:review", "project": "p", "session": "old",
                "source": "model", "ts": "2026-01-01T00:00:%02d.%06dZ" % (i // 1000000, i % 1000000)}
               for i in range(30000)]
        sm.append_jsonl(self.h.ledger, old)
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=i)) for i in range(50)])
        start = time.time() + 2.0
        cmd = [sys.executable, "-c", RACE_RUNNER, repr(start), str(SCRIPT), "--claude-home", str(self.h.home),
               "--project", str(self.h.project), "--state-dir", str(self.h.state), "usage", "--json"]
        procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.h.env())
                 for _ in range(6)]
        for p in procs:
            out, err = p.communicate(timeout=120)
            self.assertEqual(p.returncode, 0, err.decode("utf-8", "replace")[-2000:])
        keys = ledger_keys(self.h.ledger)
        dupes = [k for k, n in Counter(keys).items() if n > 1]
        self.assertEqual(dupes, [], "%d keys appended more than once" % len(dupes))
        self.assertEqual(sum(1 for r in sm.read_jsonl(self.h.ledger) if r.get("name") == "alpha:tdd"), 50)
        self.assertFalse((self.h.state / "usage-events.jsonl.lock").exists())


# --------------------------------------------------------------------------- transcript parsing

class TranscriptParsingTests(unittest.TestCase):
    """correctness:4 and platform-facts:3 (Workflow-tool agents), correctness:14 and platform-facts:12
    (harness-loaded skills), platform-facts:13 (parse health)."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd",), commands=("run",))
        self.h.plugin("delta", skills=("scrape",), mcp=("web",))

    def tearDown(self):
        self.h.cleanup()

    def test_workflow_agent_transcripts_are_read_and_journals_skipped(self):
        sess = "11111111-2222-3333-4444-555555555555"
        sub = "-x-project/%s/subagents/" % sess
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1), session=sess)],
                          rel="-x-project/%s.jsonl" % sess)
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=1), session=sess, isSidechain=True)],
                          rel=sub + "agent-a1.jsonl")
        self.h.transcript([
            tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=2), session=sess, isSidechain=True),
            tool_use("mcp__plugin_delta_web__fetch", {"url": "x"}, ago(1, minutes=3), session=sess, isSidechain=True),
            # a Workflow agent's compaction summary quoting an earlier typed command
            user_text("This session is being continued. Earlier: " + slash("alpha:run"), ago(1, minutes=4),
                      session=sess, isSidechain=True, isCompactSummary=True),
        ], rel=sub + "workflows/wf_abc/agent-a2.jsonl")
        # journals hold launched/started/result records; a tool_use here would make reading one visible
        self.h.transcript([{"type": "launched", "timestamp": ago(1, minutes=5)},
                           tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=6), session=sess)],
                          rel=sub + "workflows/wf_abc/journal.jsonl")
        files = sm.transcript_files(sm.Ctx(self.h.home, self.h.project, self.h.state))
        self.assertEqual(len(files), 3)
        self.assertNotIn("journal.jsonl", [f.name for f in files])
        st = self.h.usage()
        items = {r["id"]: r for r in st["items"]}
        self.assertEqual((items["alpha:tdd"]["uses"], items["alpha:tdd"]["user"]), (3, 0))
        self.assertNotIn("alpha:run", items)
        self.assertEqual(st["plugins"]["delta"]["mcp_calls"], 1)
        self.assertNotIn("delta", st["unused_enabled_plugins"])

    def test_harness_loaded_skills_and_quoted_commands_are_not_user_commands(self):
        self.h.transcript([
            user_text(slash("alpha:run"), ago(1)),  # typed by the user: counts
            # loaded by the harness next to a Workflow call (real shape: no slash, isMeta)
            user_text("<command-message>alpha:tdd</command-message>\n<command-name>alpha:tdd</command-name>\n"
                      "<skill-format>true</skill-format>", ago(1, minutes=1), isMeta=True, turnCompanion=True),
            user_text(slash("alpha:tdd"), ago(1, minutes=2), isMeta=True),  # Claude Code's own scan skips isMeta
            user_text("Summary of the chat. The user ran " + slash("alpha:tdd"), ago(1, minutes=3), isCompactSummary=True),
            user_text("<command-name>alpha:tdd</command-name>", ago(1, minutes=4)),  # no slash: not typed
        ])
        st = self.h.usage()
        items = {r["id"]: r for r in st["items"]}
        self.assertEqual(items["alpha:run"]["user"], 1)
        self.assertNotIn("alpha:tdd", items)

    def test_parse_health_counts_files_lines_tool_calls_and_problems(self):
        self.h.transcript([
            tool_use("Skill", {"skill": "alpha:tdd"}, ago(1)),
            tool_use("Bash", {"command": "ls"}, ago(1, minutes=1)),
            '{"type": "assistant", "message": {"content": [{"type": "tool_use", "na',  # cut off mid-write
            {"type": "model-turn", "timestamp": ago(1, minutes=2), "sessionId": "s1",
             "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "alpha:tdd"}}]},  # renamed type
            tool_use("Skill", {"skillName": "alpha:tdd"}, ago(1, minutes=3)),  # renamed input field
        ])
        ph = self.h.usage()["parse_health"]
        self.assertEqual((ph["files"], ph["lines"], ph["bad_lines"]), (1, 5, 1))
        self.assertEqual((ph["tool_calls"], ph["events"], ph["unrecognised_skill_calls"]), (3, 1, 1))
        self.assertEqual(ph["unknown_record_types"], {"model-turn": 1})
        self.assertTrue(any("model-turn" in w for w in ph["warnings"]), ph["warnings"])
        self.assertTrue(any("Skill call" in w for w in ph["warnings"]), ph["warnings"])
        code, out, err = self.h.run("usage")
        self.assertIn("Transcripts: 1 file(s), 5 line(s), 3 tool call(s) -> 1 usage event(s)", out)
        self.assertIn("1 unparseable line(s) skipped", out)
        self.assertIn("unknown record types: model-turn x1", out)

    def test_warns_when_many_transcript_lines_yield_no_tool_calls(self):
        # what a Claude Code release that renamed the tool-call blocks would look like
        self.h.transcript([{"type": "assistant", "timestamp": ago(1, minutes=i), "sessionId": "s1", "cwd": "/x/project",
                            "message": {"content": [{"type": "tool_call", "name": "Skill", "input": {"skill": "alpha:tdd"}}]}}
                           for i in range(120)])
        code, out, err = self.h.run("usage")
        self.assertIn("WARNING: 120 transcript lines but no tool calls recognised", out)
        st = self.h.usage()
        self.assertTrue(st["parse_health"]["warnings"])

    def test_healthy_transcripts_give_no_warning(self):
        self.h.transcript([tool_use("Bash", {"command": "ls"}, ago(1, minutes=i)) for i in range(150)])
        code, out, err = self.h.run("usage")
        self.assertNotIn("WARNING", out)
        self.assertEqual(self.h.usage()["parse_health"]["warnings"], [])


# --------------------------------------------------------------------------- personal data

class UsagePrivacyTests(unittest.TestCase):
    """security:6: the ledgers keep only what the statistics use."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd",), mcp=("docs",))

    def tearDown(self):
        self.h.cleanup()

    def test_only_plugin_mcp_calls_are_recorded_and_no_unused_fields(self):
        self.h.transcript([
            tool_use("mcp__claude_ai_Gmail__send_message", {"to": "x"}, ago(1)),
            tool_use("mcp__claude_ai_Google_Calendar__create_event", {}, ago(1, minutes=1)),
            tool_use("mcp__skilldb-catalog__skilldb_search", {}, ago(1, minutes=2)),
            tool_use("mcp__plugin_alpha_docs__search", {"q": "x"}, ago(1, minutes=3)),
            tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=4), isSidechain=True),
        ])
        st = self.h.usage()
        recs = sm.read_jsonl(self.h.ledger)
        self.assertEqual(sorted(r["name"] for r in recs if r.get("kind") in ("skill", "agent", "mcp")),
                         ["alpha:tdd", "mcp__plugin_alpha_docs__search"])
        raw = self.h.ledger.read_text(encoding="utf-8")
        for private in ("Gmail", "Calendar", "skilldb"):
            self.assertNotIn(private, raw)
        for r in recs:
            self.assertNotIn("sidechain", r, "a field nothing reads is not stored")
        self.assertEqual(st["plugins"]["alpha"]["mcp_calls"], 1)
        self.assertEqual(st["parse_health"]["tool_calls"], 5, "other MCP calls still count for parse health")

    def test_home_folder_is_recorded_as_tilde_in_both_ledgers(self):
        fake_home = self.h.base / "Jane Doe"
        (fake_home / "repo").mkdir(parents=True)
        with mock.patch.object(sm.Path, "home", return_value=fake_home):
            self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1), cwd=str(fake_home)),
                               tool_use("Skill", {"skill": "alpha:tdd"}, ago(1, minutes=1), cwd=str(fake_home / "repo"))])
            self.h.usage()
            self.h.project = fake_home  # feedback given from a session started in the home folder
            code, out, err = self.h.run("feedback", "add", "--skill", "alpha:tdd", "--verdict", "helpful")
            self.assertEqual(code, 0, err)
        self.assertEqual(sorted(r["project"] for r in sm.read_jsonl(self.h.ledger) if r.get("kind") == "skill"),
                         ["repo", "~"])
        self.assertEqual(sm.read_jsonl(self.h.feedback)[0]["project"], "~")
        for f in (self.h.ledger, self.h.feedback):
            self.assertNotIn("Jane Doe", f.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- history coverage

class HistoryTests(unittest.TestCase):
    """correctness:7 (history span and session count), correctness:12 (recording window) and the
    per-project summary the agent uses to infer the workload."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd",))

    def tearDown(self):
        self.h.cleanup()

    def session(self, sid, days_ago, cwd="/x/project", tool="Bash", inp=None):
        folder = cwd.replace("/", "-").replace("\\", "-").replace(":", "-")
        return self.h.transcript([tool_use(tool, inp or {"command": "ls"}, ago(days_ago), session=sid, cwd=cwd)],
                                 rel="%s/%s.jsonl" % (folder, sid), mtime_days_ago=days_ago)

    def test_sessions_without_skill_calls_count_for_span_and_sessions(self):
        for n in range(1, 26):  # a user who works daily but rarely invokes a skill
            self.session("bash-%02d" % n, n)
        self.session("skill", 1, tool="Skill", inp={"skill": "alpha:tdd"})
        st = self.h.usage()
        self.assertEqual(st["window_sessions"], 26)
        self.assertEqual(st["evidence_from"][:10], ago(25)[:10])
        self.assertGreaterEqual(st["history_days"], 24)
        self.assertEqual(st["unresolved"], {}, "coverage markers are not usage")
        self.assertEqual([i["id"] for i in st["items"]], ["alpha:tdd"])
        code, out, err = self.h.run("usage")
        self.assertIn("26 sessions", out)
        self.assertNotIn("NOTE: only", out)
        code, out, err = self.h.run("report", "--no-record")
        self.assertIn("26 sessions", out)

    def test_no_history_is_said_out_loud(self):
        code, out, err = self.h.run("usage")
        self.assertIn("NOTE: no transcript history found", out)
        self.assertIsNone(self.h.usage()["history_days"])

    def test_one_coverage_marker_per_session_and_day(self):
        self.h.transcript([tool_use("Bash", {"command": "ls"}, ago(2)), tool_use("Bash", {"command": "ls"}, ago(1)),
                           user_text("hi", ago(1, minutes=-1))])
        self.h.transcript([tool_use("Read", {"file_path": "a"}, ago(1, minutes=-2), isSidechain=True)],
                          rel="-x-project/s1/subagents/agent-a1.jsonl")
        first = self.h.usage()
        markers = [r for r in sm.read_jsonl(self.h.ledger) if r.get("kind") == "session"]
        self.assertEqual(sorted(r["ts"][:10] for r in markers), sorted([ago(2)[:10], ago(1)[:10]]))
        self.assertEqual(first["window_sessions"], 1)
        self.assertEqual(self.h.usage()["ledger"]["added_now"], 0, "markers are stable across runs")

    def test_per_project_summary(self):
        self.session("a1", 3, cwd="/x/alpha-repo")
        self.session("a2", 1, cwd="/x/alpha-repo")
        self.session("b1", 2, cwd="/x/beta-repo")
        self.session("old", 60, cwd="/x/gamma-repo")  # outside the window
        st = self.h.usage()
        self.assertEqual(st["projects"], {
            "alpha-repo": {"sessions": 2, "first": ago(3)[:10], "last": ago(1)[:10]},
            "beta-repo": {"sessions": 1, "first": ago(2)[:10], "last": ago(2)[:10]},
        })
        self.assertEqual(list(st["projects"]), ["alpha-repo", "beta-repo"], "busiest project first")
        code, out, err = self.h.run("usage")
        self.assertIn("alpha-repo", out)
        code, out, err = self.h.run("report", "--json", "--no-record")
        self.assertEqual(json.loads(out)["usage"]["projects"], st["projects"])

    def test_a_short_window_run_still_records_older_transcripts(self):
        path = self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(10))], mtime_days_ago=10)
        st = self.h.usage("--days", "7")
        self.assertGreater(st["ledger"]["added_now"], 0)
        self.assertEqual(st["items"], [], "--days still limits what is reported")
        path.unlink()  # Claude Code's cleanup
        self.assertEqual([i["id"] for i in self.h.usage("--no-record")["items"]], ["alpha:tdd"])


# --------------------------------------------------------------------------- bundled skills

class BundledSkillTests(unittest.TestCase):
    """correctness:6: a bare bundled-skill name means Claude Code's own skill, not a plugin namesake."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("engineering", skills=("code-review", "debug", "deploy"))
        synced = self.h.home / "skills" / "synced" / "acct"
        wj(synced / "manifest.json", {"skills": [{"skillId": "pptx", "name": "pptx", "source": "anthropic-example"}]})
        wt(synced / "pptx" / "SKILL.md", "---\nname: pptx\ndescription: Decks\n---\n# P\n")

    def tearDown(self):
        self.h.cleanup()

    def test_bare_bundled_names_count_as_builtin_not_the_plugin(self):
        self.h.transcript([
            tool_use("Skill", {"skill": "code-review"}, ago(1)),
            user_text(slash("code-review"), ago(1, minutes=1)),
            user_text(slash("debug"), ago(1, minutes=2)),
            tool_use("Skill", {"skill": "engineering:code-review"}, ago(1, minutes=3)),
            tool_use("Skill", {"skill": "pptx"}, ago(1, minutes=4)),    # bare claude.ai skill: still resolves
            tool_use("Skill", {"skill": "deploy"}, ago(1, minutes=5)),  # bare, not bundled: still the plugin's
        ])
        st = self.h.usage()
        items = {r["id"]: r for r in st["items"]}
        self.assertEqual((items["engineering:code-review"]["uses"], items["engineering:code-review"]["user"]), (1, 0))
        self.assertNotIn("engineering:debug", items)
        self.assertEqual((st["builtin"].get("skill:code-review"), st["builtin"].get("skill:debug")), (2, 1))
        self.assertEqual(items["anthropic-skills:pptx"]["uses"], 1)
        self.assertEqual(items["engineering:deploy"]["uses"], 1)

    def test_a_plugin_used_only_through_bundled_names_stays_unused(self):
        self.h.transcript([tool_use("Skill", {"skill": "code-review"}, ago(1)), user_text(slash("debug"), ago(1, minutes=1))])
        self.assertIn("engineering", self.h.usage()["unused_enabled_plugins"])

    def test_a_personal_skill_with_a_bundled_name_keeps_its_uses(self):
        wt(self.h.home / "skills" / "code-review" / "SKILL.md", "---\nname: code-review\ndescription: Mine\n---\n# R\n")
        self.h.transcript([user_text(slash("code-review"), ago(1)), tool_use("Skill", {"skill": "code-review"}, ago(1, minutes=1))])
        st = self.h.usage()
        self.assertEqual({r["id"]: r["uses"] for r in st["items"]}, {"code-review": 2})
        self.assertNotIn("skill:code-review", st["builtin"])

    def test_feedback_on_a_bundled_skill_is_not_rewritten_to_the_plugin(self):
        code, out, err = self.h.run("feedback", "add", "--skill", "code-review", "--verdict", "wrong", "--note", "missed a bug")
        self.assertEqual(code, 0, err)
        self.assertIn("bundled Claude Code skill", out)
        self.assertNotIn("warning", out)
        self.h.run("feedback", "add", "--skill", "engineering:code-review", "--verdict", "helpful")
        self.assertEqual([r["skill"] for r in sm.read_jsonl(self.h.feedback)], ["code-review", "engineering:code-review"])


# --------------------------------------------------------------------------- Claude Code's own counters

CANARY = "LEAKCANARY"


class ClaudeCounterTests(unittest.TestCase):
    """correctness:1: Claude Code's skillUsage and pluginUsage counters, found where Claude Code keeps them."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd",), hooks=("SessionStart",))
        self.h.plugin("guard", hooks=("PostToolUse", "SessionStart"))  # hook-only
        self.h.plugin("noisy", skills=("lint",), hooks=("UserPromptSubmit",))

    def tearDown(self):
        self.h.cleanup()

    def counters(self, skills=None, plugins=None, path=None):
        doc = {  # the same file holds account details and MCP secrets: none of it may surface
            "oauthAccount": {"emailAddress": CANARY + "@example.invalid", "accountUuid": CANARY + "-uuid"},
            "userID": CANARY + "-user",
            "mcpServers": {"x": {"env": {"API_KEY": CANARY + "-key"}, "headers": {"Authorization": "Bearer " + CANARY}}},
            "projects": {"/home/" + CANARY + "/work": {"allowedTools": []}},
        }
        if skills is not None:
            doc["skillUsage"] = {k: {"usageCount": n, "lastUsedAt": t} for k, (n, t) in skills.items()}
        if plugins is not None:
            doc["pluginUsage"] = {k: {"usageCount": n, "lastUsedAt": t, "lastUsedNumStartups": 3}
                                  for k, (n, t) in plugins.items()}
        wj(path or (self.h.home / ".claude.json"), doc)

    def cli(self, env, *argv):
        r = subprocess.run([sys.executable, str(SCRIPT)] + list(argv), capture_output=True, text=True,
                           encoding="utf-8", env=env, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_skill_counted_only_by_claude_code_is_used_in_the_window(self):
        self.counters(skills={"alpha:tdd": (40, ms_ago(10))})  # no transcript: cleaned up, or not persisted
        st = self.h.usage()
        tdd = {r["id"]: r for r in st["items"]}["alpha:tdd"]
        self.assertEqual((tdd["uses"], tdd["sources"], tdd["lifetime_uses"]), (1, ["counter"], 40))
        self.assertEqual(tdd["counter_last_used"][:10], ago(10)[:10])
        self.assertNotIn("alpha", st["unused_enabled_plugins"])
        self.assertEqual(st["counters"]["status"], "read")

    def test_a_counted_use_before_the_window_is_context_not_use(self):
        self.counters(skills={"alpha:tdd": (40, ms_ago(45))})
        st = self.h.usage()
        self.assertEqual(st["items"], [])
        self.assertIn("alpha", st["unused_enabled_plugins"])
        self.assertEqual(st["counters"]["skills"]["alpha:tdd"]["lifetime_uses"], 40)

    def test_one_use_in_both_the_transcript_and_the_counter_counts_once(self):
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1))])
        self.counters(skills={"tdd": (1, ms_ago(1))})  # entries are looked up by bare name too
        tdd = self.h.usage()["items"][0]
        self.assertEqual((tdd["id"], tdd["uses"], tdd["sources"], tdd["lifetime_uses"]),
                         ("alpha:tdd", 1, ["counter", "transcript"], 1))

    def test_plugin_dispatch_counts_are_cost_never_use(self):
        # pluginUsage is seeded on install, refreshed on re-enable and driven up by every hook run
        self.counters(skills={"alpha:tdd": (10, ms_ago(60))},
                      plugins={"alpha@synced": (50, ms_ago(0)), "Noisy@Synced": (300, ms_ago(0))})
        st = self.h.usage()
        self.assertEqual(st["unused_enabled_plugins"], ["alpha", "noisy"])
        self.assertEqual(st["counters"]["plugins"]["alpha"], {"dispatches_lifetime": 50, "auto_dispatches_lifetime": 40})
        self.assertEqual(st["counters"]["plugins"]["noisy"]["dispatches_lifetime"], 300, "keys match in any case")

    def test_seeded_zero_count_entries_are_ignored(self):
        self.counters(skills={"alpha:tdd": (0, ms_ago(0))}, plugins={"alpha@synced": (0, ms_ago(0))})
        st = self.h.usage()
        self.assertEqual(st["items"], [])
        self.assertIn("alpha", st["unused_enabled_plugins"])
        self.assertNotIn("alpha:tdd", st["counters"]["skills"])
        self.assertEqual(st["counters"]["plugins"]["alpha"]["dispatches_lifetime"], 0)

    def test_hook_only_plugins_are_reported_as_not_measurable(self):
        self.counters(plugins={"guard@synced": (300, ms_ago(0))})
        st = self.h.usage()
        self.assertNotIn("guard", st["unused_enabled_plugins"])
        self.assertEqual(st["no_invocation_signal_plugins"], [{
            "plugin": "guard", "hook_events": ["PostToolUse", "SessionStart"], "dispatches_lifetime": 300,
            "note": "hooks ran ~300 times; use not measurable"}])
        self.assertIn("guard: hooks ran ~300 times; use not measurable", self.h.run("usage")[1])
        rep = json.loads(self.h.run("report", "--json", "--no-record")[1])
        self.assertEqual([p["plugin"] for p in rep["usage"]["no_invocation_signal_plugins"]], ["guard"])
        self.assertEqual({r["plugin"]: r for r in rep["plugins"]}["guard"]["dispatches_lifetime"], 300)
        self.assertIn("| dispatches |", self.h.run("report", "--no-record")[1])

    def test_a_plugin_filtered_report_lists_only_those_hook_only_plugins(self):
        # report --plugin (output size lane) also narrows the hook-only list that came with the usage rewrite
        for names, expected in ((("alpha",), []), (("guard",), ["guard"]), (("alpha", "guard"), ["guard"])):
            argv = ["report", "--json", "--no-record"]
            for name in names:
                argv += ["--plugin", name]
            rep = json.loads(self.h.run(*argv)[1])
            self.assertEqual([p["plugin"] for p in rep["usage"]["no_invocation_signal_plugins"]], expected, names)
        self.assertNotIn("guard", self.h.run("report", "--no-record", "--plugin", "alpha")[1])

    def test_missing_or_malformed_counter_files_change_nothing(self):
        bad_shapes = {"skillUsage": [1], "pluginUsage": {"alpha@synced": "x", "guard@synced": {"usageCount": "many"}}}
        for raw in (None, b"{not json", b"[1, 2]", b"\xff\xfe\x00 not utf-8", json.dumps(bad_shapes).encode("utf-8")):
            with self.subTest(raw=raw):
                path = self.h.home / ".claude.json"
                if raw is None:
                    self.assertFalse(path.exists())
                else:
                    path.write_bytes(raw)
                st = self.h.usage("--no-record")
                self.assertEqual(st["unused_enabled_plugins"], ["alpha", "noisy"])
                self.assertEqual(st["no_invocation_signal_plugins"][0]["note"],
                                 "hooks ran an unknown number of times; use not measurable")
                self.assertEqual(st["counters"]["status"], "missing" if raw is None else
                                 "read" if raw.startswith(b"{\"") else "unreadable")

    def test_only_the_two_counters_are_taken_from_the_config_file(self):
        self.counters(skills={"alpha:tdd": (4, ms_ago(2))}, plugins={"guard@synced": (9, ms_ago(0))})
        outs = [self.h.run("usage", "--json")[1], self.h.run("usage")[1],
                self.h.run("report", "--json", "--save")[1], self.h.run("report")[1]]
        self.assertIn('"lifetime_uses": 4', outs[0])
        for out in outs:
            self.assertNotIn(CANARY, out)
        saved = [f for f in self.h.state.rglob("*") if f.is_file()]
        self.assertTrue(any(f.parent.name == "snapshots" for f in saved))
        for f in saved:
            self.assertNotIn(CANARY, f.read_text(encoding="utf-8", errors="replace"), f)

    def test_the_legacy_config_file_is_read_only_when_the_modern_one_is_missing(self):
        self.counters(skills={"alpha:tdd": (3, ms_ago(1))}, path=self.h.home / ".config.json")
        self.assertEqual(self.h.usage("--no-record")["items"][0]["lifetime_uses"], 3)
        self.counters(skills={"alpha:tdd": (8, ms_ago(1))})
        self.assertEqual(self.h.usage("--no-record")["items"][0]["lifetime_uses"], 8)

    def test_an_explicit_claude_home_never_reads_the_users_claude_json(self):
        env = self.h.env()
        del env["CLAUDE_CONFIG_DIR"]
        self.counters(skills={"alpha:tdd": (99, ms_ago(1))}, path=Path(env["HOME"]) / ".claude.json")
        st = self.cli(env, "--claude-home", str(self.h.home), "--project", str(self.h.project),
                      "--state-dir", str(self.h.state), "usage", "--json", "--no-record")
        self.assertEqual(st["items"], [])
        self.assertEqual((st["counters"]["status"], st["counters"]["file"]),
                         ("missing", str(self.h.home / ".claude.json")))

    def test_counters_are_found_where_claude_code_keeps_them(self):
        env = self.h.env()
        fake_home = Path(env["HOME"])
        self.counters(skills={"alpha:tdd": (5, ms_ago(1))})                                   # $CLAUDE_CONFIG_DIR/.claude.json
        self.counters(skills={"alpha:tdd": (77, ms_ago(1))}, path=fake_home / ".claude.json")  # ~/.claude.json
        args = ("--project", str(self.h.project), "--state-dir", str(self.h.state), "usage", "--json", "--no-record")
        self.assertEqual(self.cli(env, *args)["items"][0]["lifetime_uses"], 5)
        # no CLAUDE_CONFIG_DIR: the default ~/.claude keeps its counters beside it, in ~/.claude.json
        del env["CLAUDE_CONFIG_DIR"]
        shutil.copytree(str(self.h.home), str(fake_home / ".claude"))
        st = self.cli(env, *args)
        self.assertEqual(st["items"][0]["lifetime_uses"], 77)
        self.assertEqual(st["counters"]["file"], os.path.join("~", ".claude.json"))


    def test_paths_shows_the_counters_file_it_reads(self):
        code, out, err = self.h.run("paths", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["claude_counters_file"], {str(self.h.home / ".claude.json"): False})
        self.counters(skills={"alpha:tdd": (1, ms_ago(1))})
        code, out, err = self.h.run("paths")
        self.assertRegex(out, r"(?m)^claude_counters_file:\n  .*\.claude\.json +exists$")


# --------------------------------------------------------------------------- reading feedback

class FeedbackLedgerReadTests(unittest.TestCase):
    """A record that a union merge or a hand-resolved conflict left twice counts once (portability:6,
    correctness:11), and negative reports are counted by independent session too (security:8)."""

    def setUp(self):
        self.h = Home()
        self.h.plugin("alpha", skills=("tdd", "review"))

    def tearDown(self):
        self.h.cleanup()

    def rec(self, rid, verdict="wrong", session=""):
        return {"id": rid, "ts": ago(1), "skill": "alpha:tdd", "verdict": verdict, "note": "note " + rid,
                "agent": "main", "session": session}

    def write(self, recs):
        self.h.state.mkdir(parents=True, exist_ok=True)
        self.h.feedback.write_text("".join(json.dumps(r) + "\n" for r in recs), encoding="utf-8")

    def hit(self):
        code, out, err = self.h.run("search", "--json", "tdd")
        self.assertEqual(code, 0, err)
        return next(r for r in json.loads(out)["results"] if r["id"] == "alpha:tdd")

    def test_a_record_left_twice_by_a_merge_counts_once(self):
        twice = self.rec("aaaa", session="s1")
        self.write([twice, self.rec("bbbb", session="s2"), twice])
        code, out, err = self.h.run("feedback", "list", "--json")
        self.assertEqual([r["id"] for r in json.loads(out)], ["aaaa", "bbbb"])
        code, out, err = self.h.run("feedback", "summary", "--json")
        self.assertEqual(json.loads(out)["alpha:tdd"]["verdicts"], {"wrong": 2})
        self.assertEqual(self.hit()["feedback"], {"wrong": 2})
        code, out, err = self.h.run("report", "--json", "--no-record")
        self.assertEqual(json.loads(out)["feedback"], {"alpha:tdd": {"wrong": 2}})

    def test_negative_reports_are_counted_by_independent_session(self):
        # s1 twice, and two reports without a session id, which count as one: 2 independent sources
        self.write([self.rec("r1", session="s1"), self.rec("r2", session="s1"), self.rec("r3"), self.rec("r4"),
                    self.rec("r5", verdict="helpful", session="s9")])
        code, out, err = self.h.run("feedback", "summary", "--json")
        self.assertEqual(json.loads(out)["alpha:tdd"]["negative_sessions"], 2)
        code, out, err = self.h.run("feedback", "summary")
        self.assertIn("neg=4 from 2 sessions", out)
        self.assertEqual(self.hit()["negative_sessions"], 2)
        code, out, err = self.h.run("search", "tdd")
        self.assertIn("NEG-FEEDBACK x4 from 2 sessions", out)
        self.write([self.rec("r1", session="s1")])
        code, out, err = self.h.run("search", "tdd")
        self.assertIn("NEG-FEEDBACK x1 from 1 session ", out)



class OutOfRangeValueTests(unittest.TestCase):
    """Well-formed values out of range are skipped, never stored or fatal: a year-9999 timestamp (its day
    marker would overflow), a session that is not text, an infinite count in ~/.claude.json. The ledger is
    append-only, so one bad record stored would break every later run."""

    def setUp(self):
        self.h = Home()
        self.addCleanup(self.h.cleanup)
        self.h.plugin("alpha", skills=("tdd", "lint"))

    def ok(self, *argv):
        code, out, err = self.h.run(*argv)
        self.assertEqual((code, "Traceback" in err), (0, False), (argv, err[-300:]))
        return out

    def test_a_far_future_transcript_line_is_not_recorded(self):
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, "9999-12-31T10:00:00Z", session="s9"),
                           tool_use("Skill", {"skill": "alpha:lint"}, ago(1))])
        for argv in (("usage",), ("usage",), ("report", "--no-record"), ("report",)):
            self.ok(*argv)
        recs = sm.read_jsonl(self.h.ledger)
        self.assertTrue(recs)
        self.assertEqual([r for r in recs if not r["ts"].startswith(ago(1)[:4])], [])
        self.assertEqual([r["id"] for r in self.h.usage()["items"]], ["alpha:lint"])

    def test_bad_records_already_in_the_ledger_are_skipped_and_counted(self):
        good = {"ts": ago(1), "session": "s1", "project": "", "kind": "skill", "name": "alpha:tdd", "source": "model"}
        bad = [dict(good, ts="9999-12-31T00:00:00Z", kind="session", name="", source=""),  # an older version stored it
               dict(good, ts="0001-01-01T00:00:00Z"), dict(good, ts=12345), dict(good, session=["a"]),
               dict(good, project=["p"]), dict(good, kind=7), dict(good, name={"x": 1}), dict(good, source=None)]
        wt(self.h.ledger, "".join(json.dumps(r) + "\n" for r in [good] + bad))
        before = self.h.ledger.read_bytes()
        st = self.h.usage("--no-record")
        self.assertEqual(st["ledger"]["skipped_lines"], len(bad))
        self.assertEqual([(r["id"], r["uses"]) for r in st["items"]], [("alpha:tdd", 1)])
        self.assertIn("NOTE: %d unreadable ledger line(s) skipped" % len(bad), self.ok("usage", "--no-record"))
        for argv in (("usage",), ("report",), ("report", "--json", "--no-record")):
            self.ok(*argv)
        self.assertEqual(self.h.ledger.read_bytes(), before, "the append-only ledger is never rewritten")

    def test_a_ledger_record_without_a_kind_is_skipped_and_counted(self):
        # a missing key read as "" and passed the text check; usage_stats then added None to a str
        good = {"ts": ago(1), "session": "s1", "project": "", "kind": "skill", "name": "alpha:tdd", "source": "model"}
        kindless = {k: v for k, v in dict(good, name="foo").items() if k != "kind"}
        wt(self.h.ledger, "".join(json.dumps(r) + "\n" for r in (good, kindless)))
        before = self.h.ledger.read_bytes()
        st = self.h.usage("--no-record")
        self.assertEqual(st["ledger"]["skipped_lines"], 1)
        self.assertEqual([(r["id"], r["uses"]) for r in st["items"]], [("alpha:tdd", 1)])
        for argv in (("usage", "--no-record"), ("report", "--no-record"), ("report", "--json", "--no-record"),
                     ("usage",), ("report",)):
            self.ok(*argv)
        self.assertEqual(self.h.ledger.read_bytes(), before, "the append-only ledger is never rewritten")

    # Well-formed times that leave datetime's range once converted to UTC: iso() raised OverflowError
    BEYOND_UTC = ("0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-14:00")

    def test_a_transcript_time_whose_utc_value_is_out_of_range_is_skipped(self):
        for n, ts in enumerate(self.BEYOND_UTC):
            with self.subTest(ts=ts):
                self.h.transcript([user_text("hello", ts, session="u%d" % n),
                                   tool_use("Skill", {"skill": "alpha:tdd"}, ts, session="t%d" % n),
                                   tool_use("Skill", {"skill": "alpha:lint"}, ago(1))], rel="-x-project/e%d.jsonl" % n)
                for argv in (("usage", "--no-record"), ("report", "--no-record"), ("usage",), ("report", "--json")):
                    self.ok(*argv)
                self.assertEqual({r["ts"][:4] for r in sm.read_jsonl(self.h.ledger)}, {ago(1)[:4]})
                self.assertEqual([r["id"] for r in self.h.usage("--no-record")["items"]], ["alpha:lint"])

    def test_a_counter_time_whose_utc_value_is_out_of_range_is_ignored(self):
        for ts in self.BEYOND_UTC:
            with self.subTest(ts=ts):
                wj(self.h.home / ".claude.json", {"skillUsage": {"alpha:tdd": {"usageCount": 5, "lastUsedAt": ts}},
                                                  "pluginUsage": {"alpha@synced": {"usageCount": 3, "lastUsedAt": ts}}})
                for argv in (("usage", "--no-record"), ("usage", "--json", "--no-record"), ("report", "--no-record"),
                             ("report", "--json", "--no-record")):
                    self.ok(*argv)
                st = self.h.usage("--no-record")
                self.assertEqual(st["counters"]["skills"]["alpha:tdd"], {"lifetime_uses": 5, "last_used": None})
                self.assertEqual(st["items"], [])

    def test_transcript_events_without_a_usable_time_are_counted_and_reported(self):
        # dropped before recording, they used to vanish: parse_health showed 3 events, 0 problems, no warning
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, "9999-12-31T10:00:00Z", session="s9"),
                           tool_use("Skill", {"skill": "alpha:tdd"}, "1969-12-31T10:00:00Z", session="s8"),
                           tool_use("Skill", {"skill": "alpha:lint"}, ago(1))])
        st = self.h.usage()
        ph = st["parse_health"]
        self.assertEqual((ph["events"], ph["session_days"]), (3, 3))
        self.assertEqual((ph["skipped_events"], ph["skipped_session_days"]), (2, 2))
        self.assertEqual(len(sm.read_jsonl(self.h.ledger)), 2, "the good event and its session marker")
        warning = [w for w in ph["warnings"] if "skipped" in w]
        self.assertEqual(len(warning), 1, ph["warnings"])
        self.assertIn("2 usage event(s) and 2 session day(s)", warning[0])
        self.assertIn("WARNING: " + warning[0], self.ok("usage", "--no-record"))
        self.assertIn("WARNING: " + warning[0], self.ok("report", "--no-record"))

    def test_a_session_id_that_is_not_text_is_recorded_as_the_files_session(self):
        self.h.transcript([tool_use("Skill", {"skill": "alpha:tdd"}, ago(1), session=["a"])])
        self.assertEqual([(r["id"], r["sessions"]) for r in self.h.usage()["items"]], [("alpha:tdd", 1)])
        self.assertEqual({r["session"] for r in sm.read_jsonl(self.h.ledger)}, {"s1"})
        self.ok("report")

    def test_an_infinite_counter_is_ignored(self):
        wt(self.h.home / ".claude.json",
           '{"skillUsage": {"alpha:tdd": {"usageCount": 1e400, "lastUsedAt": %d}, '
           '"alpha:lint": {"usageCount": NaN, "lastUsedAt": %d}, "lint": {"usageCount": 2, "lastUsedAt": 1e400}}, '
           '"pluginUsage": {"alpha@synced": {"usageCount": 1e400, "lastUsedAt": 1}}}' % (ms_ago(1), ms_ago(1)))
        st = self.h.usage("--no-record")
        self.assertEqual(st["counters"]["status"], "read")
        self.assertEqual(sorted(st["counters"]["skills"]), ["alpha:lint"])
        self.assertEqual(st["counters"]["skills"]["alpha:lint"]["lifetime_uses"], 2)
        self.assertEqual(st["counters"]["plugins"], {})
        for argv in (("usage", "--no-record"), ("report", "--no-record"), ("report", "--json", "--no-record")):
            self.ok(*argv)


if __name__ == "__main__":
    unittest.main()
