"""Redaction on the paths around the redactor: where a long text is cut, section headings, the diff that
project-disable prints, and .mcp.json arguments that a shell reads.

Every secret here is made up. Subprocess tests set HOME, USERPROFILE, CLAUDE_CONFIG_DIR and SKILL_MASTER_HOME
to temp paths (isolated_env), so nothing reads or writes real user state.
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_io_safety import isolated_env, run_cli  # noqa: E402
from test_skillmaster import sm  # noqa: E402

PW = "Zq7SECRETpw9"
TAILS = [  # a secret, or a placeholder or variable that must stay one, for a cut to fall inside
    "postgres://app:%s@db.internal:5432/x and more" % PW,
    '--password "correct horse battery %s" -v' % PW,
    "password=%s trailing words" % PW,
    "export API_TOKEN=$(mytool login --user bob --password %s) next" % PW,
    "Authorization: Bearer %sabcdef next" % PW,
    "curl -u admin:%s https://x" % PW,
    "mail bob.builder@example.com now",
    "password: <placeholder> trailing",
    "Authorization: Bearer $TOKEN_VARIABLE_NAME more",
    "https://x-access-token:${GITHUB_TOKEN}@github.com/o/r.git",
    "x [--token TOKEN] [-u USER:PASS] y",
]
LEAKED = (PW, "correct horse", "bob.builder@example.com")


class CutTests(unittest.TestCase):
    def test_a_ledger_field_never_holds_a_secret_cut_in_two(self):
        """sanitize() joins whitespace before anything is cut, redacts the text with what follows the cut, and
        leaves no [redacted] divided by its own cap: the stored field is what `feedback list` prints."""
        for tail in TAILS:
            for pad in range(0, 64, 3):
                for spaces in (1, 3400):  # a run of whitespace that joining shrinks to one space
                    text = "w" * pad + " " * spaces + "ab " * 190 + tail
                    for cap in (600, 200, 80):
                        with self.subTest(tail=tail, pad=pad, spaces=spaces, cap=cap):
                            out = sm.sanitize(text, cap)
                            self.assertLessEqual(len(out), cap)
                            for secret in LEAKED:
                                self.assertNotIn(secret, out)
                            self.assertEqual(sm.redact(out), out)
                            self.assertEqual(sm.sanitize(out, cap), out)

    def test_a_secret_far_into_a_long_text_is_redacted_where_it_is_kept(self):
        note = "note " + " " * 3368 + "postgres://app:%s@db.internal:5432/x and more text after it" % PW
        self.assertEqual(sm.sanitize(note, 600), "note postgres://app:[redacted]@db.internal:5432/x and more text after it")
        for size in (sm.MAX_FILE_CHARS - 40, sm.MAX_FILE_CHARS + 5000):
            text = "x " * (size // 2) + "postgres://app:%s@db" % PW
            for out in (sm.shown(text, None), sm.shown(text, 240, long_tokens=True), sm.sanitize(text, 4000)):
                self.assertNotIn(PW, out)

    def test_one_long_secret_at_the_start_is_redacted_whole(self):
        out = sm.sanitize("TOKEN=" + "a1" * 140000 + " postgres://app:%s@db tail" % PW, 600)
        self.assertNotIn(PW, out)
        self.assertTrue(out.startswith("TOKEN=[redacted]"), out[:40])


    def test_a_secret_across_a_cut_is_never_shown_in_part(self):
        """A text past the read limit, or past what redact_argument() reads, is cut before it is redacted: a URL
        cut inside its password has no '@' left, so the piece alone would keep the password's start. The piece
        redacted with what follows the cut shows where it went wrong."""
        url = " postgres://app:%s@db.internal/x tail" % PW
        flag = ' --password "correct horse %s" -v' % PW
        for tail in (url, flag):
            for back in (12, 22, 33):
                with self.subTest(tail=tail, back=back):
                    out = sm.shown("x" * (sm.MAX_FILE_CHARS - back) + tail, None)
                    self.assertNotIn("Zq7S", out)
                    self.assertNotIn("horse", out)
                    short = sm.MCP_TARGET_CHARS * 4 + 1000
                    out = sm.redact_argument("x" * (short - back) + tail + " y" * 30000)
                    self.assertNotIn("Zq7S", out)
                    self.assertEqual(sm.redact_argument(out), out)


class OutputPathTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home, self.project, self.state = self.base / "claude", self.base / "project", self.base / "state"
        for d in (self.home, self.project, self.state):
            d.mkdir(parents=True)
        self.env = isolated_env(self.base)

    def cli(self, *argv, stdin=None):
        return run_cli(["--claude-home", self.home, "--project", self.project, "--state-dir", self.state] + list(argv),
                       self.base, self.env, stdin=stdin)

    def test_section_headings_are_redacted_as_descriptions_are(self):
        skill = self.home / "skills" / "deploy-notes" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: deploy-notes\ndescription: Deploy the staging stack\n---\n# Deploy notes\n\n"
                         "## Contact jane.roe@example.com before a production deploy\n\n"
                         "Ask the release owner for approval first.\n", encoding="utf-8")
        code, out, err = self.cli("search", "--stdin", stdin="release owner approval")
        self.assertEqual(code, 0, err)
        self.assertIn("deploy-notes", out)
        self.assertIn("Contact [redacted] before", out)
        code, out, err = self.cli("search", "--json", "--stdin", stdin="release owner approval")
        self.assertEqual(code, 0, err)
        self.assertNotIn("jane.roe@example.com", out)
        code, out, err = self.cli("inventory", "--save")
        self.assertEqual(code, 0, err)
        saved = (self.state / "inventory.json").read_text(encoding="utf-8")
        self.assertNotIn("jane.roe@example.com", saved)
        self.assertIn("Contact [redacted] before a production deploy", saved)

    def test_descriptions_and_when_to_use_are_redacted(self):
        skill = self.home / "skills" / "mailer" / "SKILL.md"
        skill.parent.mkdir(parents=True)
        skill.write_text("---\nname: mailer\ndescription: Mail bob.builder@example.com password=%s\n"
                         "when_to_use: when token=%s is set\n---\nbody\n" % (PW, PW), encoding="utf-8")
        cmd = self.home / "commands" / "rotate.md"
        cmd.parent.mkdir(parents=True)
        cmd.write_text("Run with --api-key %s now\n" % PW, encoding="utf-8")
        item = sm.make_item(skill, "skill")
        self.assertEqual(item["description"], "Mail [redacted] password=[redacted]")
        self.assertEqual(item["when_to_use"], "when token=[redacted] is set")
        self.assertEqual(sm.make_item(cmd, "command")["description"], "Run with --api-key [redacted] now")
        code, out, err = self.cli("inventory", "--json")
        self.assertEqual(code, 0, err)
        self.assertIn("mailer", out)
        for secret in LEAKED:
            self.assertNotIn(secret, out)

    def test_a_long_opaque_string_in_a_hook_command_is_redacted(self):
        root = self.base / "plugin"
        (root / "hooks").mkdir(parents=True)
        (root / "hooks" / "hooks.json").write_text(json.dumps({"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "deploy.sh Zq7SECRETpw9abcdefghijABCDEFGHIJ1234"}]}]}}), encoding="utf-8")
        hooks = sm._plugin_hooks(root, {})[0]
        self.assertEqual(hooks[0]["commands"], ["deploy.sh [redacted]"])

    def test_project_disable_redacts_a_secret_on_the_plugin_key_line(self):
        settings = self.project / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text('{"enabledPlugins": {"demo@synced": true}, "env": {"API_TOKEN": "%s"}}\n' % PW,
                            encoding="utf-8")
        code, out, err = self.cli("project-disable", "demo@synced", "--project-dir", self.project)
        self.assertEqual(code, 0, err)
        self.assertNotIn(PW, out)
        self.assertIn('"demo@synced": false', out)
        self.assertIn('"API_TOKEN": [redacted]', out)

    def test_project_disable_redacts_the_lines_around_enabled_plugins(self):
        settings = self.project / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text('{\n  "env": {\n    "API_TOKEN": "%s"\n  },\n  "enabledPlugins": {\n'
                            '    "demo@synced": true\n  }\n}\n' % PW, encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.project)], check=False, env=self.env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        code, out, err = self.cli("project-disable", "demo@synced", "--project-dir", self.project)
        self.assertEqual(code, 0, err)
        self.assertNotIn(PW, out)
        self.assertIn('"API_TOKEN": [redacted]', out)
        self.assertIn('-    "demo@synced": true', out)
        self.assertIn('+    "demo@synced": false', out)


class McpArgumentTests(unittest.TestCase):
    def target(self, command, args):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, ".mcp.json").write_text(json.dumps({"mcpServers": {"s": {"command": command, "args": args}}}),
                                              encoding="utf-8")
            return sm._plugin_mcp(Path(tmp), {})[0]["target"]

    def test_a_long_argument_is_read_from_its_start_only(self):
        arg = "--token=" + "a" * 300000
        out = self.target("node", ["server.js", arg])
        self.assertEqual(out, "node server.js --token=[redacted]")
        out = self.target("node", ["server.js", "x" * 3000 + " password=" + PW])
        self.assertNotIn(PW, out)

    def test_a_long_opaque_string_in_an_argument_is_redacted(self):
        out = self.target("node", ["server.js", "Zq7SECRETpw9abcdefghijABCDEFGHIJ1234"])
        self.assertEqual(out, "node server.js [redacted]")
        out = self.target("npx", ["srv", "--password", "-" + PW])
        self.assertEqual(out, "npx srv --password [redacted]")


if __name__ == "__main__":
    unittest.main()
