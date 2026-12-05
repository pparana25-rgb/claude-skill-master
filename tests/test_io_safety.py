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
from test_skillmaster import SCRIPT, sm  # noqa: E402

GIT = shutil.which("git")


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


if __name__ == "__main__":
    unittest.main()
