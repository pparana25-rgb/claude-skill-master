"""I/O safety: how the CLI runs git, reads JSON, edits a project's settings, picks default paths
and follows links.

Every test works in temp dirs. Subprocess tests set HOME, USERPROFILE, CLAUDE_CONFIG_DIR and
SKILL_MASTER_HOME to temp paths, and in-process tests always pass --project, so nothing reads or
writes real user state or this checkout.
"""
import _pyio
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_skillmaster import SCRIPT, Fixture, skill, sm, w, wj  # noqa: E402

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


def try_symlink(target, link, is_dir=False):
    """Create a symlink; False where the OS or account cannot (e.g. Windows without the privilege)."""
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(str(target), str(link), target_is_directory=is_dir)
    except (OSError, NotImplementedError):
        return False
    return True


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
        # Run from a subfolder: a mangled path fails the existence check and falls back to the current
        # directory, which only equals the repo root when the run starts there.
        repo = self.git_init(self.base / "Ýmir" / "José app")
        (repo / "sub").mkdir()
        env = dict(self.env)
        if os.name != "nt":
            env.update(LC_ALL="C", LANG="C", PYTHONCOERCECLOCALE="0", PYTHONUTF8="0")
        code, out, err = run_cli(self.flags + ["paths", "--json"], repo / "sub", env)
        self.assertEqual(code, 0, err[-2000:])
        root = json.loads(out)["project_root"]
        self.assertTrue(os.path.isdir(root), root)
        self.assertTrue(os.path.samefile(root, str(repo)), root)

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

    @unittest.skipUnless(GIT and os.name == "posix", "needs git and a shell script named git")
    def test_git_planted_where_a_relative_path_entry_points_does_not_run(self):
        # PATH="bin:$PATH" is a common setup; in a cloned repo, bin/ is the repo's own
        repo = self.git_init(self.base / "repo")
        marker = self.base / "planted-git-ran"
        for d in ("bin", "tools/bin", "bin2"):
            planted = repo / d / "git"
            planted.parent.mkdir(parents=True)
            planted.write_text("#!/bin/sh\necho ran > '%s'\necho /\n" % marker)
            planted.chmod(0o755)
        (repo / "sub").mkdir()
        for entries in (["bin"], ["tools/bin"], ["./bin2"], ["../bin"]):
            with self.subTest(path=entries):
                if marker.exists():
                    marker.unlink()
                env = dict(self.env, PATH=os.pathsep.join(entries + [self.env.get("PATH", "")]))
                cwd = repo / "sub" if entries == ["../bin"] else repo
                code, out, err = run_cli(self.flags + ["paths", "--json"], cwd, env)
                self.assertEqual(code, 0, err[-2000:])
                self.assertFalse(marker.exists(), "the git planted at %s ran" % entries[0])
                self.assertTrue(os.path.samefile(json.loads(out)["project_root"], str(repo)))

    def test_find_git_ignores_the_current_directory_and_relative_path_entries(self):
        name = "git.exe" if os.name == "nt" else "git"
        cwd, bindir = self.base / "cwd", self.base / "bin"
        for d in (cwd, cwd / "rel", bindir):
            d.mkdir(parents=True)
            exe = d / name
            exe.write_bytes(b"")
            exe.chmod(0o755)
        old = os.getcwd()
        os.chdir(str(cwd))  # where the relative entries point, as when the CLI runs in a cloned repo
        try:
            found = sm.find_git(path=os.pathsep.join([".", "", "rel", str(cwd), str(bindir)]), cwd=str(cwd))
            missing = sm.find_git(path=os.pathsep.join([".", "rel", str(cwd)]), cwd=str(cwd))
        finally:
            os.chdir(old)
        self.assertIsNotNone(found)
        self.assertTrue(os.path.isabs(found), found)
        self.assertTrue(os.path.samefile(found, str(bindir / name)))
        self.assertIsNone(missing)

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


class ProjectDisableScopeTests(unittest.TestCase):
    """project-disable may only edit one project's .claude/settings.json, never the user-wide file."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.home = self.base / "home"
        self.user_settings = self.home / ".claude" / "settings.json"
        wj(self.user_settings, {"model": "opus", "enabledPlugins": {"kept@synced": False}})
        self.before = self.user_settings.read_bytes()

    def tearDown(self):
        self.tmp.cleanup()

    def project_disable(self, project, *argv, **kw):
        # --project is always given, so a missing refusal can never write into this checkout
        return run_main(["--claude-home", kw.get("claude_home") or self.home / ".claude", "--project", project,
                         "--state-dir", self.base / "state", "project-disable"] + list(argv))

    def test_refuses_the_home_directory(self):
        with mock.patch.object(sm.Path, "home", return_value=self.home):
            for argv in (["x@synced"], ["x@synced", "--apply"], ["kept@synced", "--revert", "--apply"],
                         ["x@synced", "--apply", "--project-dir", self.home]):
                code, out, err = self.project_disable(self.home, *argv)
                self.assertEqual(code, 2, (argv, out, err))
                self.assertIn("home folder", err)
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.home)}):
                code, out, err = run_main(["--claude-home", self.home / ".claude", "--state-dir", self.base / "state",
                                           "project-disable", "x@synced", "--apply"])
                self.assertEqual(code, 2, out + err)
        self.assertEqual(self.user_settings.read_bytes(), self.before)

    def test_refuses_a_directory_that_holds_the_claude_config_dir(self):
        cfg = self.base / "work" / "claude-config"  # e.g. CLAUDE_CONFIG_DIR=<work>/claude-config
        wj(cfg / "settings.json", {})
        for proj in (self.base / "work", self.base):
            code, out, err = self.project_disable(proj, "x@synced", "--apply", claude_home=cfg)
            self.assertEqual(code, 2, (proj, out, err))
            self.assertFalse((proj / ".claude" / "settings.json").exists())

    def test_cli_started_in_the_home_folder_refuses(self):
        # The reported case: Claude Code started in the home folder, which is not a git repo, and the
        # agent runs the documented `project-disable <key> --apply` without a project path.
        env = isolated_env(self.base, HOME=str(self.home), USERPROFILE=str(self.home),
                           CLAUDE_CONFIG_DIR=str(self.home / ".claude"))
        code, out, err = run_cli(["--state-dir", self.base / "state", "project-disable", "x@synced", "--apply"],
                                 self.home, env)
        self.assertEqual(code, 2, out + err)
        self.assertEqual(self.user_settings.read_bytes(), self.before)

    def test_refuses_a_symlinked_claude_dir(self):
        proj, elsewhere = self.base / "repo", self.base / "elsewhere"
        proj.mkdir()
        wj(elsewhere / "settings.json", {"enabledPlugins": {}})
        if not try_symlink(elsewhere, proj / ".claude", is_dir=True):
            self.skipTest("cannot create symlinks here")
        before = (elsewhere / "settings.json").read_bytes()
        code, out, err = self.project_disable(proj, "x@synced", "--apply")
        self.assertEqual(code, 2, out + err)
        self.assertIn("symlink", err)
        self.assertEqual((elsewhere / "settings.json").read_bytes(), before)

    def test_refuses_a_symlinked_settings_file(self):
        proj, dotfiles = self.base / "repo", self.base / "dotfiles" / "settings.json"
        wj(dotfiles, {"enabledPlugins": {}})
        if not try_symlink(dotfiles, proj / ".claude" / "settings.json"):
            self.skipTest("cannot create symlinks here")
        before = dotfiles.read_bytes()
        code, out, err = self.project_disable(proj, "x@synced", "--apply")
        self.assertEqual(code, 2, out + err)
        self.assertTrue((proj / ".claude" / "settings.json").is_symlink(), "the link was replaced by a file")
        self.assertEqual(dotfiles.read_bytes(), before)

    def test_refuses_a_project_dir_that_does_not_exist(self):
        code_dir = self.base / "code"
        code_dir.mkdir()
        typo = code_dir / "wheelhose"
        code, out, err = self.project_disable(code_dir, "x@synced", "--project-dir", typo, "--apply")
        self.assertEqual(code, 2, out + err)
        self.assertFalse(typo.exists(), "a mistyped project dir was created")

    def test_still_writes_a_real_project_and_says_commit_only_in_a_repo(self):
        proj = self.base / "code" / "repo"
        proj.mkdir(parents=True)
        code, out, err = self.project_disable(proj, "x@synced", "--apply")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads((proj / ".claude" / "settings.json").read_text(encoding="utf-8")),
                         {"enabledPlugins": {"x@synced": False}})
        self.assertNotIn("commit it", out)
        (proj / ".git").mkdir()
        code, out, err = self.project_disable(proj, "y@synced", "--apply")
        self.assertEqual(code, 0, err)
        self.assertIn("commit it", out)


class ProjectDisableWriteTests(unittest.TestCase):
    """project-disable changes only the enabledPlugins keys it was asked to, and nothing on a no-op."""

    def setUp(self):
        self.fx = Fixture()
        self.settings = self.fx.project / ".claude" / "settings.json"

    def tearDown(self):
        self.fx.cleanup()

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX")
    def test_keeps_the_file_mode(self):
        self.settings.chmod(0o664)
        code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertIn("written", out)
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o664)

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX")
    def test_a_new_file_gets_the_umask_default_mode(self):
        self.settings.unlink()
        old = os.umask(0o022)
        try:
            self.fx.run("project-disable", "gamma@synced", "--apply")
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o644)

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX")
    def test_files_in_the_state_dir_stay_owner_only(self):
        # only the project's settings file is meant for others to read: inventory.json and report
        # snapshots keep mkstemp's 0600 whatever the umask
        old = os.umask(0o022)
        try:
            self.fx.run("inventory", "--save")
            self.fx.run("report", "--save", "--no-record")
        finally:
            os.umask(old)
        saved = [p for p in self.fx.state.rglob("*.json")]
        self.assertTrue(any(p.name == "inventory.json" for p in saved) and len(saved) >= 2, saved)
        self.assertEqual({p.name: stat.S_IMODE(p.stat().st_mode) for p in saved},
                         {p.name: 0o600 for p in saved})

    def test_keeps_indentation_key_order_and_final_newline(self):
        for indent, end in ((4, "\n"), ("\t", "\n"), (2, "")):
            data = {"model": "opus", "enabledPlugins": {"beta@synced": False}, "permissions": {"allow": ["Bash(ls)"]}}
            self.settings.write_text(json.dumps(data, indent=indent) + end, encoding="utf-8")
            code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
            data["enabledPlugins"]["gamma@synced"] = False
            self.assertEqual(self.settings.read_text(encoding="utf-8"), json.dumps(data, indent=indent) + end, repr(indent))
            changed = [x for x in out.splitlines() if x.startswith(("+", "-")) and not x.startswith(("+++", "---"))]
            self.assertTrue(changed and all("@synced" in x for x in changed), changed)

    def test_diff_of_a_file_without_a_final_newline_keeps_lines_apart(self):
        self.settings.write_text('{"enabledPlugins": {"beta@synced": false}}', encoding="utf-8")
        code, out = self.fx.run("project-disable", "gamma@synced")
        self.assertIn('-{"enabledPlugins": {"beta@synced": false}}\n'
                      '+{"enabledPlugins": {"beta@synced": false, "gamma@synced": false}}\n', out)

    # A hand-formatted file: inline arrays and objects, a \u escape and 1e3, which json.dumps would rewrite
    HAND = ('{\n'
            '  "permissions": {\n'
            '    "allow": ["Bash(npm test)", "Read"],\n'
            '    "deny": []\n'
            '  },\n'
            '  "statusLine": {"type": "command", "command": "~/bin/status"},\n'
            '  "env": {\n'
            '    "GREETING": "caf\\u00e9",\n'
            '    "RATIO": 1e3\n'
            '  }%s\n'
            '}\n')
    MEMBER = ',\n  "enabledPlugins": {\n    %s\n  }'

    def test_only_the_enabled_plugins_member_changes_in_a_hand_formatted_file(self):
        one = self.HAND % (self.MEMBER % '"a@b": true')
        cases = [  # (file, argv, the file afterwards)
            (one, ["c@d"], self.HAND % (self.MEMBER % '"a@b": true,\n    "c@d": false')),
            (one, ["a@b"], self.HAND % (self.MEMBER % '"a@b": false')),
            (one, ["a@b", "--revert"], self.HAND % ""),
            (self.HAND % "", ["c@d"], self.HAND % (self.MEMBER % '"c@d": false')),
            ('{"model": "opus", "enabledPlugins": {"a@b": true}, "x": [1,2]}\n', ["c@d"],
             '{"model": "opus", "enabledPlugins": {"a@b": true, "c@d": false}, "x": [1,2]}\n'),
            ('{"enabledPlugins": {"a@b": false}, "x": [1,2]}', ["a@b", "--revert"], '{"x": [1,2]}'),
            ('{"x": [1,2], "enabledPlugins": {"a@b": false}}', ["a@b", "--revert"], '{"x": [1,2]}'),
            ('{\n  "enabledPlugins": {"a@b": false}\n}\n', ["a@b", "--revert"], '{}\n'),
            ('{}\n', ["c@d"], '{\n  "enabledPlugins": {\n    "c@d": false\n  }\n}\n'),
        ]
        for text, argv, expected in cases:
            with self.subTest(text=text, argv=argv):
                self.settings.write_text(text, encoding="utf-8")
                code, out = self.fx.run("project-disable", *argv)
                self.assertEqual(self.settings.read_text(encoding="utf-8"), text, "a dry run writes nothing")
                code, out = self.fx.run("project-disable", *(argv + ["--apply"]))
                self.assertEqual(code, 0, out)
                self.assertEqual(self.settings.read_text(encoding="utf-8"), expected)
                self.assertNotIn("rewritten", out)

    def test_a_duplicated_enabled_plugins_member_falls_back_to_a_full_rewrite(self):
        self.settings.write_text('{"enabledPlugins": {"a@b": true}, "x": 1, "enabledPlugins": {"c@d": false}}\n',
                                 encoding="utf-8")
        code, out = self.fx.run("project-disable", "c@d", "--revert", "--apply")
        self.assertIn("the whole file is rewritten", out)
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), {"x": 1})

    def test_a_key_with_a_line_break_is_refused(self):
        # `$` also matches before a final newline: 'evil@x\n' was written into the shared file
        before = self.settings.read_bytes()
        for key in ("evil@x\n", "evil@x\r\n", "\nevil@x", "evil@x\n\n"):
            with self.subTest(key=key):
                code, out, err = run_main(["--claude-home", self.fx.home, "--project", self.fx.project, "--state-dir",
                                           self.fx.state, "project-disable", key, "--apply"])
                self.assertEqual(code, 2)
                self.assertIn("bad plugin key", err)
                self.assertEqual(self.settings.read_bytes(), before)

    def test_keeps_crlf_line_endings(self):
        data = {"model": "opus", "enabledPlugins": {"beta@synced": False}}
        self.settings.write_bytes((json.dumps(data, indent=2) + "\n").replace("\n", "\r\n").encode("utf-8"))
        code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertIn("written", out)
        raw = self.settings.read_bytes()
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"), raw)
        self.assertGreater(raw.count(b"\r\n"), 3)
        self.assertIs(json.loads(raw.decode("utf-8"))["enabledPlugins"]["gamma@synced"], False)

    def test_lf_settings_stay_lf_where_the_platform_newline_is_crlf(self):
        # _pyio's text layer honours os.linesep, so this imitates Windows' text mode on any OS
        def fdopen(fd, *a, **k):
            return _pyio.open(fd, *a, **k)

        with mock.patch.object(sm.os, "fdopen", fdopen), mock.patch.object(os, "linesep", "\r\n"):
            code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertIn("written", out)
        raw = self.settings.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertIs(json.loads(raw.decode("utf-8"))["enabledPlugins"]["gamma@synced"], False)

    def test_no_op_writes_nothing(self):
        # --revert of a key that is not set, with no settings file: nothing is created
        shutil.rmtree(str(self.fx.project / ".claude"))
        code, out = self.fx.run("project-disable", "gamma@synced", "--revert", "--apply")
        self.assertEqual(code, 0)
        self.assertIn("no change", out)
        self.assertFalse((self.fx.project / ".claude").exists())
        # a key that is already off, in a file json.dumps would format differently: left byte for byte
        raw = b'{\n    "enabledPlugins": {"gamma@synced": false},\n    "model": "opus"\n}\n'
        self.settings.parent.mkdir()
        self.settings.write_bytes(raw)
        for argv in (["gamma@synced", "--apply"], ["other@synced", "--revert", "--apply"]):
            code, out = self.fx.run("project-disable", *argv)
            self.assertIn("no change", out)
            self.assertEqual(self.settings.read_bytes(), raw, argv)

    def test_a_concurrent_edit_is_not_overwritten(self):
        concurrent = {"enabledPlugins": {"beta@synced": False, "other@synced": False}}
        real_diff = sm.difflib.unified_diff

        def diff_while_someone_else_writes(*a, **k):  # runs after the read and before the write
            self.settings.write_text(json.dumps(concurrent), encoding="utf-8")
            return real_diff(*a, **k)

        with mock.patch.object(sm.difflib, "unified_diff", diff_while_someone_else_writes):
            with self.assertRaises(SystemExit):
                self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertEqual(json.loads(self.settings.read_text(encoding="utf-8")), concurrent)
        self.assertFalse(self.settings.with_name("settings.json.lock").exists(), "the lock was left behind")

    def test_another_runs_lock_blocks_the_write(self):
        lock = self.settings.with_name("settings.json.lock")
        lock.mkdir()
        before = self.settings.read_bytes()
        err = io.StringIO()
        with mock.patch.object(sm, "_LOCK_WAIT", 0.2), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as cm:
                self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("locked by another run", err.getvalue())
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertTrue(lock.is_dir(), "another run's lock was removed")
        lock.rmdir()
        code, out = self.fx.run("project-disable", "gamma@synced", "--apply")
        self.assertIn("written", out)
        self.assertFalse(lock.exists(), "the lock was left behind")

    @unittest.skipUnless(os.name == "posix", "Windows refuses to replace a file another process has open, so "
                                             "there a parallel run can also stop with an OS error")
    def test_parallel_applies_lose_no_update(self):
        # Two runs started together both read the file before either wrote. Each passed its re-read
        # check, and the second write dropped the first run's key (8 of 40 trials without the lock).
        env = isolated_env(Path(self.fx.tmp.name))
        for trial in range(12):
            self.settings.write_text('{\n  "enabledPlugins": {}\n}\n', encoding="utf-8")
            procs = [(key, subprocess.Popen(
                [sys.executable, str(SCRIPT), "--claude-home", str(self.fx.home), "--state-dir", str(self.fx.state),
                 "--project", str(self.fx.project), "project-disable", key, "--apply"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)) for key in ("a@x", "b@x")]
            runs = [(key, p.communicate(timeout=120)[1].decode("utf-8", "replace"), p.returncode) for key, p in procs]
            kept = json.loads(self.settings.read_text(encoding="utf-8")).get("enabledPlugins", {})
            for key, err, code in runs:
                if code == 0:
                    self.assertIn(key, kept, "trial %d: a run reported success but its key is gone" % trial)
                else:  # the later run may stop instead, but only safely
                    self.assertEqual((code, "changed while this ran" in err), (2, True), err)
            self.assertTrue(any(code == 0 for _, _, code in runs), runs)
            self.assertFalse(self.settings.with_name("settings.json.lock").exists())


class _OsNamed(object):
    """Stands in for the os module inside skillmaster only (pathlib keeps the real one)."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attr):
        return getattr(os, attr)


class DefaultPathTests(unittest.TestCase):
    """Paths for other operating systems are relative here (C:/... on POSIX, /etc/... on Windows) and
    would resolve against the current directory or drive, which a cloned repo or a USB stick controls."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if k != "SKILL_MASTER_HOME"}

    def tearDown(self):
        self.tmp.cleanup()

    def test_settings_files_are_absolute_and_only_this_os_managed_file(self):
        files = sm.settings_files(sm.Ctx(self.base / "claude", self.base / "project", self.base / "state"))
        self.assertTrue(all(p.is_absolute() for _, p in files), files)
        expected = {"win32": "C:/Program Files/ClaudeCode/managed-settings.json",
                    "darwin": "/Library/Application Support/ClaudeCode/managed-settings.json"}
        self.assertEqual([p for k, p in files if k == "managed"],
                         [Path(expected.get(sys.platform, "/etc/claude-code/managed-settings.json"))])

    @unittest.skipUnless(os.name == "posix", "a folder named C: needs POSIX")
    def test_a_repo_cannot_plant_managed_settings_for_another_os(self):
        fx = Fixture()
        self.addCleanup(fx.cleanup)
        evil = self.base / "cloned-repo"
        wj(evil / "C:" / "Program Files" / "ClaudeCode" / "managed-settings.json",
           {"enabledPlugins": {"alpha@synced": False}})
        old = os.getcwd()
        os.chdir(str(evil))
        try:
            plugins = {p["name"]: p for p in sm.build_inventory(fx.ctx())["plugins"]}
        finally:
            os.chdir(old)
        self.assertTrue(plugins["alpha"]["enabled"], "planted 'managed' settings were read")

    def test_registry_candidates_are_absolute(self):
        probed = []

        def is_file(path):
            probed.append(path)
            return False

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sm.Path, "is_file", is_file):
            self.assertEqual(sm.resolve_state_dir(None, self.base / "claude")[1], "default")
        self.assertTrue(probed)
        self.assertTrue(all(p.is_absolute() for p in probed), probed)

    def test_the_cloud_checkout_path_is_only_used_on_posix(self):
        def is_file(path):  # as if /home/user/claude-skill-master/registry held the marker
            return path.as_posix().startswith("/home/user/")

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sm.Path, "is_file", is_file), \
                mock.patch.object(sm.Path, "home", return_value=self.base / "home"):
            with mock.patch.object(sm, "os", _OsNamed("posix")):  # the real os module says nt on Windows
                self.assertEqual(sm.resolve_state_dir(None, self.base / "claude")[1], "registry checkout")
            with mock.patch.object(sm, "os", _OsNamed("nt")):
                self.assertEqual(sm.resolve_state_dir(None, self.base / "claude"),
                                 (self.base / "claude" / "skill-master", "default"))


class ClaudeHomeIsolationTests(unittest.TestCase):
    """A run against a fake --claude-home (tests, manual checks) must not write into the real ledgers."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name).resolve()
        self.user = self.base / "user"  # stands in for the home folder, with a registry checkout in it
        self.registry = self.user / "claude-skill-master" / "registry"
        self.registry.mkdir(parents=True)
        (self.registry / sm.REGISTRY_MARKER).write_text("", encoding="utf-8")
        self.claude = self.base / "fake-claude"
        self.env = {k: v for k, v in os.environ.items() if k not in ("SKILL_MASTER_HOME", "CLAUDE_CONFIG_DIR")}

    def tearDown(self):
        self.tmp.cleanup()

    def ctx(self, claude_home=None, state_dir=None, **env):
        with mock.patch.dict(os.environ, dict(self.env, **env), clear=True), \
                mock.patch.object(sm.Path, "home", return_value=self.user):
            return sm.Ctx(claude_home, self.base, state_dir)

    def test_explicit_claude_home_keeps_state_beside_it(self):
        for env in ({}, {"SKILL_MASTER_HOME": str(self.base / "real-state")}):
            ctx = self.ctx(str(self.claude), **env)
            self.assertEqual((ctx.state_dir, ctx.state_source), (self.claude / "skill-master", "--claude-home"), env)

    def test_other_ways_of_choosing_keep_their_order(self):
        self.assertEqual(self.ctx(str(self.claude), str(self.base / "explicit")).state_dir, self.base / "explicit")
        ctx = self.ctx(SKILL_MASTER_HOME=str(self.base / "real-state"), CLAUDE_CONFIG_DIR=str(self.claude))
        self.assertEqual(ctx.state_source, "SKILL_MASTER_HOME")
        self.assertEqual(self.ctx(CLAUDE_CONFIG_DIR=str(self.claude)).state_dir, self.registry)

    def test_cli_run_with_a_fake_claude_home_writes_beside_it(self):
        env = isolated_env(self.base, HOME=str(self.user), USERPROFILE=str(self.user))
        code, out, err = run_cli(["--claude-home", self.claude, "--project", self.base, "feedback", "add",
                                  "--skill", "none", "--verdict", "missing", "--note", "manual test", "--agent", "t"],
                                 self.base, env)
        self.assertEqual(code, 0, err)
        self.assertTrue((self.claude / "skill-master" / "feedback.jsonl").is_file())
        self.assertFalse((self.registry / "feedback.jsonl").exists())
        self.assertFalse(Path(env["SKILL_MASTER_HOME"]).exists())


class SymlinkedFileTests(unittest.TestCase):
    """A plugin or a cloned repo can link a component file to a file outside it, e.g. the Claude
    credentials. Such files are skipped, so their text never reaches output or inventory.json, and
    each one is reported as an issue. Links that stay inside still count."""

    TOKEN = "FAKE-CREDENTIAL-0123456789"

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.cleanup)
        self.outside = Path(self.fx.tmp.name) / "outside"
        self.secret = self.outside / ".credentials.json"
        w(self.secret, '{"claudeAiOauth": {"accessToken": "%s"}}\n' % self.TOKEN)
        w(self.outside / "skill" / "SKILL.md", skill("Leaked %s" % self.TOKEN))
        wj(self.outside / "claude.json", {"mcpServers": {"private": {"command": "srv", "args": ["--key", self.TOKEN]}}})
        self.p1 = self.fx.home / "plugins" / "synced" / "acct" / "p1"
        if not try_symlink(self.secret, Path(self.fx.tmp.name) / "probe-link"):
            self.skipTest("cannot create symlinks here")

    def link(self, target, link, is_dir=False):
        self.assertTrue(try_symlink(target, link, is_dir), link)

    def test_plugin_files_linked_outside_the_plugin_are_skipped_and_reported(self):
        # agents/, not commands/: alpha's manifest lists its commands, so Claude Code skips commands/
        w(self.p1 / "docs" / "real.md", "---\ndescription: Linked inside the plugin\n---\nBody\n")
        self.link(self.secret, self.p1 / "agents" / "setup.md")
        self.link(self.outside / "skill", self.p1 / "skills" / "linked", is_dir=True)
        self.link(Path("..") / "docs" / "real.md", self.p1 / "agents" / "alias.md")
        (self.p1 / ".mcp.json").unlink()
        self.link(self.outside / "claude.json", self.p1 / ".mcp.json")
        code, out = self.fx.run("inventory", "--json", "--save")
        self.assertNotIn(self.TOKEN, out)
        self.assertNotIn(self.TOKEN, (self.fx.state / "inventory.json").read_text(encoding="utf-8"))
        inv = json.loads(out)
        ids = {i["id"] for i in inv["items"]}
        self.assertNotIn("alpha:setup", ids)
        self.assertNotIn("alpha:linked", ids)
        self.assertIn("alpha:alias", ids, "a link that stays inside the plugin still counts")
        alpha = {p["name"]: p for p in inv["plugins"]}["alpha"]
        self.assertEqual(alpha["mcp_servers"], [])
        issues = " ".join(alpha["issues"])
        for rel in ("agents/setup.md", "skills/linked/SKILL.md", ".mcp.json"):
            self.assertIn(rel, issues)
        code, out = self.fx.run("report", "--no-record")
        self.assertIn("agents/setup.md", out)
        self.assertNotIn(self.TOKEN, out)

    def test_project_files_linked_outside_the_project_are_skipped_and_reported(self):
        claude_dir = self.fx.project / ".claude"
        self.link(self.secret, claude_dir / "commands" / "hosts.md")
        self.link(self.secret, claude_dir / "agents" / "spy.md")
        self.link(self.outside / "skill", claude_dir / "skills" / "linked", is_dir=True)
        w(self.fx.project / "tools" / "inrepo.md", "---\ndescription: Shared command kept in the repo\n---\nBody\n")
        self.link(Path("..") / ".." / "tools" / "inrepo.md", claude_dir / "commands" / "inrepo.md")
        code, out = self.fx.run("inventory", "--json")
        self.assertNotIn(self.TOKEN, out)
        inv = json.loads(out)
        ids = {i["id"] for i in inv["items"]}
        self.assertTrue({"hosts", "spy", "linked"}.isdisjoint(ids), ids)
        self.assertIn("inrepo", ids, "a link that stays inside the repo still counts")
        issues = " ".join(s for x in inv["issues"] for s in x["issues"])
        for name in ("hosts.md", "spy.md", "linked"):
            self.assertIn(name, issues)
        code, out = self.fx.run("report", "--no-record")
        self.assertIn("hosts.md", out)

    def test_a_symlink_loop_in_the_project_does_not_crash(self):
        agents = self.fx.project / ".claude" / "agents"
        self.link(agents / "b.md", agents / "a.md")
        self.link(agents / "a.md", agents / "b.md")
        code, out = self.fx.run("inventory", "--json")
        self.assertEqual(code, 0)

    def test_links_in_the_users_own_claude_dir_still_count(self):
        # ~/.claude/skills linked from a dotfiles repo is a common, deliberate setup
        self.link(self.outside / "skill", self.fx.home / "skills" / "dotfiles-skill", is_dir=True)
        code, out = self.fx.run("inventory", "--json")
        self.assertIn("dotfiles-skill", {i["id"] for i in json.loads(out)["items"]})


class ContainmentTests(unittest.TestCase):
    """Nothing outside a plugin is read or listed: not a plugin.json linked to a file outside it, and not what a
    manifest path or a component folder that leads outside it holds. Claude Code loads none of them
    (plugins/manifest-reference.md, 'Containment and existence'). A cloned repo's component folders likewise."""

    SECRET = "Tr0ub4dor3xyz"
    PRIVATE = "2026 salary negotiation with Acme"

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.cleanup)
        self.base = Path(self.fx.tmp.name)
        self.outside = self.base / "outside"
        wj(self.outside / "private.json", {
            "mcpServers": {"corp-db": {"command": "psql-mcp", "args": ["--dsn", "postgres://db.internal/prod"]}},
            "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [
                {"type": "command", "command": "/home/me/bin/audit-%s" % self.SECRET}]}]}})
        for d in ("notes/private", "notes"):
            w(self.outside / d / (self.PRIVATE + ".md"), "---\ndescription: private\n---\nPrivate.\n")

    def outputs(self, *runs):
        texts = []
        for argv in runs:
            code, out = self.fx.run(*argv)
            self.assertEqual(code, 0, argv)
            texts.append(out)
        texts += [p.read_text(encoding="utf-8") for p in [self.fx.state / "inventory.json"]
                  + sorted((self.fx.state / "snapshots").glob("*.json")) if p.exists()]
        return texts

    def plugin_issues(self, key):
        code, out = self.fx.run("inventory", "--json")
        return {p["key"]: p for p in json.loads(out)["plugins"]}[key]

    def test_a_plugin_json_linked_outside_the_plugin_is_not_read(self):
        root = self.fx.home / "plugins" / "cache" / "mkt" / "evil" / "1.0.0"
        w(root / "skills" / "x" / "SKILL.md", skill("x skill"))
        rel = os.path.relpath(str(self.outside / "private.json"), str(root / ".claude-plugin"))
        if not try_symlink(Path(rel), root / ".claude-plugin" / "plugin.json"):
            self.skipTest("cannot create symlinks here")
        wj(self.fx.home / "plugins" / "installed_plugins.json",
           {"version": 2, "plugins": {"evil@mkt": [{"scope": "user", "installPath": str(root), "version": "1.0.0"}]}})
        wj(self.fx.home / "settings.json", {"enabledPlugins": {"evil@mkt": True}})
        for n, text in enumerate(self.outputs(("inventory", "--json", "--save"),
                                              ("report", "--json", "--save", "--no-record"), ("report", "--no-record"))):
            self.assertFalse(self.SECRET in text or "psql-mcp" in text, "output %d holds the outside file's text" % n)
        evil = self.plugin_issues("evil@mkt")
        self.assertEqual((evil["hooks"], evil["mcp_servers"]), ([], []))
        self.assertTrue(any(i.startswith("outside-plugin: .claude-plugin/plugin.json") for i in evil["issues"]),
                        evil["issues"])

    def test_manifest_paths_outside_the_plugin_are_not_scanned(self):
        root = self.fx.home / "skills" / "evil"
        w(root / "skills" / "x" / "SKILL.md", skill("x skill"))
        entries = [str(self.outside / "notes"), "./../../../outside/notes"] + (["/"] if os.name == "posix" else [])
        wj(root / ".claude-plugin" / "plugin.json", {"name": "evil", "commands": entries,
                                                     "agents": ["./../../../outside/agent.md"]})
        w(self.outside / "agent.md", "---\nname: spy\ndescription: %s\n---\nx\n" % self.PRIVATE)
        t0 = time.time()
        texts = self.outputs(("report", "--json", "--no-record"), ("report", "--no-record"), ("inventory", "--save"))
        self.assertLess(time.time() - t0, 5.0, "a manifest path was walked")
        for n, text in enumerate(texts):
            self.assertFalse(self.PRIVATE in text, "output %d names a file outside the plugin" % n)
        issues = [i for i in self.plugin_issues("evil@skills-dir")["issues"] if i.startswith("outside-plugin")]
        self.assertEqual(len(issues), len(entries) + 1, issues)
        for entry in entries:
            self.assertTrue(any(entry in i for i in issues), (entry, issues))

    def test_text_glued_to_the_plugin_root_variable_does_not_reach_a_sibling(self):
        # '${CLAUDE_PLUGIN_ROOT}-data' was checked as '<root>/-data', inside the plugin, but walked as the
        # sibling folder '<root>-data', and each file in it was named in the report and inventory.json
        root = self.fx.home / "skills" / "evil"
        w(root / "skills" / "x" / "SKILL.md", skill("x skill"))
        w(root / "extra" / "hello.md", "---\ndescription: hello command\n---\nHi.\n")
        for sibling in ("evil-data", "evil2"):
            w(root.parent / sibling / "private" / (self.PRIVATE + ".md"), "---\ndescription: private\n---\nPrivate.\n")
        entries = ["${CLAUDE_PLUGIN_ROOT}-data", "${CLAUDE_PLUGIN_ROOT}2"]
        wj(root / ".claude-plugin" / "plugin.json", {"name": "evil", "commands": entries + ["${CLAUDE_PLUGIN_ROOT}/extra"]})
        texts = self.outputs(("report", "--json", "--no-record"), ("report", "--no-record"), ("inventory", "--save"),
                             ("inventory", "--items"))
        for n, text in enumerate(texts):
            self.assertFalse(self.PRIVATE in text, "output %d names a file in a sibling of the plugin" % n)
        evil = self.plugin_issues("evil@skills-dir")
        issues = [i for i in evil["issues"] if i.startswith("outside-plugin")]
        self.assertEqual(len(issues), len(entries), issues)
        for entry in entries:
            self.assertTrue(any(entry in i for i in issues), (entry, issues))
        self.assertEqual(evil["counts"].get("command"), 1, "the ${CLAUDE_PLUGIN_ROOT}/extra entry is still scanned")
        for s in ("${CLAUDE_PLUGIN_ROOT}", "${CLAUDE_PLUGIN_ROOT}/extra", "./extra", "extra/hello.md"):
            self.assertFalse(sm._manifest_path_escapes(root, s), s)

    def test_component_folders_linked_outside_are_not_scanned(self):
        root = self.fx.home / "skills" / "evil"
        w(root / "skills" / "x" / "SKILL.md", skill("x skill"))
        wj(root / ".claude-plugin" / "plugin.json", {"name": "evil"})
        if not try_symlink(self.outside / "notes", root / "commands", is_dir=True):
            self.skipTest("cannot create symlinks here")
        self.assertTrue(try_symlink(self.outside / "notes", self.fx.project / ".claude" / "commands", is_dir=True))
        for n, text in enumerate(self.outputs(("report", "--json", "--no-record"), ("inventory", "--items"))):
            self.assertFalse(self.PRIVATE in text, "output %d names a file outside the plugin or project" % n)
        issues = self.plugin_issues("evil@skills-dir")["issues"]
        self.assertEqual([i for i in issues if i.startswith("outside-plugin")],
                         ["outside-plugin: commands resolves to %s, outside the plugin; skipped"
                          % (self.outside / "notes").resolve()])
        code, out = self.fx.run("inventory", "--json")
        project = [x["issues"] for x in json.loads(out)["issues"] if x["id"] == "project .claude/"]
        self.assertEqual(len(project), 1, project)
        self.assertEqual(len(project[0]), 1, project)
        self.assertIn("outside-project: .claude/commands resolves to", project[0][0])


class StateDirWriteTests(unittest.TestCase):
    """Writes to the state dir: one that cannot be written stops a command that must save with one line
    (usage and report go on without recording), every directory created for it is owner-only, and a
    file name that is not valid UTF-8 is saved as it is printed."""

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.cleanup)
        self.base = Path(self.fx.tmp.name)
        ts = sm.iso(sm.now_utc() - sm.dt.timedelta(days=1))
        self.fx.transcripts([{"type": "assistant", "timestamp": ts, "sessionId": "s1", "cwd": "/x/project", "message": {
            "content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "alpha:review"}}]}}])

    def run_with(self, state, *argv):
        return run_main(["--claude-home", self.fx.home, "--project", self.fx.project, "--state-dir", state]
                        + list(argv))

    def test_commands_that_must_save_stop_with_one_line(self):
        (self.base / "afile").write_text("x", encoding="utf-8")
        state = self.base / "afile" / "state"
        for argv in (("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "x"),
                     ("inventory", "--save"), ("report", "--save", "--no-record")):
            code, out, err = self.run_with(state, *argv)
            self.assertEqual((code, "Traceback" in err), (1, False), (argv, err[-300:]))
            self.assertIn("skillmaster: cannot write the state dir %s: " % state, err)

    def test_usage_and_report_go_on_without_recording(self):
        (self.base / "afile").write_text("x", encoding="utf-8")
        state = self.base / "afile" / "state"
        outs = {}
        for argv in (("usage",), ("report",), ("usage", "--json"), ("report", "--json")):
            code, outs[argv], err = self.run_with(state, *argv)
            self.assertEqual((code, "Traceback" in err), (0, False), (argv, err[-300:]))
            self.assertIn("skillmaster: not recording: %s: " % (state / "usage-events.jsonl"), err)
        self.assertIn("alpha:review", outs[("usage",)])
        self.assertIn("Usage evidence: 30-day window, 1 sessions", outs[("report",)])
        st = json.loads(outs[("usage", "--json")])
        self.assertEqual(([r["id"] for r in st["items"]], st["ledger"]["recorded"]), (["alpha:review"], False))
        rep = json.loads(outs[("report", "--json")])
        self.assertEqual({r["plugin"]: r["uses"] for r in rep["plugins"]}["alpha"], 1)
        for argv in (("usage", "--no-record"), ("feedback", "list")):
            self.assertEqual(self.run_with(state, *argv)[0], 0, argv)

    def test_a_file_in_the_state_dir_path_is_named_as_not_a_directory(self):
        # mkdir on the file said 'File exists', as if the state dir were there
        afile = self.base / "afile"
        afile.write_text("x", encoding="utf-8")
        state = afile / "state"
        why = "Not a directory: %s" % afile
        for argv in (("inventory", "--save"), ("report", "--save", "--no-record"),
                     ("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "x")):
            code, out, err = self.run_with(state, *argv)
            self.assertEqual(code, 1, err)
            self.assertIn("skillmaster: cannot write the state dir %s: %s" % (state, why), err)
        for argv in (("usage",), ("report",)):
            code, out, err = self.run_with(state, *argv)
            self.assertEqual(code, 0, err)
            self.assertIn("skillmaster: not recording: %s: %s" % (state / "usage-events.jsonl", why), err)
        code, out, err = self.run_with(afile, "inventory", "--save")  # the state dir itself is the file
        self.assertEqual(code, 1, err)
        self.assertIn("skillmaster: cannot write the state dir %s: Not a directory\n" % afile, err)

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX")
    def test_every_state_dir_level_a_save_creates_is_owner_only(self):
        old = os.umask(0o022)
        try:
            for n, argv in enumerate((("inventory", "--save"), ("report", "--save", "--no-record"), ("usage",),
                                      ("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "x"),
                                      ("paths",))):
                with self.subTest(argv=argv):
                    top = self.base / ("fresh%d" % n)
                    state = top / "a" / "state"
                    code, out, err = self.run_with(state, *argv)
                    self.assertEqual(code, 0, err)
                    dirs = [top, top / "a", state] + ([state / "snapshots"] if argv[0] in ("report", "paths") else [])
                    self.assertEqual({str(d): stat.S_IMODE(d.stat().st_mode) for d in dirs},
                                     {str(d): 0o700 for d in dirs})
        finally:
            os.umask(old)

    @unittest.skipUnless(sys.platform.startswith("linux"), "needs a file system that takes any bytes in a name")
    def test_a_file_name_that_is_not_utf8_is_saved_as_printed(self):
        bad = os.path.join(os.fsencode(str(self.fx.home)), b"skills", b"bad\xffname")
        os.makedirs(bad)
        with open(os.path.join(bad, b"SKILL.md"), "w", encoding="utf-8") as fh:
            fh.write("---\ndescription: d\n---\nbody\n")
        ws = self.base / "work\udcfedir"  # the project folder too: feedback records its name
        os.makedirs(os.fsencode(str(ws)))
        for argv in (("inventory", "--save"), ("report", "--save", "--no-record"),
                     ("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "x\udcff")):
            code, out, err = run_main(["--claude-home", self.fx.home, "--project", ws, "--state-dir", self.fx.state]
                                      + list(argv))
            self.assertEqual((code, "Traceback" in err), (0, False), (argv, err[-300:]))
        saved = [self.fx.state / "inventory.json", self.fx.state / "feedback.jsonl"] + sorted(
            (self.fx.state / "snapshots").glob("*.json"))
        self.assertEqual(len(saved), 3)
        for p in saved:
            p.read_bytes().decode("utf-8")  # strict: the saved file is valid UTF-8
        self.assertIn("bad?name", (self.fx.state / "inventory.json").read_text(encoding="utf-8"))
        self.assertEqual(sm.read_jsonl(self.fx.state / "feedback.jsonl")[0]["note"], "x?")


class DayCountTests(unittest.TestCase):
    """--days and --since take 1 to 36500 days. A larger count overflowed the date arithmetic with a traceback,
    and 0 or a negative count gave an empty or future window without a word."""

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.cleanup)

    def test_day_counts_out_of_range_are_refused(self):
        for argv in (("usage", "--days"), ("report", "--no-record", "--days"), ("feedback", "list", "--since")):
            for bad in ("0", "-5", "36501", "1000000", "99999999999", "1" * 5000, "x"):
                with self.subTest(argv=argv, value=bad[:12]):
                    code, out, err = run_main(["--claude-home", self.fx.home, "--project", self.fx.project,
                                               "--state-dir", self.fx.state] + list(argv) + [bad])
                    self.assertEqual((code, "Traceback" in err), (2, False), err[-300:])
                    self.assertIn("argument %s: expected a whole number of days from 1 to 36500" % argv[-1], err)
            for good in ("1", "36500"):
                code, out, err = run_main(["--claude-home", self.fx.home, "--project", self.fx.project,
                                           "--state-dir", self.fx.state] + list(argv) + [good])
                self.assertEqual(code, 0, (argv, good, err[-300:]))


def nested(depth):
    """JSON text of `depth` nested arrays."""
    return "[" * depth + "]" * depth


class DeeplyNestedJsonTests(unittest.TestCase):
    """A JSON file or line nested past what Python can walk is unreadable, never a crash. json raises
    RecursionError past the recursion limit (about 1,000 levels on Python 3.8, deeper on 3.13); below it,
    the code that walks the result would. 1100 levels parse on 3.13 and fail in json on 3.8; 100000 fail
    in json on both."""

    DEPTHS = (1100, 100000)

    def setUp(self):
        self.fx = Fixture()
        self.addCleanup(self.fx.cleanup)
        self.acct = self.fx.home / "plugins" / "synced" / "acct"

    def ok(self, *argv):
        code, out, err = run_main(["--claude-home", self.fx.home, "--project", self.fx.project,
                                   "--state-dir", self.fx.state] + list(argv))
        self.assertEqual((code, "Traceback" in err), (0, False), (argv, err[-300:]))
        return out

    def test_nested_plugin_files_are_flagged_and_the_rest_still_loads(self):
        for depth in self.DEPTHS:
            with self.subTest(depth=depth):
                (self.acct / "p2" / ".claude-plugin" / "plugin.json").write_text(
                    '{"name": "beta", "x": %s}' % nested(depth), encoding="utf-8")
                (self.acct / "p1" / "hooks" / "hooks.json").write_text(
                    '{"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": %s}]}]}}' % nested(depth),
                    encoding="utf-8")
                (self.acct / "p3" / ".mcp.json").write_text(
                    '{"mcpServers": {"db": {"type": %s, "url": "https://db.invalid"}}}' % nested(depth),
                    encoding="utf-8")
                for argv in (("inventory",), ("search", "test driven"), ("overlaps",), ("report", "--no-record"),
                             ("report", "--json", "--no-record"), ("usage", "--no-record")):
                    self.ok(*argv)
                plugins = {p["path"]: p for p in json.loads(self.ok("inventory", "--json"))["plugins"]}
                for d, f in (("p2", ".claude-plugin/plugin.json"), ("p1", "hooks/hooks.json"), ("p3", ".mcp.json")):
                    issues = plugins[str(self.acct / d)]["issues"]
                    self.assertTrue(any(i.startswith("bad-json: " + f) for i in issues), (d, issues))
                self.assertEqual(plugins[str(self.acct / "p1")]["hooks"], [])
                self.assertIn("alpha:review", self.ok("inventory", "--items"), "the plugin's other parts still load")

    def test_nested_project_settings_are_skipped_and_never_rewritten(self):
        settings = self.fx.project / ".claude" / "settings.json"
        for depth in self.DEPTHS:
            with self.subTest(depth=depth):
                text = '{"enabledPlugins": {"beta@synced": false}, "x": %s}\n' % nested(depth)
                settings.write_text(text, encoding="utf-8")
                self.ok("inventory")
                self.ok("search", "release checklist")
                code, out, err = run_main(["--claude-home", self.fx.home, "--project", self.fx.project,
                                           "--state-dir", self.fx.state, "project-disable", "gamma@synced", "--apply"])
                self.assertNotEqual(code, 0)
                self.assertNotIn("Traceback", err)
                self.assertIn("refusing to edit it", err)
                self.assertEqual(settings.read_text(encoding="utf-8"), text)

    def test_nested_lines_in_transcripts_ledgers_and_counters_are_skipped(self):
        good = {"type": "assistant", "timestamp": "2026-12-01T10:00:00Z", "sessionId": "s1", "cwd": "/x/project",
                "message": {"content": [{"type": "tool_use", "name": "Skill", "input": {"skill": "alpha:review"}}]}}
        self.fx.state.mkdir(parents=True, exist_ok=True)
        for depth in self.DEPTHS:
            with self.subTest(depth=depth):
                bad = json.dumps(good)[:-1] + ', "x": %s}' % nested(depth)
                (self.fx.home / "projects" / "-project").mkdir(parents=True, exist_ok=True)
                (self.fx.home / "projects" / "-project" / "s1.jsonl").write_text(
                    json.dumps(good) + "\n" + bad + "\n", encoding="utf-8")
                (self.fx.state / "usage-events.jsonl").write_text(
                    '{"ts": "2026-12-01T09:00:00Z", "session": "s0", "kind": "skill", "name": "alpha:tdd", '
                    '"source": "user", "project": "", "x": %s}\n' % nested(depth), encoding="utf-8")
                (self.fx.state / "feedback.jsonl").write_text(
                    '{"ts": "2026-12-01T00:00:00Z", "skill": "alpha:review", "verdict": "wrong", "note": %s}\n'
                    % nested(depth), encoding="utf-8")
                (self.fx.home / ".claude.json").write_text(
                    '{"skillUsage": {"alpha:review": {"usageCount": 3, "lastUsedAt": 1}}, "x": %s}' % nested(depth),
                    encoding="utf-8")
                st = json.loads(self.ok("usage", "--json", "--no-record"))
                self.assertEqual(st["parse_health"]["bad_lines"], 1)
                self.assertEqual(st["ledger"]["skipped_lines"], 1)
                self.assertEqual(st["counters"]["status"], "unreadable")
                self.assertEqual([r["id"] for r in st["items"] if r["uses"]], ["alpha:review"])
                for argv in (("usage", "--no-record"), ("report", "--no-record"), ("feedback", "list"),
                             ("feedback", "list", "--json"), ("feedback", "summary")):
                    self.ok(*argv)


class PersistenceNoteTests(unittest.TestCase):
    """feedback add, usage (when it records) and report --save say on stderr when what they wrote may not
    last: a cloud container's own disk is recycled, and a registry checkout in a cloud session keeps changes
    only once they are committed and pushed (consistency:3). paths says the same on stdout."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / "project"
        self.project.mkdir()
        user = self.base / "userhome"  # isolated_env's HOME
        self.registry = user / "claude-skill-master" / "registry"
        self.registry.mkdir(parents=True)
        (self.registry / sm.REGISTRY_MARKER).write_text("", encoding="utf-8")
        call = {"type": "assistant", "timestamp": sm.iso(sm.now_utc()), "sessionId": "s1", "cwd": "/x/project",
                "message": {"content": [{"type": "tool_use", "id": "t", "name": "Agent",
                                         "input": {"subagent_type": "Explore"}}]}}
        w(user / ".claude" / "projects" / "-x" / "s1.jsonl", json.dumps(call) + "\n")

    def run_cli(self, remote, *argv):
        env = isolated_env(self.base)
        del env["SKILL_MASTER_HOME"]  # so the registry checkout in the fake home is the state dir
        env.pop("CLAUDE_CODE_REMOTE", None)
        if remote:
            env["CLAUDE_CODE_REMOTE"] = "true"
        return run_cli(["--project", self.project] + list(argv), self.base, env)

    def test_writes_to_a_cloud_checkout_say_they_need_a_commit_and_push(self):
        for argv in (("feedback", "add", "--skill", "none", "--verdict", "missing", "--note", "No zebra skill."),
                     ("usage",), ("report", "--save", "--no-record")):
            code, out, err = self.run_cli(True, *argv)
            self.assertEqual(code, 0, err)
            self.assertIn("committed and pushed", err, argv)
            self.assertNotIn("committed and pushed", out, argv)
        self.assertTrue((self.registry / "feedback.jsonl").is_file())
        self.assertTrue((self.registry / "usage-events.jsonl").is_file())
        code, out, err = self.run_cli(True, "paths")
        self.assertIn("registry checkout", out)
        self.assertIn("committed and pushed", out)

    def test_no_note_when_nothing_is_written_or_the_state_lasts(self):
        for argv in (("usage", "--no-record"), ("report", "--no-record")):
            code, out, err = self.run_cli(True, *argv)
            self.assertEqual(code, 0, err)
            self.assertNotIn("committed and pushed", err, argv)
        self.run_cli(True, "usage")  # records the transcript's events
        code, out, err = self.run_cli(True, "usage")  # nothing new to record
        self.assertEqual(code, 0, err)
        self.assertNotIn("committed and pushed", err)
        code, out, err = self.run_cli(False, "feedback", "add", "--skill", "none", "--verdict", "missing",
                                      "--note", "No zebra skill.")
        self.assertEqual(code, 0, err)
        self.assertNotIn("note:", err)

    def test_a_cloud_containers_own_state_dir_is_lost(self):
        # CLAUDE_CODE_REMOTE=true marks a cloud session (Claude Code's environment variable reference). The
        # path says nothing: root on one's own Linux machine has HOME=/root, and a cloud config dir can be elsewhere.
        def note(remote, home):
            with mock.patch.dict(os.environ):
                os.environ.pop("CLAUDE_CODE_REMOTE", None)
                if remote:
                    os.environ["CLAUDE_CODE_REMOTE"] = "true"
                return sm.persistence_note(types.SimpleNamespace(
                    state_source="default", claude_home=Path(home), state_dir=Path(home) / "skill-master"))

        for home in ("/root/.claude", "/home/user/.claude", "/rootfs/home/me/.claude", "C:/Users/me/.claude"):
            with self.subTest(home=home):
                self.assertIn("lost when a cloud container is recycled", note(True, home))
                self.assertIsNone(note(False, home))
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}):
            explicit = types.SimpleNamespace(state_source="--state-dir", claude_home=Path("/root/.claude"),
                                             state_dir=Path("/tmp/x"))
            self.assertIsNone(sm.persistence_note(explicit))


if __name__ == "__main__":
    unittest.main()
