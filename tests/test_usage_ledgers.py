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


if __name__ == "__main__":
    unittest.main()
