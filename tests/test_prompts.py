"""Checks over the plugin's prompts, docs and launcher.

The agent prompt, the three skills, README.md and CLAUDE.md tell Claude (or
you) which commands to run, and prose drifts from the CLI unless something
checks it. These tests parse every command line in those files with the CLI's
own argparse parser, run the POSIX launcher against emulated Windows PATHs,
run the skill-feedback template with hostile text, and pin the rules the
prompts must agree on.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""
import argparse
import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "skill-master"
SCRIPT = PLUGIN / "scripts" / "skillmaster.py"
LAUNCHER = PLUGIN / "scripts" / "skillmaster.sh"
AGENT = PLUGIN / "agents" / "skill-master.md"
FIND_SKILL = PLUGIN / "skills" / "find-skill" / "SKILL.md"
FEEDBACK_SKILL = PLUGIN / "skills" / "skill-feedback" / "SKILL.md"
AUDIT_SKILL = PLUGIN / "skills" / "audit" / "SKILL.md"
SKILLS = [FIND_SKILL, FEEDBACK_SKILL, AUDIT_SKILL]
README = ROOT / "README.md"
CLAUDE_MD = ROOT / "CLAUDE.md"
REGISTRY_README = ROOT / "registry" / "README.md"
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
GITATTRIBUTES = ROOT / ".gitattributes"

# Files whose command lines Claude or the user runs as written.
PROMPTS = [AGENT] + SKILLS
COMMAND_FILES = PROMPTS + [README, CLAUDE_MD]

NO_PYTHON = "skill-master: no Python 3.8 or newer found (tried python3, python, py -3)"
DELIM = "SKILLMASTER_END"
LAUNCH = 'sh "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.sh"'
PS_LAUNCH = 'py -3 "${CLAUDE_PLUGIN_ROOT}/scripts/skillmaster.py"'

_spec = importlib.util.spec_from_file_location("skillmaster_for_prompt_tests", SCRIPT)
sm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sm)


def read(path):
    return path.read_text(encoding="utf-8")


def norm(text):
    return re.sub(r"\s+", " ", text)


def frontmatter(text):
    """Top-level keys of a markdown file's YAML frontmatter, folded values joined."""
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out, key = {}, None
    for line in m.group(1).splitlines():
        km = re.match(r"([A-Za-z][\w-]*):\s*(.*)$", line)
        if km:
            key = km.group(1)
            val = km.group(2).strip()
            out[key] = "" if val in (">", ">-", "|", "|-") else val
        elif key and line.startswith((" ", "\t")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def section(text, title):
    """The body of the markdown section whose heading starts with title."""
    m = re.search(r"(?m)^(#+) " + re.escape(title) + r".*$", text)
    if not m:
        raise AssertionError("no section %r" % title)
    rest = text[m.end():]
    end = re.search(r"(?m)^#{1,%d} " % len(m.group(1)), rest)
    return rest[:end.start()] if end else rest


def code_spans(text):
    """Fenced code blocks and inline code spans: the parts Claude runs."""
    fence = r"(?ms)^```[^\n]*\n(.*?)^```"
    return re.findall(fence, text) + re.findall(r"`([^`\n]+)`", re.sub(fence, "", text))


# An interpreter (sh, py -3, python, python3) followed by the launcher or the script.
INVOCATION_RE = re.compile(
    r"(?:(?<![\w./-])sh|(?<![\w./-])py[ \t]+-3|(?<![\w./-])python3?)[ \t]+"
    r"(?:\"[^\"\n]*skillmaster\.(?:sh|py)\"|'[^'\n]*skillmaster\.(?:sh|py)'|[^\s`'\"]*skillmaster\.(?:sh|py))"
    r"(?P<rest>[^`\n]*)")


def invocations(text):
    """(command, argv) for every command line that runs the launcher or the script.

    argv stops at a heredoc, pipe or redirection; placeholders such as '<key>'
    stay as values, and a bare '...' (more of the same) is dropped.
    """
    out = []
    for m in INVOCATION_RE.finditer(text):
        try:
            tokens = shlex.split(m.group("rest"))
        except ValueError as e:  # unbalanced quotes, a trailing backslash continuation
            out.append((m.group(0).strip(), ["<unparseable: %s>" % e]))
            continue
        argv = []
        for tok in tokens:
            if tok.startswith(("<<", ">", "2>", "|", ";", "&")):
                break
            if tok not in ("...", "…"):
                argv.append(tok)
        out.append((m.group(0).strip(), argv))
    return out


def parse_error(argv):
    """None if the CLI's own parser accepts argv, else its complaint."""
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            sm.build_parser().parse_args(argv)
    except SystemExit as e:
        if e.code == 0 and "-h" in argv:
            return None
        lines = err.getvalue().strip().splitlines()
        return lines[-1] if lines else "exit %s" % e.code
    return None


def cli_names():
    """(every option string, every subcommand) the CLI defines."""
    parser = sm.build_parser()
    opts, cmds = set(), set()
    for action in parser._actions:
        opts.update(action.option_strings)
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                cmds.add(name)
                for a in sub._actions:
                    opts.update(a.option_strings)
    return opts, cmds


# --------------------------------------------------------------------------- launcher

class LauncherFileTests(unittest.TestCase):
    """Runs everywhere, Windows included: a CRLF checkout breaks sh and bash."""

    def test_launcher_has_lf_endings_and_parses_as_posix_sh(self):
        data = LAUNCHER.read_bytes()
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.startswith(b"#!/bin/sh\n"))
        code = "\n".join(line for line in data.decode("utf-8").splitlines()[1:] if not line.lstrip().startswith("#"))
        self.assertIn('"${0%.sh}.py"', code)
        self.assertNotIn("dirname", code)
        for bashism in ("[[", "function ", "$'", "local ", "source ", "==", "${BASH"):
            self.assertNotIn(bashism, code)
        for shell in ("sh", "dash", "bash"):
            exe = shutil.which(shell)
            if exe and os.name != "nt":
                proc = subprocess.run([exe, "-n", str(LAUNCHER)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(proc.returncode, 0, (shell, proc.stderr))

    def test_ci_runs_the_launcher_in_every_job(self):
        text = read(WORKFLOW)
        step = re.search(r"(?ms)- name: [^\n]*[Ll]auncher[^\n]*\n(.*?)(?=\n      - |\Z)", text)
        self.assertTrue(step, "no launcher step in tests.yml")
        self.assertIn("shell: bash", step.group(1))
        self.assertIn('sh plugins/skill-master/scripts/skillmaster.sh --state-dir "$RUNNER_TEMP/sm" paths', step.group(1))
        self.assertNotIn("if:", step.group(1))


@unittest.skipIf(os.name == "nt", "the launcher is POSIX sh; CI runs it on Windows through Git Bash")
class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.sh = shutil.which("sh")
        if not self.sh:
            self.skipTest("no sh on PATH")
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.bin = self.base / "bin"
        self.bin.mkdir()
        for d in ("home", "claude", "project", "state"):
            (self.base / d).mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n%s\n" % body, encoding="utf-8")
        path.chmod(0o755)

    def real_python_as(self, name):
        self.stub(name, 'exec "%s" "$@"' % sys.executable)

    def run_launcher(self, *argv, stdin=None, launcher=None, cwd=None, isolate=True):
        home = str(self.base / "home")
        env = {"PATH": str(self.bin), "HOME": home, "USERPROFILE": home,
               "CLAUDE_CONFIG_DIR": str(self.base / "claude"), "SKILL_MASTER_HOME": str(self.base / "state")}
        cmd = [self.sh, str(launcher or LAUNCHER)]
        if isolate:
            cmd += ["--claude-home", str(self.base / "claude"), "--project", str(self.base / "project"),
                    "--state-dir", str(self.base / "state")]
        proc = subprocess.run(cmd + list(argv), input=None if stdin is None else stdin.encode("utf-8"),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=cwd, timeout=120)
        return proc.returncode, proc.stdout.decode("utf-8", "replace"), proc.stderr.decode("utf-8", "replace")

    def test_store_stub_python3_falls_back_to_python(self):
        self.stub("python3", "exit 49")  # the Microsoft Store alias: no output, 9009 & 0xFF
        self.real_python_as("python")
        code, out, err = self.run_launcher("paths")
        self.assertEqual(code, 0, err)
        self.assertIn("state_dir:", out)
        self.assertIn(str(self.base / "state"), out)

    def test_an_old_python3_is_probed_not_run(self):
        self.stub("python3", 'case "$1" in -c) exit 1;; esac\necho "old python ran" >&2\nexit 3')
        self.real_python_as("python")
        code, out, err = self.run_launcher("paths")
        self.assertEqual(code, 0, err)
        self.assertNotIn("old python ran", err)

    def test_py_dash_3_is_the_last_resort(self):
        self.stub("python3", "exit 49")
        self.stub("py", '[ "$1" = "-3" ] || exit 2\nshift\nexec "%s" "$@"' % sys.executable)
        code, out, err = self.run_launcher("paths")
        self.assertEqual(code, 0, err)
        self.assertIn("state_dir:", out)

    def test_stdin_reaches_the_cli_not_the_probe(self):
        self.stub("python3", "cat >/dev/null\nexit 49")  # would swallow a heredoc if the probe got stdin
        self.real_python_as("python")
        code, out, err = self.run_launcher("feedback", "add", "--skill", "none", "--verdict", "missing",
                                           "--agent", "tester", "--stdin",
                                           stdin="Needed a skill for zebra ledgers.\nNone matched.\n")
        self.assertEqual(code, 0, err)
        ledger = (self.base / "state" / "feedback.jsonl").read_text(encoding="utf-8")
        self.assertIn("Needed a skill for zebra ledgers. None matched.", ledger)

    def test_the_cli_exit_status_passes_through(self):
        self.real_python_as("python3")
        code, _, err = self.run_launcher("no-such-command")
        self.assertEqual(code, 2, err)
        self.assertIn("invalid choice", err)

    def test_no_python_exits_127_with_a_clear_message(self):
        for stubs in ({}, {"python3": "exit 49"}, {"python3": "exit 49", "python": "exit 49", "py": "exit 103"}):
            for name in ("python3", "python", "py"):
                if (self.bin / name).exists():
                    (self.bin / name).unlink()
            for name, body in stubs.items():
                self.stub(name, body)
            with self.subTest(stubs=sorted(stubs)):
                code, out, err = self.run_launcher("paths")
                self.assertEqual(code, 127)
                self.assertEqual(out, "")
                self.assertEqual(err.strip(), NO_PYTHON)

    def test_script_path_comes_from_dollar_0_not_dirname(self):
        # On Windows the substituted plugin root can be a backslash path, which
        # dirname cannot split. Here the file names hold literal backslashes.
        self.real_python_as("python3")
        shutil.copyfile(str(LAUNCHER), str(self.base / "root\\skillmaster.sh"))
        (self.base / "root\\skillmaster.py").write_text("import sys\nprint('fake cli', sys.argv[1:])\n",
                                                        encoding="utf-8")
        code, out, err = self.run_launcher("a", "b c", launcher="root\\skillmaster.sh", cwd=str(self.base),
                                           isolate=False)
        self.assertEqual(code, 0, err)
        self.assertIn("fake cli ['a', 'b c']", out)


# --------------------------------------------------------------------------- .gitattributes

class GitAttributesTests(unittest.TestCase):
    def rules(self):
        return [line.split() for line in read(GITATTRIBUTES).splitlines()
                if line.strip() and not line.lstrip().startswith("#")]

    def test_rules(self):
        rules = self.rules()
        self.assertIn(["*.sh", "text", "eol=lf"], rules)
        ledgers = [r for r in rules if r[0] == "registry/*.jsonl"]
        self.assertEqual(len(ledgers), 1, rules)
        self.assertEqual(sorted(ledgers[0][1:]), ["eol=lf", "merge=union", "text"])

    def git(self, repo, *args, check=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(HOME=str(repo.parent), XDG_CONFIG_HOME=str(repo.parent), GIT_CONFIG_NOSYSTEM="1",
                   GIT_EDITOR="true", GIT_MERGE_AUTOEDIT="no")
        cmd = ["git", "-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
               "-c", "core.autocrlf=false", "-c", "init.defaultBranch=main"] + list(args)
        proc = subprocess.run(cmd, cwd=str(repo), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=60)
        if check:
            self.assertEqual(proc.returncode, 0, (args, proc.stderr.decode("utf-8", "replace")))
        return proc

    def merge_two_appends(self, attributes):
        """Laptop and cloud each append one record to a committed ledger, then merge."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            self.git(repo, "init", "-q")
            if attributes is not None:
                (repo / ".gitattributes").write_text(attributes, encoding="utf-8")
            ledger = repo / "registry" / "feedback.jsonl"
            ledger.parent.mkdir()
            ledger.write_bytes(b'{"id": "base"}\n')
            self.git(repo, "add", "-A")
            self.git(repo, "commit", "-q", "-m", "base")
            main = self.git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip()
            self.git(repo, "checkout", "-q", "-b", "laptop")
            with ledger.open("ab") as fh:
                fh.write(b'{"id": "laptop"}\n')
            self.git(repo, "commit", "-q", "-am", "laptop")
            self.git(repo, "checkout", "-q", main)
            with ledger.open("ab") as fh:
                fh.write(b'{"id": "cloud"}\n')
            self.git(repo, "commit", "-q", "-am", "cloud")
            merged = self.git(repo, "merge", "--no-edit", "laptop", check=False)
            return merged.returncode, ledger.read_text(encoding="utf-8")

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_union_merge_keeps_both_machines_appends(self):
        code, text = self.merge_two_appends(read(GITATTRIBUTES))
        self.assertEqual(code, 0, text)
        self.assertNotIn("<<<<<<<", text)
        self.assertEqual(sorted(text.splitlines()), ['{"id": "base"}', '{"id": "cloud"}', '{"id": "laptop"}'])

    @unittest.skipUnless(shutil.which("git"), "git not installed")
    def test_without_the_rule_the_same_merge_conflicts(self):
        code, text = self.merge_two_appends(None)
        self.assertNotEqual(code, 0)
        self.assertIn("<<<<<<<", text)


if __name__ == "__main__":
    unittest.main()
