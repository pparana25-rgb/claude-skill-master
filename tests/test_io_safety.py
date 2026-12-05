"""I/O safety: how the CLI runs git, reads JSON, edits a project's settings, picks default paths
and follows links.

Every test works in temp dirs. Subprocess tests set HOME, USERPROFILE, CLAUDE_CONFIG_DIR and
SKILL_MASTER_HOME to temp paths, and in-process tests always pass --project, so nothing reads or
writes real user state or this checkout.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_skillmaster import SCRIPT, Fixture, sm  # noqa: E402

GIT = shutil.which("git")
BOM = b"\xef\xbb\xbf"
UTF16_BOM = b"\xff\xfe"


def isolated_env(base, **extra):
    """Environment for a CLI subprocess that cannot reach real user state."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "PYTHONUTF8", "PYTHONIOENCODING")}
    home = base / "userhome"
    home.mkdir(parents=True, exist_ok=True)
    env.update({
        "HOME": str(home), "USERPROFILE": str(home), "CLAUDE_CONFIG_DIR": str(home / ".claude"),
        "SKILL_MASTER_HOME": str(base / "sm-home"),
        "GIT_CEILING_DIRECTORIES": str(base),  # never find a repo above the temp dir
    })
    env.update(extra)
    return env


def run_cli(argv, cwd, env, stdin=None):
    proc = subprocess.run([sys.executable, str(SCRIPT)] + [str(x) for x in argv], cwd=str(cwd), env=env,
                          input=None if stdin is None else stdin.encode("utf-8"),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")


def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = sm.main([str(x) for x in argv])
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


class GitProjectRootTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.env = isolated_env(self.base)
        self.flags = ["--claude-home", self.base / "claude", "--state-dir", self.base / "state"]

    def tearDown(self):
        self.tmp.cleanup()

    def git_init(self, path):
        path.mkdir(parents=True, exist_ok=True)
        subprocess.run([GIT, "init", "-q", str(path)], env=self.env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return path

    @unittest.skipUnless(GIT, "git is not installed")
    def test_non_ascii_repo_path_with_a_non_utf8_locale(self):
        # Git prints the path as UTF-8. Text mode decoded it with the locale's code page: on Windows
        # (cp1252) 'José' became 'JosÃ©' and 'Ý' (C3 9D) crashed every command. A C locale with
        # Python's UTF-8 protections off does the same on Linux and macOS.
        repo = self.git_init(self.base / "Ýmir" / "José app")
        env = dict(self.env)
        if os.name != "nt":
            env.update(LC_ALL="C", LANG="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
        code, out, err = run_cli(self.flags + ["paths", "--json"], repo, env)
        self.assertEqual(code, 0, err[-2000:])
        root = json.loads(out)["project_root"]
        self.assertTrue(os.path.isdir(root), root)
        self.assertTrue(os.path.samefile(root, str(repo)))

    @unittest.skipUnless(GIT and os.name == "posix", "needs git and a shell script named git")
    def test_git_planted_in_the_current_directory_does_not_run(self):
        # Windows looks for git.exe in the current directory before PATH (CreateProcess and
        # shutil.which both do), so one committed to a cloned repo would run. A relative PATH entry
        # does the same on POSIX.
        repo = self.git_init(self.base / "repo")
        marker = self.base / "planted-git-ran"
        planted = repo / "git"
        planted.write_text("#!/bin/sh\necho ran > '%s'\necho /\n" % marker)
        planted.chmod(0o755)
        env = dict(self.env, PATH=os.pathsep.join([".", self.env.get("PATH", "")]))
        code, out, err = run_cli(self.flags + ["paths", "--json"], repo, env)
        self.assertEqual(code, 0, err[-2000:])
        self.assertFalse(marker.exists(), "the git planted in the current directory ran")
        self.assertTrue(os.path.samefile(json.loads(out)["project_root"], str(repo)))

    def test_find_git_ignores_the_current_directory_and_relative_path_entries(self):
        name = "git.exe" if os.name == "nt" else "git"
        cwd, bindir = self.base / "cwd", self.base / "bin"
        for d in (cwd, cwd / "rel", bindir):
            d.mkdir(parents=True)
            exe = d / name
            exe.write_bytes(b"")
            exe.chmod(0o755)
        found = sm.find_git(path=os.pathsep.join([".", "", "rel", str(cwd), str(bindir)]), cwd=str(cwd))
        self.assertIsNotNone(found)
        self.assertTrue(os.path.isabs(found), found)
        self.assertTrue(os.path.samefile(found, str(bindir / name)))
        self.assertIsNone(sm.find_git(path=os.pathsep.join([".", "rel", str(cwd)]), cwd=str(cwd)))

    @unittest.skipUnless(GIT, "git is not installed")
    def test_git_runs_by_its_full_path(self):
        calls = []

        def fake_run(argv, **kw):
            calls.append(list(argv))
            return subprocess.CompletedProcess(argv, 128, b"", b"")

        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sm.subprocess, "run", fake_run):
            sm.find_project_root()
        self.assertTrue(calls, "git was not run")
        self.assertTrue(os.path.isabs(calls[0][0]), calls[0])

    @unittest.skipUnless(GIT, "git is not installed")
    def test_unusable_git_output_falls_back_to_the_current_directory(self):
        for result in (subprocess.CompletedProcess([], 0, b"\n", b""),
                       subprocess.CompletedProcess([], 0, b"/no/such/dir\n", b""),
                       subprocess.CompletedProcess([], 0, None, b"")):  # what a failed reader thread leaves
            env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(sm.subprocess, "run", lambda *a, **k: result):
                self.assertEqual(sm.find_project_root(), Path.cwd().resolve())


class ByteOrderMarkTests(unittest.TestCase):
    """Claude Code drops a UTF-8 BOM from settings files and plugin.json, and also reads settings saved
    as UTF-16LE with a BOM (Windows PowerShell 5.1's > and Out-File). It cannot parse a plugin's
    hooks.json or .mcp.json that starts with a BOM (`claude plugin validate`)."""

    def setUp(self):
        self.fx = Fixture()
        self.acct = self.fx.home / "plugins" / "synced" / "acct"
        self.settings = self.fx.project / ".claude" / "settings.json"

    def tearDown(self):
        self.fx.cleanup()

    def plugins(self):
        return {p["name"]: p for p in sm.build_inventory(self.fx.ctx())["plugins"]}

    def test_plugin_json_with_a_bom_keeps_its_manifest_name(self):
        pj = self.acct / "p2" / ".claude-plugin" / "plugin.json"
        pj.write_bytes(BOM + pj.read_bytes())
        ps = self.plugins()
        self.assertEqual(sorted(ps), ["alpha", "beta", "gamma"])
        self.assertFalse(ps["beta"]["enabled"], "the project's beta@synced: false applies")

    def test_project_settings_with_a_utf8_bom_are_read(self):
        self.settings.write_bytes(BOM + b'{"enabledPlugins": {"gamma@synced": false}}')
        self.assertFalse(self.plugins()["gamma"]["enabled"])

    def test_project_settings_in_utf16le_with_a_bom_are_read(self):
        self.settings.write_bytes(UTF16_BOM + '{"enabledPlugins": {"gamma@synced": false}}'.encode("utf-16-le"))
        self.assertFalse(self.plugins()["gamma"]["enabled"])

    def test_feedback_line_after_a_bom_is_listed(self):
        recs = [{"ts": "2026-12-01T00:00:00Z", "skill": "alpha:tdd", "verdict": "wrong", "note": "first"},
                {"ts": "2026-12-02T00:00:00Z", "skill": "alpha:tdd", "verdict": "wrong", "note": "second"}]
        self.fx.state.mkdir(parents=True, exist_ok=True)
        (self.fx.state / "feedback.jsonl").write_bytes(BOM + "".join(json.dumps(r) + "\n" for r in recs).encode("utf-8"))
        code, out = self.fx.run("feedback", "list", "--json")
        self.assertEqual([r["note"] for r in json.loads(out)], ["first", "second"])

    def test_project_disable_edits_settings_with_a_bom_and_writes_plain_utf8(self):
        text = '{"enabledPlugins": {"beta@synced": false}}\n'
        for raw in (BOM + text.encode("utf-8"), UTF16_BOM + text.encode("utf-16-le")):
            self.settings.write_bytes(raw)
            code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
            self.assertEqual(code, 0, out)
            self.assertNotIn("\ufeff", out, "the diff shows the same text the JSON was parsed from")
            data = self.settings.read_bytes()
            self.assertFalse(data.startswith(BOM) or data.startswith(UTF16_BOM))
            self.assertEqual(json.loads(data.decode("utf-8")),
                             {"enabledPlugins": {"beta@synced": False, "gamma@synced": False}})

    def test_hooks_and_mcp_files_with_a_bom_load_nothing_and_are_flagged(self):
        p1 = self.acct / "p1"
        for f in (p1 / "hooks" / "hooks.json", p1 / ".mcp.json"):
            f.write_bytes(BOM + f.read_bytes())
        alpha = self.plugins()["alpha"]
        self.assertEqual(alpha["hooks"], [])
        self.assertEqual(alpha["mcp_servers"], [])
        self.assertTrue(any("hooks.json" in i and "BOM" in i for i in alpha["issues"]), alpha["issues"])
        self.assertTrue(any(".mcp.json" in i and "BOM" in i for i in alpha["issues"]), alpha["issues"])
        code, out = self.fx.run("report", "--json", "--no-record")
        rep = json.loads(out)
        self.assertIn("alpha@synced", {x["id"] for x in rep["issues"]})
        self.assertGreaterEqual({r["plugin"]: r for r in rep["plugins"]}["alpha"]["issues"], 2)
        code, out = self.fx.run("report", "--no-record")
        self.assertIn("alpha@synced: ", out)

    def test_plain_files_still_load_and_raise_no_issue(self):
        alpha = self.plugins()["alpha"]
        self.assertEqual([h["event"] for h in alpha["hooks"]], ["SessionStart"])
        self.assertEqual([m["name"] for m in alpha["mcp_servers"]], ["docs"])
        self.assertEqual(alpha["issues"], [])


if __name__ == "__main__":
    unittest.main()
