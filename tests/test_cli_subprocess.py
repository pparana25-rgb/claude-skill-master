"""Runs the CLI as a real subprocess with pipes, the way Claude Code's Bash tool does.

On Windows a pipe's default encoding is the ANSI code page (usually cp1252), so
non-ASCII skill descriptions or feedback notes can crash or garble output there.
Elsewhere the test imitates that by setting PYTHONIOENCODING=cp1252.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "skill-master" / "scripts" / "skillmaster.py"
DESC = "Résumé builder — turns notes → PDF ✓ 日本語 too"


class SubprocessCLITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.home = base / "claude home"  # a space, as in many Windows user names
        cls.project = base / "project"
        cls.state = base / "state"
        acct = cls.home / "plugins" / "synced" / "acct"
        plugin = acct / "p1"
        (plugin / ".claude-plugin").mkdir(parents=True)
        (acct / "manifest.json").write_text(json.dumps({"plugins": [{"name": "p1"}]}), encoding="utf-8")
        (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "uni"}), encoding="utf-8")
        skill = plugin / "skills" / "resume" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: resume\ndescription: %s\n---\n# Résumé\n\nBody.\n" % DESC, encoding="utf-8")
        cls.project.mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_cli(self, *argv, stdin=None):
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
        if os.name != "nt":
            env["PYTHONIOENCODING"] = "cp1252"
        cmd = [sys.executable, str(SCRIPT), "--claude-home", str(self.home), "--project", str(self.project),
               "--state-dir", str(self.state)] + list(argv)
        proc = subprocess.run(cmd, input=None if stdin is None else stdin.encode("utf-8"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")

    def test_non_ascii_descriptions_print_through_a_pipe(self):
        for argv in (["inventory", "--items"], ["report", "--no-record"], ["overlaps"], ["paths"]):
            code, _, err = self.run_cli(*argv)
            self.assertEqual(code, 0, "%s failed:\n%s" % (argv, err[-1500:]))
        code, out, err = self.run_cli("search", "resume builder")
        self.assertEqual(code, 0, err[-1500:])
        self.assertIn("uni:resume", out)
        self.assertIn("Résumé", out)

    def test_non_ascii_feedback_note_round_trips_via_stdin(self):
        code, _, err = self.run_cli("feedback", "add", "--skill", "uni:resume", "--verdict", "helpful",
                                    "--agent", "tester", "--stdin", stdin="Funcionó — gracias ✓\n")
        self.assertEqual(code, 0, err[-1500:])
        # Check the ledger itself: a cp1252 stdin read followed by a cp1252 print
        # round-trips mojibake invisibly, so the printed output alone proves nothing.
        ledger = (self.state / "feedback.jsonl").read_text(encoding="utf-8")
        self.assertIn("Funcionó — gracias ✓", ledger)
        code, out, err = self.run_cli("feedback", "list")
        self.assertEqual(code, 0, err[-1500:])
        self.assertIn("Funcionó — gracias ✓", out)


if __name__ == "__main__":
    unittest.main()
