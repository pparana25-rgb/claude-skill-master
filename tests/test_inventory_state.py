"""Which plugins and skills Claude Code loads, and what the listing costs.

Covers the claude.ai sync switches, managed settings drop-ins and the plugin cache dir, enabled state
per plugin origin (marketplace installs and their scopes, defaultEnabled, org-required plugins), name
conflicts between copies of one plugin, manifest component lists, links in code, the description cap
and the skill listing budget. Each rule is taken from code.claude.com/docs.

Every test builds a fake Claude home in a temp dir, points the managed-settings path there too, and
drops the environment variables that change these rules, so nothing reads real user or machine state.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_io_safety import run_main  # noqa: E402
from test_skillmaster import skill, sm, w, wj  # noqa: E402

ENV_DROP = ("CLAUDE_CODE_PLUGIN_CACHE_DIR", "SLASH_COMMAND_TOOL_CHAR_BUDGET", "CLAUDE_PROJECT_DIR",
            "CLAUDE_CONFIG_DIR", "SKILL_MASTER_HOME")


class Home(unittest.TestCase):
    """A fake Claude home, a project, a state dir and a managed-settings file, all in one temp dir."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "claude"
        self.project = self.base / "project"
        self.project.mkdir(parents=True)
        self.state = self.base / "state"
        self.managed = self.base / "etc" / "managed-settings.json"
        env = {k: v for k, v in os.environ.items() if k not in ENV_DROP}
        for patch in (mock.patch.dict(os.environ, env, clear=True),
                      mock.patch.object(sm, "managed_settings_file", lambda: self.managed)):
            patch.start()
            self.addCleanup(patch.stop)

    # ---- builders

    def plugin(self, root, name, skills=("s",), manifest=None, desc="Does one thing"):
        wj(root / ".claude-plugin" / "plugin.json", dict({"name": name}, **(manifest or {})))
        for s in skills:
            w(root / "skills" / s / "SKILL.md", skill("%s: %s" % (desc, s)))
        return root

    def synced(self, name, meta=None, row=None, **kw):
        acct = self.home / "plugins" / "synced" / "acct"
        mf = acct / "manifest.json"
        data = json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {"plugins": []}
        data["plugins"].append(dict({"name": name}, **(row or {})))
        wj(mf, data)
        if meta is not None:
            wj(acct / (name + ".meta.json"), meta)
        return self.plugin(acct / name, name, **kw)

    def marketplace(self, key, records=({"scope": "user"},), name=None, root=None, plugins_root=None, **kw):
        """Install `key` (<entry>@<marketplace>) with these installed_plugins.json records."""
        entry, mkt = key.split("@")
        proot = plugins_root or (self.home / "plugins")
        root = root or (proot / "cache" / mkt / entry / "1.0.0")
        self.plugin(root, name or entry, **kw)
        ip = proot / "installed_plugins.json"
        data = json.loads(ip.read_text(encoding="utf-8")) if ip.exists() else {"version": 2, "plugins": {}}
        data["plugins"][key] = [dict({"installPath": str(root), "version": "1.0.0"}, **r) for r in records]
        wj(ip, data)
        return root

    def skills_dir(self, name, **kw):
        return self.plugin(self.home / "skills" / name, name, **kw)

    def in_place(self, key, name=None, **kw):
        """`key` (<entry>@<marketplace>) as a relative-path plugin of a marketplace added from a local folder,
        which Claude Code serves in place, with no install record."""
        entry, mkt = key.split("@")
        market = self.base / "markets" / mkt
        cat = market / ".claude-plugin" / "marketplace.json"
        data = json.loads(cat.read_text(encoding="utf-8")) if cat.exists() else {"name": mkt, "plugins": []}
        data["plugins"].append({"name": entry, "source": "./" + entry})
        wj(cat, data)
        km = self.home / "plugins" / "known_marketplaces.json"
        known = json.loads(km.read_text(encoding="utf-8")) if km.exists() else {}
        known[mkt] = {"source": {"source": "directory", "path": str(market)}, "installLocation": str(market)}
        wj(km, known)
        return self.plugin(market / entry, name or entry, **kw)

    def settings(self, scope, obj, project=None):
        proj = project or self.project
        path = {"user": self.home / "settings.json", "project": proj / ".claude" / "settings.json",
                "local": proj / ".claude" / "settings.local.json", "managed": self.managed}[scope]
        wj(path, obj)

    # ---- readers

    def inv(self, project=None, home=None):
        return sm.build_inventory(sm.Ctx(home or self.home, project or self.project, self.state))

    def plugins(self, project=None):
        return {p["key"]: p for p in self.inv(project)["plugins"]}

    def items(self, project=None):
        return {i["id"]: i for i in self.inv(project)["items"]}

    def cli(self, *argv):
        return run_main(["--claude-home", self.home, "--project", self.project, "--state-dir", self.state]
                        + list(argv))

    def search(self, *argv):
        code, out, err = self.cli("search", "--json", *argv)
        self.assertEqual(code, 0, err)
        return [r["id"] for r in json.loads(out)["results"]]


class SyncSettingTests(Home):
    """syncClaudeAiPlugins and syncClaudeAiSkills: a false in user, local or managed settings turns the
    sync off; Claude Code ignores one in the project's .claude/settings.json (settings.md, the table of
    values a project file cannot set; settings-reference.md gives both keys the scope 'User, local, or
    managed')."""

    def setUp(self):
        super().setUp()
        self.synced("alpha")
        sk = self.home / "skills" / "synced" / "acct"
        wj(sk / "manifest.json", {"skills": [{"skillId": "pptx", "name": "pptx", "source": "anthropic"}]})
        w(sk / "pptx" / "SKILL.md", skill("Create PowerPoint presentation decks"))

    def test_a_project_file_cannot_turn_synced_plugins_off(self):
        self.settings("project", {"syncClaudeAiPlugins": False})
        self.assertTrue(self.plugins()["alpha@synced"]["enabled"])
        self.assertIn("alpha:s", self.search("does", "one", "thing"))

    def test_user_local_and_managed_files_turn_synced_plugins_off(self):
        for scope in ("user", "local", "managed"):
            with self.subTest(scope=scope):
                self.settings(scope, {"syncClaudeAiPlugins": False})
                p = self.plugins()["alpha@synced"]
                self.assertFalse(p["enabled"])
                self.assertIn("syncClaudeAiPlugins", p["enabled_reason"])
                self.settings(scope, {})

    def test_sync_skills_false_turns_claude_ai_skills_off(self):
        self.assertTrue(self.items()["anthropic-skills:pptx"]["enabled"])
        self.settings("user", {"syncClaudeAiSkills": False})
        inv = self.inv()
        self.assertFalse({i["id"]: i for i in inv["items"]}["anthropic-skills:pptx"]["enabled"])
        self.assertIs(inv["sync_claude_ai_skills"], False)
        self.assertNotIn("anthropic-skills:pptx", self.search("powerpoint", "presentation"))
        self.assertTrue(self.items()["alpha:s"]["enabled"], "the plugin sync is a separate switch")

    def test_a_project_file_cannot_turn_claude_ai_skills_off(self):
        self.settings("project", {"syncClaudeAiSkills": False})
        self.assertTrue(self.items()["anthropic-skills:pptx"]["enabled"])
        self.assertIn("anthropic-skills:pptx", self.search("powerpoint", "presentation"))


class ManagedSourceTests(Home):
    """managed-settings.d/*.json merge after managed-settings.json in name order; hidden files and other
    extensions are ignored, and nested blocks such as enabledPlugins merge key by key
    (managed-settings.md, 'Split a file-based policy across teams')."""

    def test_drop_ins_merge_after_the_base_file_in_name_order(self):
        # marketplace plugins: a managed id of a synced or skills-dir copy's name keeps that copy from loading
        for key in ("alpha@mkt", "gamma@mkt", "delta@mkt"):
            self.marketplace(key)
        self.settings("managed", {"enabledPlugins": {"alpha@mkt": False, "delta@mkt": True}})
        d = self.managed.parent / "managed-settings.d"
        wj(d / "20-second.json", {"enabledPlugins": {"alpha@mkt": True}})
        wj(d / "10-first.json", {"enabledPlugins": {"alpha@mkt": False, "gamma@mkt": True}})
        wj(d / ".30-hidden.json", {"enabledPlugins": {"alpha@mkt": False}})
        w(d / "40-notes.txt", '{"enabledPlugins": {"alpha@mkt": false}}')
        ps = self.plugins()
        self.assertTrue(ps["alpha@mkt"]["enabled"], "20-second.json comes last and wins")
        self.assertTrue(ps["gamma@mkt"]["enabled"])
        self.assertTrue(ps["delta@mkt"]["enabled"], "a key no drop-in mentions keeps the base value")
        code, out, err = self.cli("paths", "--json")
        listed = json.loads(out)["settings_files"]
        self.assertIn("managed:%s" % (d / "10-first.json"), listed)
        self.assertNotIn("managed:%s" % (d / ".30-hidden.json"), listed)

    def test_drop_ins_alone_also_count(self):
        self.synced("alpha")
        wj(self.managed.parent / "managed-settings.d" / "a.json", {"syncClaudeAiPlugins": False})
        self.assertFalse(self.plugins()["alpha@synced"]["enabled"])


class PluginCacheDirTests(Home):
    """CLAUDE_CODE_PLUGIN_CACHE_DIR moves the plugins root (installed_plugins.json and cache/); synced/
    stays under the Claude config dir (env-vars.md; plugins/loading.md, 'Find plugins on disk')."""

    def setUp(self):
        super().setUp()
        self.proot = self.base / "plugin-root"
        self.marketplace("tool@mkt", plugins_root=self.proot)
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        self.synced("alpha")

    def test_the_variable_moves_installed_plugins(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home),
                                          "CLAUDE_CODE_PLUGIN_CACHE_DIR": str(self.proot)}):
            inv = sm.build_inventory(sm.Ctx(None, self.project, self.state))
            code, out, err = run_main(["--project", self.project, "--state-dir", self.state, "paths", "--json"])
        keys = {p["key"] for p in inv["plugins"]}
        self.assertEqual(keys, {"tool@mkt", "alpha@synced"})
        self.assertEqual(json.loads(out)["plugins_root"], str(self.proot))

    def test_an_explicit_claude_home_ignores_the_variable(self):
        # A run against a fake --claude-home must not read the real plugin cache the variable names.
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_PLUGIN_CACHE_DIR": str(self.proot)}):
            keys = set(self.plugins())
        self.assertEqual(keys, {"alpha@synced"})


class MarketplaceStateTests(Home):
    """A marketplace plugin with no enabledPlugins entry stays off (settings-reference.md, enabledPlugins).
    A project or local install covers only its own project; user and managed installs cover every
    project (discover-plugins.md, 'Choose an install scope'). A true in the project's own settings does
    not install the plugin ('Enabled in project settings but not installed'); a true in the user's own
    settings, local settings or managed settings makes Claude Code fetch and load it (plugins/loading.md)."""

    def setUp(self):
        super().setUp()
        self.other = self.base / "other-project"
        self.other.mkdir()

    def test_no_enabled_plugins_entry_means_off(self):
        self.marketplace("tool@mkt")
        p = self.plugins()["tool@mkt"]
        self.assertFalse(p["enabled"])
        self.assertIn("no enabledPlugins entry", p["enabled_reason"])
        self.assertEqual(self.search("does", "one", "thing"), [])
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        self.assertTrue(self.plugins()["tool@mkt"]["enabled"])
        self.settings("local", {"enabledPlugins": {"tool@mkt": False}})
        self.assertFalse(self.plugins()["tool@mkt"]["enabled"], "local outranks user")

    def test_a_project_install_for_another_project_is_off_here(self):
        self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.other)}])
        self.settings("project", {"enabledPlugins": {"tool@mkt": True}}, project=self.other)
        self.assertTrue(self.plugins(self.other)["tool@mkt"]["enabled"], "on in its own project")
        p = self.plugins()["tool@mkt"]
        self.assertFalse(p["enabled"], "nothing enables it here")
        self.assertEqual((p["scope"], p["project_path"]), ("project", str(self.other)))

    def test_repo_settings_alone_do_not_install_it_here(self):
        self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.other)}])
        self.settings("project", {"enabledPlugins": {"tool@mkt": True}})
        p = self.plugins()["tool@mkt"]
        self.assertFalse(p["enabled"])
        self.assertIn("not installed for this project", p["enabled_reason"])
        self.assertIn("claude plugin install tool@mkt --scope project", p["enabled_reason"])

    def test_the_users_own_true_loads_it_without_a_record_for_this_project(self):
        self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.other)}])
        for scope in ("user", "local", "managed"):
            with self.subTest(scope=scope):
                self.settings(scope, {"enabledPlugins": {"tool@mkt": True}})
                self.assertTrue(self.plugins()["tool@mkt"]["enabled"])
                self.settings(scope, {})

    def test_a_local_install_counts_only_in_its_own_project(self):
        self.marketplace("tool@mkt", [{"scope": "local", "projectPath": str(self.other / "sub" / "..")}])
        self.settings("local", {"enabledPlugins": {"tool@mkt": True}}, project=self.other)
        self.assertTrue(self.plugins(self.other)["tool@mkt"]["enabled"], "projectPath is compared resolved")
        self.assertFalse(self.plugins()["tool@mkt"]["enabled"])

    def test_one_row_per_key_from_the_record_that_covers_this_project(self):
        here = self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.project)}],
                                root=self.home / "plugins" / "cache" / "mkt" / "tool" / "2.0.0")
        elsewhere = self.base / "cache-other" / "tool" / "1.0.0"
        self.plugin(elsewhere, "tool")
        ip = self.home / "plugins" / "installed_plugins.json"
        data = json.loads(ip.read_text(encoding="utf-8"))
        data["plugins"]["tool@mkt"].insert(0, {"scope": "project", "projectPath": str(self.other),
                                               "installPath": str(elsewhere), "version": "1.0.0"})
        wj(ip, data)
        self.settings("project", {"enabledPlugins": {"tool@mkt": True}})
        rows = [p for p in self.inv()["plugins"] if p["key"] == "tool@mkt"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["path"], str(here))
        self.assertTrue(rows[0]["enabled"])

    def test_the_enable_key_is_the_marketplace_entry_name(self):
        # enabledPlugins uses the entry name; components use the manifest name (manifest-reference.md).
        self.marketplace("short@mkt", name="long-name")
        self.settings("user", {"enabledPlugins": {"short@mkt": True}})
        p = self.plugins()["short@mkt"]
        self.assertTrue(p["enabled"])
        self.assertEqual(p["name"], "long-name")
        self.assertIn("long-name:s", self.items())

    def test_a_plugin_from_a_local_folder_marketplace_loads_in_place(self):
        # A relative-path plugin of a marketplace added from a local folder loads in place, with no
        # install for this project (plugins/loading.md, 'In-place and copied plugins').
        market = self.base / "market"
        wj(market / ".claude-plugin" / "marketplace.json",
           {"name": "mkt", "plugins": [{"name": "tool", "source": "./plugins/tool"}]})
        live = self.plugin(market / "plugins" / "tool", "tool", skills=("fresh",))
        wj(self.home / "plugins" / "known_marketplaces.json",
           {"mkt": {"source": {"source": "directory", "path": str(market)}, "installLocation": str(market)}})
        self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.other)}], skills=("stale",))
        self.settings("project", {"enabledPlugins": {"tool@mkt": True}})
        p = self.plugins()["tool@mkt"]
        self.assertTrue(p["enabled"])
        self.assertEqual(p["path"], str(live))
        self.assertIn("tool:fresh", self.items())

    def test_a_local_folder_marketplace_plugin_needs_no_install_record(self):
        # A file source counts when the file sits in <root>/.claude-plugin/, and that file is the catalog
        # whatever its name; a bare source name resolves under metadata.pluginRoot (marketplace-reference.md,
        # 'Relative path plugin source').
        market = self.base / "market"
        catalog = {"name": "mkt", "metadata": {"pluginRoot": "./plugins"}, "plugins": [{"name": "tool", "source": "tool"}]}
        wj(market / ".claude-plugin" / "team.json", catalog)
        live = self.plugin(market / "plugins" / "tool", "tool")
        for kind, path in (("directory", market), ("file", market / ".claude-plugin" / "team.json")):
            with self.subTest(source=kind):
                wj(self.home / "plugins" / "known_marketplaces.json",
                   {"mkt": {"source": {"source": kind, "path": str(path)}, "installLocation": str(path)}})
                wj(market / ".claude-plugin" / "marketplace.json", catalog if kind == "directory" else {"plugins": []})
                self.assertNotIn("tool@mkt", self.plugins(), "not loaded while nothing enables it")
                self.settings("project", {"enabledPlugins": {"tool@mkt": True}})
                p = self.plugins()["tool@mkt"]
                self.assertTrue(p["enabled"])
                self.assertEqual(p["path"], str(live))
                self.settings("project", {})

    def test_an_old_cache_layout_is_keyed_by_entry_name_and_off_without_an_entry(self):
        # cache/<marketplace>/<entry name>/<version>/ (plugins/loading.md, 'Find plugins on disk')
        self.plugin(self.home / "plugins" / "cache" / "mkt" / "short" / "1.0.0", "long-name")
        self.assertFalse(self.plugins()["short@mkt"]["enabled"])
        self.settings("user", {"enabledPlugins": {"short@mkt": True}})
        self.assertTrue(self.plugins()["short@mkt"]["enabled"])


class DefaultEnabledTests(Home):
    """@skills-dir: the manifest's defaultEnabled unless a settings file sets the key; @synced: on unless
    defaultEnabled is false or a settings file sets it false (plugins/loading.md, origin table)."""

    def test_skills_dir_plugin_with_default_enabled_false_is_off(self):
        self.skills_dir("quiet", manifest={"defaultEnabled": False})
        p = self.plugins()["quiet@skills-dir"]
        self.assertFalse(p["enabled"])
        self.assertIn("defaultEnabled", p["enabled_reason"])
        self.settings("user", {"enabledPlugins": {"quiet@skills-dir": True}})
        self.assertTrue(self.plugins()["quiet@skills-dir"]["enabled"])

    def test_synced_plugin_with_default_enabled_false_is_off(self):
        self.synced("quiet", manifest={"defaultEnabled": False})
        self.synced("loud")
        ps = self.plugins()
        self.assertFalse(ps["quiet@synced"]["enabled"])
        self.assertTrue(ps["loud@synced"]["enabled"])
        self.settings("user", {"enabledPlugins": {"quiet@synced": True}})
        self.assertTrue(self.plugins()["quiet@synced"]["enabled"])


class RequiredPluginTests(Home):
    """A plugin the organization marks as required on claude.ai loads even when settings turn it off
    (plugins/loading.md, 'Control which synced plugins load')."""

    def test_required_in_the_sidecar_stays_on(self):
        self.synced("req", meta={"installation_preference": "required"}, manifest={"defaultEnabled": False})
        self.synced("opt", meta={"installation_preference": "available"})
        self.settings("user", {"enabledPlugins": {"req@synced": False, "opt@synced": False}})
        ps = self.plugins()
        self.assertTrue(ps["req@synced"]["enabled"])
        self.assertTrue(ps["req@synced"]["required"])
        self.assertIn("required", ps["req@synced"]["enabled_reason"])
        self.assertFalse(ps["opt@synced"]["enabled"])
        self.assertFalse(ps["opt@synced"]["required"])

    def test_required_in_the_account_manifest_row(self):
        self.synced("req", row={"installationPreference": "required"})
        self.settings("project", {"enabledPlugins": {"req@synced": False}})
        p = self.plugins()["req@synced"]
        self.assertTrue(p["required"])
        self.assertTrue(p["enabled"])

    def test_a_true_in_managed_settings_makes_the_plugin_required(self):
        # plugins/loading.md, the scope table: managed `true` force-enables and no other source overrides it, so
        # the user can neither uninstall it into silence (the managed install or enable stays) nor turn it off
        self.marketplace("corp@mkt", [{"scope": "user"}, {"scope": "managed"}])
        self.marketplace("mine@mkt")
        self.synced("orgsync")
        self.skills_dir("local-kit")
        self.settings("user", {"enabledPlugins": {"corp@mkt": False, "mine@mkt": True, "local-kit@skills-dir": False}})
        self.settings("managed", {"enabledPlugins": {"corp@mkt": True, "orgsync@synced": True,
                                                     "local-kit@skills-dir": True, "blocked@mkt": False}})
        self.marketplace("blocked@mkt")
        ps = self.plugins()
        self.assertTrue(ps["corp@mkt"]["enabled"], ps["corp@mkt"]["enabled_reason"])
        self.assertTrue(ps["corp@mkt"]["required"], ps["corp@mkt"]["enabled_reason"])
        self.assertIn("managed settings", ps["corp@mkt"]["enabled_reason"])
        # a managed id holds its name, so Claude Code 2.1.337 loads no synced or ~/.claude/skills copy of it, the
        # copy whose own id it is included ('locked by managed settings'; see ManagedNameLockTests)
        for key in ("orgsync@synced", "local-kit@skills-dir"):
            with self.subTest(key=key):
                self.assertEqual((ps[key]["enabled"], ps[key]["required"], ps[key]["shadowed_by"]), (False, False, key))
                self.assertIn("managed settings", ps[key]["enabled_reason"])
        self.assertEqual(ps["corp@mkt"]["scope"], "user", "the row keeps the record that covers this project")
        self.assertEqual((ps["mine@mkt"]["enabled"], ps["mine@mkt"]["required"]), (True, False))
        self.assertEqual((ps["blocked@mkt"]["enabled"], ps["blocked@mkt"]["required"]), (False, False))
        self.assertTrue(all(i["required"] for i in self.inv()["items"] if i["plugin"] == "corp"))
        code, out, err = self.cli("report", "--json", "--no-record")
        self.assertEqual(code, 0, err)
        self.assertTrue({r["key"]: r for r in json.loads(out)["plugins"]}["corp@mkt"]["required"])

    def test_required_shows_in_inventory_and_report_json(self):
        self.synced("req", meta={"installation_preference": "required"})
        code, out, err = self.cli("inventory", "--json")
        self.assertTrue({p["key"]: p for p in json.loads(out)["plugins"]}["req@synced"]["required"])
        code, out, err = self.cli("report", "--json", "--no-record")
        row = {r["key"]: r for r in json.loads(out)["plugins"]}["req@synced"]
        self.assertTrue(row["required"])
        self.assertTrue(row["enabled"])


class NameConflictTests(Home):
    """When enabled plugins of different origins share a manifest name, Claude Code loads one copy: an id in
    managed enabledPlugins, then an installed marketplace plugin, then a skills-dir plugin, then a synced one
    (plugins/loading.md#name-conflicts). Two marketplace copies both load ('Hooks when two enabled plugins
    share a name')."""

    def test_an_installed_marketplace_copy_shadows_the_synced_copy(self):
        self.synced("tool")
        self.marketplace("tool@mkt")
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        ps = self.plugins()
        self.assertTrue(ps["tool@mkt"]["enabled"])
        self.assertIsNone(ps["tool@mkt"]["shadowed_by"])
        self.assertFalse(ps["tool@synced"]["enabled"])
        self.assertEqual(ps["tool@synced"]["shadowed_by"], "tool@mkt")
        self.assertIn("tool@mkt", ps["tool@synced"]["enabled_reason"])
        self.assertEqual(self.search("does", "one", "thing"), ["tool:s"], "one hit, not one per copy")
        self.assertEqual(len([i for i in self.inv()["items"] if i["enabled"]]), 1, "listed once")
        code, out, err = self.cli("overlaps", "--json", "--threshold", "0.1")
        self.assertEqual(json.loads(out)["clusters"], [], "a shadowed copy is no overlap partner")
        code, out, err = self.cli("report", "--json", "--no-record")
        report = json.loads(out)
        self.assertEqual({r["key"]: r for r in report["plugins"]}["tool@synced"]["shadowed_by"], "tool@mkt")
        self.assertEqual(report["totals"]["enabled_plugins"], 1)

    def test_a_disabled_copy_shadows_nothing(self):
        self.synced("tool")
        self.marketplace("tool@mkt")  # installed, but no enabledPlugins entry: off
        ps = self.plugins()
        self.assertTrue(ps["tool@synced"]["enabled"])
        self.assertIsNone(ps["tool@synced"]["shadowed_by"])
        self.assertEqual(self.search("does", "one", "thing"), ["tool:s"])

    def test_skills_dir_beats_synced_and_marketplace_beats_both(self):
        self.synced("tool")
        self.skills_dir("tool")
        ps = self.plugins()
        self.assertTrue(ps["tool@skills-dir"]["enabled"])
        self.assertEqual(ps["tool@synced"]["shadowed_by"], "tool@skills-dir")
        self.marketplace("tool@mkt")
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        ps = self.plugins()
        self.assertTrue(ps["tool@mkt"]["enabled"])
        self.assertEqual(ps["tool@skills-dir"]["shadowed_by"], "tool@mkt")
        self.assertEqual(ps["tool@synced"]["shadowed_by"], "tool@mkt")

    def test_a_managed_id_of_a_synced_copy_locks_that_copy_and_the_marketplace_copy_loads(self):
        # Claude Code 2.1.337: 'claude.ai-synced copy of "tool" ignored: plugin is locked by managed settings', also
        # for the copy's own id; marketplace copies are never locked by name
        self.synced("tool")
        self.marketplace("tool@mkt")
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        self.settings("managed", {"enabledPlugins": {"tool@synced": True}})
        ps = self.plugins()
        self.assertEqual((ps["tool@synced"]["enabled"], ps["tool@synced"]["shadowed_by"]), (False, "tool@synced"))
        self.assertEqual((ps["tool@mkt"]["enabled"], ps["tool@mkt"]["shadowed_by"]), (True, None))

    def test_manifest_names_are_compared_and_equal_ranks_all_load(self):
        self.marketplace("a@one", name="tool")
        self.marketplace("b@two", name="tool")
        self.synced("tool")
        self.settings("user", {"enabledPlugins": {"a@one": True, "b@two": True}})
        ps = self.plugins()
        self.assertTrue(ps["a@one"]["enabled"])
        self.assertTrue(ps["b@two"]["enabled"])
        self.assertEqual(ps["tool@synced"]["shadowed_by"], "a@one")

    def test_a_managed_marketplace_copy_holds_the_hooks_and_the_other_copy_still_loads(self):
        # 'When your organization's managed settings turn on one of the copies, that copy holds the name' (for
        # hooks); both marketplace copies are enabled. Only other origins are not loaded.
        corp = self.marketplace("tool@corp-mkt")
        pub = self.marketplace("tool@public-mkt")
        self.skills_dir("tool")
        for root, word in ((corp, "CORP"), (pub, "PUB")):
            wj(root / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
                {"type": "command", "command": "echo %s-HOOK" % word}]}]}})
            wj(root / ".mcp.json", {"mcpServers": {"srv-" + word.lower(): {"command": word.lower() + "-mcp"}}})
        self.settings("user", {"enabledPlugins": {"tool@public-mkt": True}})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True}})
        ps = self.plugins()
        self.assertTrue(ps["tool@corp-mkt"]["enabled"])
        self.assertTrue(ps["tool@corp-mkt"]["required"])
        self.assertTrue(ps["tool@public-mkt"]["enabled"])
        self.assertIsNone(ps["tool@public-mkt"]["shadowed_by"])
        self.assertFalse(ps["tool@public-mkt"]["required"])
        # its own field, so enabled_reason names only the setting that turns the copy on (audit step 8 reads it)
        self.assertEqual(ps["tool@public-mkt"]["enabled_reason"], "enabledPlugins true in user settings")
        self.assertEqual(ps["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")
        self.assertIsNone(ps["tool@corp-mkt"]["hooks_held_by"])
        self.assertEqual(ps["tool@skills-dir"]["shadowed_by"], "tool@corp-mkt")
        code, out, err = self.cli("report", "--json", "--no-record")
        rep = json.loads(out)
        self.assertEqual(rep["totals"]["enabled_plugins"], 2)
        self.assertEqual({r["key"]: r["hooks_held_by"] for r in rep["plugins"]},
                         {"tool@corp-mkt": None, "tool@public-mkt": "tool@corp-mkt", "tool@skills-dir": None})
        # the hooks that run are the managed copy's; the maps are keyed by plugin key, so twins do not collide
        self.assertEqual(rep["hooks"], {"tool@corp-mkt": [{"event": "SessionStart", "matcher": "",
                                                           "commands": ["echo CORP-HOOK"]}]})
        # both copies load, so the MCP servers of both start: only the hooks list leaves the held copy out
        self.assertEqual({k: [m["name"] for m in v] for k, v in rep["mcp"].items()},
                         {"tool@corp-mkt": ["srv-corp"], "tool@public-mkt": ["srv-pub"]})
        code, out, err = self.cli("report", "--json", "--no-record", "--plugin", "tool@public-mkt")
        view = json.loads(out)
        self.assertEqual((view["hooks"], list(view["mcp"])), ({}, ["tool@public-mkt"]))
        code, out, err = self.cli("report", "--no-record")
        hooks = out.split("## Hooks (run automatically)")[1].split("## MCP servers")[0]
        self.assertIn("tool@corp-mkt: SessionStart -> echo CORP-HOOK", hooks)
        self.assertNotIn("PUB-HOOK", hooks)
        mcp = out.split("## MCP servers")[1].split("## Cross-plugin")[0]
        self.assertIn("- tool@corp-mkt: srv-corp (stdio corp-mcp)", mcp)
        self.assertIn("- tool@public-mkt: srv-pub (stdio pub-mcp)", mcp)
        self.assertIn("- tool@public-mkt: on, enabledPlugins true in user settings; its hooks do not run: tool@corp-mkt "
                      "holds the plugin name", out)
        for key in ("tool@corp-mkt", "tool@public-mkt", "tool@skills-dir"):  # rows of the same name show the key
            self.assertIn("| %s |" % key, out)
        code, out, err = self.cli("inventory")
        self.assertIn("tool@public-mkt", out)

    def test_a_twin_without_hooks_gets_no_hooks_note_and_is_counted_once(self):
        self.marketplace("tool@corp-mkt")
        self.marketplace("tool@public-mkt")
        self.settings("user", {"enabledPlugins": {"tool@public-mkt": True}})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True}})
        ps = self.plugins()
        self.assertTrue(ps["tool@public-mkt"]["enabled"])
        self.assertIsNone(ps["tool@public-mkt"]["hooks_held_by"])
        code, out, err = self.cli("usage", "--json", "--no-record")
        self.assertEqual(json.loads(out)["unused_enabled_plugins"], ["tool"])
        code, out, err = self.cli("overlaps", "--json", "--threshold", "0.3")
        self.assertEqual(json.loads(out)["clusters"], [], "a copy is not a near-duplicate of itself")

    def test_a_managed_copy_without_hooks_does_not_hold_the_name_for_hooks(self):
        # Claude Code registers hooks copy by copy, the managed copy first, and passes over a copy that has no
        # hooks before it takes the name (code.claude.com/docs/en/plugins/loading.md, 'Hooks when two enabled
        # plugins share a name'), so the other copy's hooks run
        self.marketplace("tool@corp-mkt")
        pub = self.marketplace("tool@public-mkt")
        wj(pub / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo PUB-HOOK"}]}]}})
        self.settings("user", {"enabledPlugins": {"tool@public-mkt": True}})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True}})
        self.assertIsNone(self.plugins()["tool@public-mkt"]["hooks_held_by"])
        code, out, err = self.cli("report", "--json", "--no-record")
        self.assertEqual(code, 0, err)
        self.assertEqual(list(json.loads(out)["hooks"]), ["tool@public-mkt"])

    def test_usage_lists_the_hook_events_that_run_for_a_hook_only_name(self):
        pub = self.marketplace("guard@public-mkt", skills=())
        corp = self.marketplace("guard@corp-mkt", skills=())
        for root, event, cmd in ((pub, "SessionStart", "echo PUB-CONTEXT"), (corp, "PreToolUse", "corp-guard check")):
            wj(root / "hooks" / "hooks.json", {"hooks": {event: [{"hooks": [{"type": "command", "command": cmd}]}]}})
        self.settings("user", {"enabledPlugins": {"guard@public-mkt": True}})
        self.settings("managed", {"enabledPlugins": {"guard@corp-mkt": True}})

        def rows():
            code, out, err = self.cli("usage", "--json", "--no-record")
            self.assertEqual(code, 0, err)
            return [(r["plugin"], r["hook_events"]) for r in json.loads(out)["no_invocation_signal_plugins"]]

        self.assertEqual(rows(), [("guard", ["PreToolUse"])], "the public copy's hooks do not run")
        # with no managed entry the files do not show which copy holds the name: the events of both copies
        self.settings("managed", {})
        self.settings("user", {"enabledPlugins": {"guard@public-mkt": True, "guard@corp-mkt": True}})
        self.assertEqual(rows(), [("guard", ["PreToolUse", "SessionStart"])])

    def test_an_off_plugins_hooks_and_servers_are_not_listed_as_running(self):
        root = self.marketplace("noisy@mkt")  # installed with no enabledPlugins entry: off
        wj(root / "hooks" / "hooks.json", {"hooks": {"UserPromptSubmit": [{"hooks": [
            {"type": "command", "command": "noisy-inject"}]}]}})
        wj(root / ".mcp.json", {"mcpServers": {"noisy-srv": {"command": "noisy-mcp"}}})
        self.assertFalse(self.plugins()["noisy@mkt"]["enabled"])
        code, out, err = self.cli("report", "--json", "--no-record")
        rep = json.loads(out)
        self.assertEqual((rep["hooks"], rep["mcp"]), ({}, {}))
        code, out, err = self.cli("report", "--no-record")
        self.assertNotIn("noisy-inject", out.split("## Hooks (run automatically)")[1].split("## Cross-plugin")[0])

    def test_copies_that_share_a_key_keep_their_hooks_servers_and_labels_apart(self):
        # two folders under ~/.claude/skills whose manifests give one name have one key, name@skills-dir
        for n in ("a", "b"):
            root = self.plugin(self.home / "skills" / ("tool-" + n), "tool")
            wj(root / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
                {"type": "command", "command": "echo %s-HOOK" % n.upper()}]}]}})
            wj(root / ".mcp.json", {"mcpServers": {"srv-" + n: {"command": "srv-" + n}}})
        code, out, err = self.cli("report", "--json", "--no-record")
        rep = json.loads(out)
        self.assertEqual([c for h in rep["hooks"]["tool@skills-dir"] for c in h["commands"]], ["echo A-HOOK", "echo B-HOOK"])
        self.assertEqual([m["name"] for m in rep["mcp"]["tool@skills-dir"]], ["srv-a", "srv-b"])
        for argv in (("report", "--no-record"), ("inventory",)):
            code, out, err = self.cli(*argv)
            for n in ("a", "b"):
                self.assertIn("tool@skills-dir (tool-%s)" % n, out, argv)

    def test_the_inventory_table_shows_a_long_twin_key_whole(self):
        keys = ("frontend-design@claude-plugins-official", "frontend-design@claude-plugins-official-fork")
        for key in keys:
            self.marketplace(key)
        self.settings("user", {"enabledPlugins": {k: True for k in keys}})
        code, out, err = self.cli("inventory")
        self.assertEqual(code, 0, err)
        for key in keys:
            self.assertIn(key + " ", out)

    def test_same_named_entries_of_other_origins_or_kinds_are_still_near_duplicates(self):
        # only a plugin's twin copies are left out of overlaps: a personal and a project skill of one name, a
        # skill and a command of one name, are duplicates the audit must see (one of them shadows the other)
        desc = "Deploy the web service to production with blue green rollout, health checks and automatic rollback"
        w(self.home / "skills" / "deploy" / "SKILL.md", skill(desc))
        w(self.project / ".claude" / "skills" / "deploy" / "SKILL.md", skill(desc + " for this repo"))
        code, out, err = self.cli("overlaps", "--cross-plugin", "--threshold", "0.4", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([(c["members"], c["plugins"]) for c in json.loads(out)["clusters"]],
                         [(["deploy", "deploy"], ["project", "user"])])
        code, out, err = self.cli("report", "--json", "--no-record", "--threshold", "0.4")
        self.assertEqual([c["members"] for c in json.loads(out)["overlap_clusters"]], [["deploy", "deploy"]])
        ops = self.skills_dir("ops", skills=("deploy",), desc=desc)
        w(ops / "commands" / "deploy.md", skill(desc + ": deploy"))
        code, out, err = self.cli("overlaps", "--threshold", "0.4", "--json")
        pairs = [tuple(p[1:]) for p in json.loads(out)["pairs"]]
        self.assertIn(("ops:deploy", "ops:deploy"), pairs)

    def test_paths_makes_the_snapshots_folder_so_a_first_redirect_into_it_works(self):
        # the agent runs `paths` first, then sends big output to <state dir>/snapshots/ with a shell redirect,
        # which fails before the CLI starts when the folder is missing
        self.assertFalse((self.state / "snapshots").exists())
        code, out, err = self.cli("paths", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["snapshots_dir"], str(self.state / "snapshots"))
        self.assertTrue((self.state / "snapshots").is_dir())


class ManagedNameLockTests(Home):
    """An id in managed enabledPlugins holds its name, true or false, installed or not: Claude Code loads no
    ~/.claude/skills or synced copy of that name ('the name "tool" is already taken by managed settings'),
    while marketplace copies still load (plugins/loading.md#name-conflicts, item 1). The name is the part of the
    id before '@' (InstalledNameLockTests has the manifest names of installed plugins). A synced copy is let
    through when its sidecar names the marketplace of a managed id that is true (AdmittedSyncedCopyTests).
    Checked against Claude Code 2.1.337 (`claude plugin list --json` and the hooks `claude -p` runs)."""

    def hooked(self, root, word):
        wj(root / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo %s-HOOK" % word}]}]}})
        return root

    def assert_locked(self, p, by):
        self.assertEqual((p["enabled"], p["required"], p["shadowed_by"]), (False, False, by), p["enabled_reason"])
        self.assertIn("managed settings", p["enabled_reason"])
        self.assertTrue(p["enabled_reason"].startswith("not loaded: "), p["enabled_reason"])

    def test_a_managed_id_locks_its_name_for_skills_dir_and_synced_copies(self):
        self.hooked(self.skills_dir("tool"), "LOCAL")
        self.hooked(self.synced("kit"), "SYNCED")
        for value in (False, True):  # tool@corp-mkt and kit@corp-mkt are not installed
            with self.subTest(value=value):
                self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": value, "Kit@Corp-Mkt": value}})
                ps = self.plugins()
                self.assert_locked(ps["tool@skills-dir"], "tool@corp-mkt")
                self.assert_locked(ps["kit@synced"], "Kit@Corp-Mkt")
                code, out, err = self.cli("report", "--json", "--no-record")
                rep = json.loads(out)
                self.assertEqual((rep["hooks"], rep["totals"]["enabled_plugins"]), ({}, 0))
                self.assertEqual(self.search("does", "one", "thing"), [])
                code, out, err = self.cli("report", "--no-record")
                self.assertNotIn("LOCAL-HOOK", out.split("## Hooks (run automatically)")[1])

    def test_marketplace_copies_still_load(self):
        self.marketplace("tool@public-mkt")
        self.settings("user", {"enabledPlugins": {"tool@public-mkt": True}})
        for value in (False, True):
            with self.subTest(value=value):
                self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": value}})
                p = self.plugins()["tool@public-mkt"]
                self.assertEqual((p["enabled"], p["shadowed_by"]), (True, None))

    def test_a_bare_key_a_value_that_is_not_a_boolean_and_other_scopes_lock_nothing(self):
        self.skills_dir("tool")
        self.synced("kit")
        for scope, entries in (("managed", {"tool": False, "kit": False}),
                               ("managed", {"tool@corp-mkt": "no", "kit@corp-mkt": 0}),
                               ("user", {"tool@corp-mkt": False, "kit@corp-mkt": False}),
                               ("local", {"tool@corp-mkt": False, "kit@corp-mkt": False})):
            with self.subTest(scope=scope, entries=entries):
                self.settings(scope, {"enabledPlugins": entries})
                ps = self.plugins()
                for key in ("tool@skills-dir", "kit@synced"):
                    self.assertEqual((ps[key]["enabled"], ps[key]["shadowed_by"]), (True, None), key)
                self.settings(scope, {})

    def test_the_name_is_the_ids_name_part_not_the_folder(self):
        self.plugin(self.home / "skills" / "tool", "x")  # folder tool, manifest name x
        self.settings("managed", {"enabledPlugins": {"x@corp-mkt": False}})
        self.assert_locked(self.plugins()["x@skills-dir"], "x@corp-mkt")

    def test_a_managed_entry_for_the_copys_own_id_locks_it_too(self):
        self.skills_dir("tool")
        self.synced("kit")
        self.settings("managed", {"enabledPlugins": {"tool@skills-dir": True, "kit@synced": True}})
        ps = self.plugins()
        self.assert_locked(ps["tool@skills-dir"], "tool@skills-dir")
        self.assert_locked(ps["kit@synced"], "kit@synced")

    def test_a_synced_copy_attributed_to_a_managed_marketplace_loads(self):
        # admitted when every managed id of its name is true and one of them names the marketplace that its
        # <folder>.meta.json sidecar gives (letter case aside); the account manifest row does not count
        self.synced("tool", meta={"marketplace_name": "Corp-Mkt"})
        self.synced("kit", row={"marketplaceName": "corp-mkt"})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True, "kit@corp-mkt": True}})
        ps = self.plugins()
        self.assertEqual((ps["tool@synced"]["enabled"], ps["tool@synced"]["shadowed_by"]), (True, None))
        self.assertEqual(ps["tool@synced"]["enabled_reason"], AdmittedSyncedCopyTests.ON)
        self.assert_locked(ps["kit@synced"], "kit@corp-mkt")
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": False}})
        self.assert_locked(self.plugins()["tool@synced"], "tool@corp-mkt")

    def test_a_locked_copy_keeps_a_claude_ai_requirement(self):
        self.synced("tool", meta={"installation_preference": "required"})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": False}})
        p = self.plugins()["tool@synced"]
        self.assertEqual((p["enabled"], p["required"], p["shadowed_by"]), (False, True, "tool@corp-mkt"))


class InstalledNameLockTests(Home):
    """A marketplace plugin that Claude Code loads, on or off, holds its manifest name against ~/.claude/skills
    copies ('the name "tool" is already taken by an installed plugin (x@corp-mkt)'). Claude Code loads each
    marketplace plugin that a settings file of any scope names in enabledPlugins, true or false, and that is
    installed for this project or served in place from a local-folder marketplace; one with no entry, one
    installed only for another project and one whose hooks file it refuses hold nothing. Manifest names are
    compared exactly, letter case included, and synced copies are not held. Checked against Claude Code 2.1.337
    (`claude plugin list --json` and the hooks `claude -p` runs)."""

    def setUp(self):
        super().setUp()
        root = self.skills_dir("tool")
        wj(root / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo LOCAL-HOOK"}]}]}})

    def only(self, scope, entries):
        """enabledPlugins `entries` in `scope` and in no other settings file."""
        for s in ("user", "project", "local", "managed"):
            self.settings(s, {"enabledPlugins": entries} if s == scope else {})

    def local(self):
        p = self.plugins()["tool@skills-dir"]
        return p["enabled"], p["shadowed_by"]

    def assert_held(self, by="x@corp-mkt"):
        p = self.plugins()["tool@skills-dir"]
        self.assertEqual((p["enabled"], p["required"], p["shadowed_by"]), (False, False, by), p["enabled_reason"])
        self.assertEqual(p["enabled_reason"], "not loaded: %s, an installed plugin, holds the plugin name" % by)
        code, out, err = self.cli("report", "--json", "--no-record")
        self.assertNotIn("tool@skills-dir", json.loads(out)["hooks"])
        self.assertEqual(self.search("does", "one", "thing"), [])

    def test_an_installed_plugin_set_false_in_any_scope_holds_its_name(self):
        self.marketplace("x@corp-mkt", name="tool")
        for scope in ("user", "project", "local", "managed"):
            with self.subTest(scope=scope):
                self.only(scope, {"x@corp-mkt": False})
                self.assertFalse(self.plugins()["x@corp-mkt"]["enabled"])
                self.assert_held()
        self.only("user", {})
        self.assertEqual(self.local(), (True, None), "with no enabledPlugins entry Claude Code does not load it")

    def test_a_synced_copy_is_not_held_by_a_plugin_that_is_off(self):
        # the held ~/.claude/skills copy does not load, so it does not shadow the synced copy either
        self.marketplace("x@corp-mkt", name="tool")
        self.synced("tool")
        self.settings("user", {"enabledPlugins": {"x@corp-mkt": False}})
        ps = self.plugins()
        self.assertEqual((ps["tool@skills-dir"]["enabled"], ps["tool@skills-dir"]["shadowed_by"]), (False, "x@corp-mkt"))
        self.assertEqual((ps["tool@synced"]["enabled"], ps["tool@synced"]["shadowed_by"]), (True, None))

    def test_manifest_names_are_compared_exactly(self):
        # an installed plugin named "Tool" holds nothing against a copy named "tool", managed or not, off or on
        self.marketplace("x@corp-mkt", name="Tool")
        for scope, value in (("managed", False), ("managed", True), ("user", False), ("user", True)):
            with self.subTest(scope=scope, value=value):
                self.only(scope, {"x@corp-mkt": value})
                self.assertEqual(self.plugins()["x@corp-mkt"]["enabled"], value)
                self.assertEqual(self.local(), (True, None))
                code, out, err = self.cli("report", "--json", "--no-record")
                self.assertIn("tool@skills-dir", json.loads(out)["hooks"])

    def test_an_install_for_another_project_holds_nothing(self):
        self.marketplace("x@corp-mkt", [{"scope": "project", "projectPath": str(self.base / "elsewhere")}],
                         name="tool")
        self.settings("user", {"enabledPlugins": {"x@corp-mkt": False}})
        self.assertEqual(self.local(), (True, None))

    def test_a_plugin_served_in_place_holds_its_name_on_or_off(self):
        self.in_place("x@corp-mkt", name="tool")
        self.assertEqual(self.local(), (True, None), "no entry: not loaded")
        for scope in ("managed", "user", "project"):
            with self.subTest(scope=scope):
                self.only(scope, {"x@corp-mkt": False})
                self.assert_held()
        self.only("managed", {"x@corp-mkt": True})
        p = self.plugins()["tool@skills-dir"]
        self.assertEqual((p["enabled"], p["shadowed_by"]), (False, "x@corp-mkt"))

    def test_a_plugin_claude_code_refuses_holds_nothing(self):
        root = self.marketplace("x@corp-mkt", name="tool")
        wj(root / "hooks" / "hooks.json", {"hooks": []})
        for value in (True, False):
            with self.subTest(value=value):
                self.only("user", {"x@corp-mkt": value})
                self.assertFalse(self.plugins()["x@corp-mkt"]["enabled"])
                self.assertEqual(self.local(), (True, None))


class HookSettingTests(Home):
    """disableAllHooks and allowManagedHooksOnly (settings-reference.md): the plugins stay on, but their hooks do
    not run. disableAllHooks follows settings precedence, so a later scope's false overrides an earlier true. A
    true in user, project or local settings, or allowManagedHooksOnly true in managed settings, keeps only the
    hooks of plugins set true in managed enabledPlugins, matched on the full plugin@marketplace id; disableAllHooks
    true in managed settings stops every plugin's hooks. Checked against Claude Code 2.1.337."""

    ALL = ["corpguard@corp-mkt", "hooky@skills-dir", "pubhook@public-mkt"]

    def setUp(self):
        super().setUp()
        self.hooked(self.marketplace("corpguard@corp-mkt", skills=()), "PreToolUse", "corp-guard")
        pub = self.hooked(self.marketplace("pubhook@public-mkt", skills=()), "SessionStart", "pub-inject-context")
        wj(pub / ".mcp.json", {"mcpServers": {"pub-srv": {"command": "pub-mcp"}}})
        self.hooked(self.skills_dir("hooky", skills=()), "UserPromptSubmit", "hooky-inject")
        self.user = {"enabledPlugins": {"pubhook@public-mkt": True}}
        self.policy = {"enabledPlugins": {"corpguard@corp-mkt": True}}
        self.settings("user", self.user)
        self.settings("managed", self.policy)

    def hooked(self, root, event, cmd):
        wj(root / "hooks" / "hooks.json", {"hooks": {event: [{"hooks": [{"type": "command", "command": cmd}]}]}})
        return root

    def report(self, *argv):
        code, out, err = self.cli("report", "--json", "--no-record", *argv)
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def running(self):
        return sorted(self.report()["hooks"])

    def stopped(self, rep=None):
        return {r["key"]: r["hooks_disabled_by"] for r in (rep or self.report())["plugins"]}

    def test_without_these_settings_every_plugin_hook_runs(self):
        rep = self.report()
        self.assertEqual(sorted(rep["hooks"]), self.ALL)
        self.assertEqual(self.stopped(rep), dict.fromkeys(self.ALL))

    def test_disable_all_hooks_outside_managed_settings_keeps_only_the_managed_plugins_hooks(self):
        for scope in ("user", "project", "local"):
            with self.subTest(scope=scope):
                self.settings(scope, dict(self.user if scope == "user" else {}, disableAllHooks=True))
                rep = self.report()
                self.assertEqual(sorted(rep["hooks"]), ["corpguard@corp-mkt"])
                why = "disableAllHooks true in %s settings" % scope
                self.assertEqual(self.stopped(rep), {"corpguard@corp-mkt": None, "hooky@skills-dir": why,
                                                     "pubhook@public-mkt": why})
                # the plugins stay on (`claude plugin list` still shows them enabled); only their hooks stop
                self.assertEqual({r["key"]: (r["enabled"], r["enabled_reason"], r["required"]) for r in rep["plugins"]},
                                 {"corpguard@corp-mkt": (True, "enabledPlugins true in managed settings", True),
                                  "hooky@skills-dir": (True, "on by default", False),
                                  "pubhook@public-mkt": (True, "enabledPlugins true in user settings", False)})
                self.assertEqual(list(rep["mcp"]), ["pubhook@public-mkt"], "MCP servers still start")
                self.settings(scope, self.user if scope == "user" else {})

    def test_a_later_scope_wins_and_values_that_are_not_booleans_are_ignored(self):
        self.settings("user", dict(self.user, disableAllHooks=True))
        self.settings("project", {"disableAllHooks": "false"})
        self.assertEqual(self.running(), ["corpguard@corp-mkt"], "a string is no boolean: the user's true stands")
        self.settings("project", {"disableAllHooks": False})
        self.assertEqual(self.running(), self.ALL, "the project's false overrides the user's true")
        self.settings("local", {"disableAllHooks": True})
        self.assertEqual(self.running(), ["corpguard@corp-mkt"], "local settings come after project settings")
        self.settings("managed", dict(self.policy, disableAllHooks=False))
        self.assertEqual(self.running(), self.ALL, "managed settings come last")
        # each in a file of its own: Claude Code 2.1.337 skips a whole settings file that holds a value of the wrong type
        self.settings("user", self.user)
        self.settings("project", {})
        self.settings("managed", self.policy)
        self.settings("local", {"disableAllHooks": "yes"})
        wj(self.managed.parent / "managed-settings.d" / "10-hooks.json", {"allowManagedHooksOnly": 1})
        self.assertEqual(self.running(), self.ALL)

    def test_allow_managed_hooks_only_keeps_only_the_managed_plugins_hooks(self):
        why = "allowManagedHooksOnly true in managed settings"
        dropin = self.managed.parent / "managed-settings.d" / "10-hooks.json"
        # the full id counts: a true for the same name from another marketplace keeps nothing
        policy = {"enabledPlugins": dict(self.policy["enabledPlugins"], **{"pubhook@other-mkt": True})}
        for where in ("file", "drop-in"):
            with self.subTest(where=where):
                if where == "file":
                    self.settings("managed", dict(policy, allowManagedHooksOnly=True))
                else:
                    self.settings("managed", policy)
                    wj(dropin, {"allowManagedHooksOnly": True})
                rep = self.report()
                self.assertEqual(sorted(rep["hooks"]), ["corpguard@corp-mkt"])
                self.assertEqual(self.stopped(rep), {"corpguard@corp-mkt": None, "hooky@skills-dir": why,
                                                     "pubhook@public-mkt": why})
        wj(dropin, {"allowManagedHooksOnly": False})  # merged after the file, so its false wins
        self.settings("managed", dict(policy, allowManagedHooksOnly=True))
        self.assertEqual(self.running(), self.ALL)

    def test_allow_managed_hooks_only_counts_only_in_managed_settings(self):
        self.settings("user", dict(self.user, allowManagedHooksOnly=True))
        self.settings("local", {"allowManagedHooksOnly": True})
        self.assertEqual(self.running(), self.ALL)

    def test_disable_all_hooks_in_managed_settings_stops_every_plugin_hook(self):
        # the managed file or a drop-in: the hooks of plugins set true in managed enabledPlugins stop too
        dropin = self.managed.parent / "managed-settings.d" / "10-hooks.json"
        self.settings("user", dict(self.user, disableAllHooks=False))
        for where in ("file", "drop-in"):
            with self.subTest(where=where):
                if where == "file":
                    self.settings("managed", dict(self.policy, disableAllHooks=True))
                else:
                    self.settings("managed", self.policy)
                    wj(dropin, {"disableAllHooks": True})
                rep = self.report()
                self.assertEqual(rep["hooks"], {})
                self.assertEqual(self.stopped(rep), dict.fromkeys(self.ALL, "disableAllHooks true in managed settings"))
                self.assertTrue({r["key"]: r for r in rep["plugins"]}["corpguard@corp-mkt"]["required"])

    def test_the_text_report_and_plugin_views_say_why_the_hooks_do_not_run(self):
        self.settings("user", dict(self.user, disableAllHooks=True))
        code, out, err = self.cli("report", "--no-record")
        self.assertEqual(code, 0, err)
        hooks = out.split("## Hooks (run automatically)")[1].split("## MCP servers")[0]
        self.assertIn("- corpguard@corp-mkt: PreToolUse -> corp-guard", hooks)
        for cmd in ("pub-inject-context", "hooky-inject"):
            self.assertNotIn(cmd, hooks)
        self.assertIn("- pubhook@public-mkt: on, enabledPlugins true in user settings; its hooks do not run: "
                      "disableAllHooks true in user settings |", out)
        self.assertIn("- hooky@skills-dir: on, on by default; its hooks do not run: disableAllHooks true in user "
                      "settings |", out)
        view = self.report("--plugin", "pubhook")
        self.assertEqual((view["hooks"], list(view["mcp"])), ({}, ["pubhook@public-mkt"]))
        self.assertEqual(self.stopped(view), {"pubhook@public-mkt": "disableAllHooks true in user settings"})
        code, out, err = self.cli("inventory", "--json", "--plugin", "hooky")
        self.assertEqual(json.loads(out)["plugins"][0]["hooks_disabled_by"], "disableAllHooks true in user settings")

    def test_usage_lists_only_the_hook_events_that_run(self):
        def rows(*argv):
            code, out, err = self.cli("usage", "--json", "--no-record", *argv)
            self.assertEqual(code, 0, err)
            return {r["plugin"]: (r["hook_events"], r["note"]) for r in json.loads(out)["no_invocation_signal_plugins"]}

        self.assertEqual(rows()["hooky"][0], ["UserPromptSubmit"])
        self.settings("user", dict(self.user, disableAllHooks=True))
        got = rows()
        self.assertEqual(sorted(got), ["corpguard", "hooky"], "pubhook has an MCP server: it is measurable")
        self.assertEqual(got["corpguard"][0], ["PreToolUse"])
        self.assertEqual(got["hooky"], ([], "its hooks do not run: disableAllHooks true in user settings; "
                                            "use not measurable"))
        code, out, err = self.cli("report", "--no-record")
        self.assertIn("- hooky: its hooks do not run: disableAllHooks true in user settings; use not measurable "
                      "(hooks: -)", out)


    def test_usage_says_when_claude_code_knows_none_of_a_plugins_hook_events(self):
        self.hooked(self.home / "skills" / "hooky", "userPromptSubmit", "hooky-inject")
        code, out, err = self.cli("usage", "--json", "--no-record")
        got = {r["plugin"]: (r["hook_events"], r["note"]) for r in json.loads(out)["no_invocation_signal_plugins"]}
        self.assertEqual(got["hooky"], ([], "its hooks do not run: Claude Code 2.1.337 knows no hook event named "
                                            "userPromptSubmit; use not measurable"))


class HooksConfigTests(Home):
    """Which copy holds the name for hooks follows the hooks config Claude Code loads for the managed copy: a
    hooks file with a top-level `hooks` object that has at least one event (an empty list counts), or inline
    manifest hooks, which are a bare event map. A hooks file without the `hooks` wrapper is not loaded at all
    ('hooks.json must have `hooks` ... or `modules`'): its hooks do not run, and the plugin gets an issue.
    Checked against Claude Code 2.1.337 (`claude -p` with hooks that leave markers)."""

    def setUp(self):
        super().setUp()
        self.corp = self.marketplace("tool@corp-mkt")
        self.pub = self.marketplace("tool@public-mkt")
        wj(self.pub / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo PUB-HOOK"}]}]}})
        self.settings("user", {"enabledPlugins": {"tool@public-mkt": True}})
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True}})

    def corp_hooks(self, hooks_json=None, manifest_hooks=None):
        hj = self.corp / "hooks" / "hooks.json"
        if hj.exists():
            hj.unlink()
        if hooks_json is not None:
            wj(hj, hooks_json)
        wj(self.corp / ".claude-plugin" / "plugin.json",
           dict({"name": "tool"}, **({} if manifest_hooks is None else {"hooks": manifest_hooks})))

    def report(self):
        code, out, err = self.cli("report", "--json", "--no-record")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def corp_issues(self, rep):
        return [i for x in rep["issues"] if x["id"] == "tool@corp-mkt" for i in x["issues"]]

    def test_a_managed_copy_with_an_empty_event_list_holds_the_name(self):
        for label, hooks_json, manifest_hooks in (("hooks.json", {"hooks": {"SessionStart": []}}, None),
                                                  ("plugin.json", None, {"SessionStart": []})):
            with self.subTest(where=label):
                self.corp_hooks(hooks_json, manifest_hooks)
                self.assertEqual(self.plugins()["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")
                rep = self.report()
                self.assertEqual(rep["hooks"], {})
                self.assertEqual(self.corp_issues(rep), [])

    def test_a_managed_copy_with_no_events_holds_nothing(self):
        for hooks_json in ({"hooks": {}}, {"hooks": {}, "description": "none yet"}):
            with self.subTest(hooks_json=hooks_json):
                self.corp_hooks(hooks_json)
                self.assertIsNone(self.plugins()["tool@public-mkt"]["hooks_held_by"])
                self.assertEqual(list(self.report()["hooks"]), ["tool@public-mkt"])

    def test_a_hooks_file_without_the_hooks_wrapper_is_not_loaded(self):
        corp_map = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo CORP-HOOK"}]}]}
        for label, hooks_json, manifest_hooks, path in (
                ("unwrapped", corp_map, None, "hooks/hooks.json"),
                ("empty", {}, None, "hooks/hooks.json"),
                ("listed file", None, "./extra-hooks.json", "extra-hooks.json")):
            with self.subTest(case=label):
                self.corp_hooks(hooks_json, manifest_hooks)
                extra = self.corp / "extra-hooks.json"
                if manifest_hooks:
                    wj(extra, corp_map)
                elif extra.exists():
                    extra.unlink()
                ps = self.plugins()
                self.assertEqual(ps["tool@corp-mkt"]["hooks"], [])
                self.assertIsNone(ps["tool@public-mkt"]["hooks_held_by"], "a config that is not loaded holds nothing")
                rep = self.report()
                self.assertEqual(list(rep["hooks"]), ["tool@public-mkt"])
                issues = self.corp_issues(rep)
                self.assertEqual(len(issues), 1, issues)
                self.assertTrue(issues[0].startswith("hooks-not-loaded: %s " % path), issues)
                self.assertEqual(issues, [i for i in ps["tool@corp-mkt"]["issues"]])
                code, out, err = self.cli("report", "--no-record")
                self.assertNotIn("CORP-HOOK", out)
                self.assertIn("- tool@corp-mkt: hooks-not-loaded: %s " % path, out)

    def test_wrapped_inline_manifest_hooks_are_not_loaded(self):
        # inline hooks are a bare event map: Claude Code reads a `hooks` key in it as an unknown event
        self.corp_hooks(None, {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo CORP"}]}]}})
        ps = self.plugins()
        self.assertEqual(ps["tool@corp-mkt"]["hooks"], [])
        self.assertIsNone(ps["tool@public-mkt"]["hooks_held_by"])
        self.assertTrue(any(i.startswith("hooks-not-loaded: .claude-plugin/plugin.json ")
                            for i in ps["tool@corp-mkt"]["issues"]), ps["tool@corp-mkt"]["issues"])

    def test_events_claude_code_does_not_know_hold_nothing_and_do_not_run(self):
        # event names are matched exactly: Claude Code skips any other ('unknown hook event; entry ignored')
        cmd = {"hooks": [{"type": "command", "command": "echo CORP-HOOK"}]}
        for label, hooks_json, manifest_hooks in (
                ("hooks.json", {"hooks": {"sessionStart": [cmd], "NotAnEvent": [cmd]}}, None),
                ("plugin.json", None, {"sessionStart": [cmd], "NotAnEvent": [cmd]})):
            with self.subTest(where=label):
                self.corp_hooks(hooks_json, manifest_hooks)
                ps = self.plugins()
                self.assertTrue(ps["tool@corp-mkt"]["enabled"])
                self.assertEqual(ps["tool@corp-mkt"]["hooks"], [])
                self.assertIsNone(ps["tool@public-mkt"]["hooks_held_by"], "a config with no known event holds nothing")
                rep = self.report()
                self.assertEqual(list(rep["hooks"]), ["tool@public-mkt"])
                issues = self.corp_issues(rep)
                self.assertEqual(len(issues), 1, issues)
                self.assertTrue(issues[0].startswith("hooks-not-loaded: "), issues)
                for name in ("`sessionStart`", "`NotAnEvent`"):
                    self.assertIn(name, issues[0])
                code, out, err = self.cli("report", "--no-record")
                self.assertNotIn("CORP-HOOK", out.split("## Hooks (run automatically)")[1].split("## MCP servers")[0])

    def test_an_event_name_it_skips_is_still_checked_for_hidden_characters(self):
        # a skipped event is not listed among the hooks, but its name is still flagged
        cmd = {"hooks": [{"type": "command", "command": "echo CORP-HOOK"}]}
        self.corp_hooks({"hooks": {"Session\u200bStart": [cmd]}})
        p = self.plugins()["tool@corp-mkt"]
        self.assertEqual(p["hooks"], [])
        self.assertTrue(any(i.startswith("hidden-characters") for i in p["issues"]), p["issues"])

    def test_a_known_event_beside_unknown_ones_holds_the_name(self):
        def cmd(word):
            return {"hooks": [{"type": "command", "command": "echo %s" % word}]}

        self.corp_hooks({"hooks": {"sessionStart": [cmd("CORP-START")], "Stop": [cmd("CORP-STOP")]}})
        ps = self.plugins()
        self.assertEqual([h["event"] for h in ps["tool@corp-mkt"]["hooks"]], ["Stop"])
        self.assertEqual(ps["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")

    def test_entries_claude_code_skips_do_not_run_but_their_event_still_holds_the_name(self):
        # a matcher or hook entry Claude Code cannot read is dropped ('entry ignored'); the event stays, even emptied
        ok = {"type": "command", "command": "echo CORP-OK"}
        self.corp_hooks({"hooks": {"SessionStart": ["x", {"matcher": 3, "hooks": [ok]},
                                                    {"hooks": [{"type": "bogus"}, {"type": "command"}, ok]}]}})
        ps = self.plugins()
        self.assertEqual([(h["event"], h["commands"]) for h in ps["tool@corp-mkt"]["hooks"]],
                         [("SessionStart", ["echo CORP-OK"])])
        self.assertEqual(ps["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")
        issues = ps["tool@corp-mkt"]["issues"]
        self.assertEqual(len(issues), 1, issues)
        for part in ("hooks-not-loaded: hooks/hooks.json", "SessionStart.0", "SessionStart.1", "SessionStart.2.hooks.0"):
            self.assertIn(part, issues[0])
        for label, hooks_json, manifest_hooks in (("hooks.json", {"hooks": {"SessionStart": ["x"]}}, None),
                                                  ("plugin.json", None, {"SessionStart": ["x"]})):
            with self.subTest(emptied=label):
                self.corp_hooks(hooks_json, manifest_hooks)
                ps = self.plugins()
                self.assertEqual(ps["tool@corp-mkt"]["hooks"], [])
                self.assertEqual(ps["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")
        # an event whose value is not a list, and that holds no PreToolUse hooks, is dropped: it holds nothing
        self.corp_hooks({"hooks": {"PreToolUse": None, "SessionStart": "x"}})
        ps = self.plugins()
        self.assertTrue(ps["tool@corp-mkt"]["enabled"])
        self.assertIsNone(ps["tool@public-mkt"]["hooks_held_by"])
        self.assertEqual([i.split(":")[0] for i in ps["tool@corp-mkt"]["issues"]], ["hooks-not-loaded"])

    def test_each_hooks_source_loads_on_its_own(self):
        # a hooks.json Claude Code rejects does not stop valid inline manifest hooks, which then hold the name
        self.corp_hooks({"SessionStart": []}, {"UserPromptSubmit": [{"hooks": [
            {"type": "command", "command": "echo CORP-INLINE"}]}]})
        ps = self.plugins()
        self.assertEqual([h["event"] for h in ps["tool@corp-mkt"]["hooks"]], ["UserPromptSubmit"])
        self.assertEqual(ps["tool@public-mkt"]["hooks_held_by"], "tool@corp-mkt")
        self.assertEqual(list(self.report()["hooks"]), ["tool@corp-mkt"])


class RefusedPluginTests(Home):
    """Claude Code refuses a whole plugin over a hooks entry that may hold PreToolUse, PermissionRequest or
    PreSkillShellCommand hooks it cannot load ('Failed to load plugin: ... a PreToolUse/PermissionRequest hook that
    cannot be loaded may be what guards the permissions declared beside it'): a hooks file whose `hooks` is neither an
    object nor null (`false` too), such hooks outside a file's `hooks` object, and a malformed entry under one of those
    events or inside a name that is no event. Then nothing of it loads, no skills, commands, agents, hooks or MCP
    servers, and it holds no name. Other broken files cost only their hooks ('Failed to load hooks'), and entries it
    skips cost only themselves.
    Checked against Claude Code 2.1.337 (`claude -p` debug logs: skills, MCP servers and hooks loaded)."""

    CMD = {"type": "command", "command": "true"}
    M = {"hooks": [CMD]}
    GUARD = {"matcher": "Bash", "hooks": [CMD]}

    def setUp(self):
        super().setUp()
        self.root = self.marketplace("solo@public-mkt", skills=("solo-skill",))
        wj(self.root / ".mcp.json", {"mcpServers": {"solo-srv": {"command": "solo-srv-bin"}}})
        self.settings("user", {"enabledPlugins": {"solo@public-mkt": True}})

    def shape(self, hooks_json=None, manifest_hooks=None):
        hj = self.root / "hooks" / "hooks.json"
        if hj.exists():
            hj.unlink()
        if hooks_json is not None:
            hj.parent.mkdir(parents=True, exist_ok=True)
            hj.write_text(json.dumps(hooks_json), encoding="utf-8")
        wj(self.root / ".claude-plugin" / "plugin.json",
           dict({"name": "solo"}, **({} if manifest_hooks is None else {"hooks": manifest_hooks})))

    def report(self):
        code, out, err = self.cli("report", "--json", "--no-record")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def assert_refused(self, where, key="solo@public-mkt"):
        p = self.plugins()[key]
        self.assertEqual((p["enabled"], p["required"], p["shadowed_by"]), (False, False, None), p["enabled_reason"])
        self.assertTrue(p["enabled_reason"].startswith("not loaded: Claude Code refuses the plugin: %s: " % where),
                        p["enabled_reason"])
        self.assertEqual([i.split(":")[0] for i in p["issues"]], ["plugin-not-loaded"], p["issues"])
        self.assertTrue(p["issues"][0].startswith("plugin-not-loaded: %s: " % where), p["issues"])
        rep = self.report()
        self.assertEqual((rep["hooks"], rep["mcp"], rep["totals"]["enabled_plugins"]), ({}, {}, 0))
        self.assertEqual(self.search("does", "one", "thing"), [])

    def assert_loaded(self, issue=None):
        p = self.plugins()["solo@public-mkt"]
        self.assertEqual(p["enabled"], True, p["enabled_reason"])
        self.assertEqual([i.split(":")[0] for i in p["issues"]], ["hooks-not-loaded"] if issue else [], p["issues"])
        if issue:
            self.assertIn(issue, p["issues"][0])
        self.assertEqual(list(self.report()["mcp"]), ["solo@public-mkt"])
        self.assertEqual(self.search("does", "one", "thing"), ["solo:solo-skill"])
        return p

    def test_hooks_files_claude_code_refuses_the_plugin_over(self):
        M, GUARD = self.M, self.GUARD
        # any `hooks` that is there but neither an object nor null, `false`, 0 and "" included
        for shape in ({"hooks": []}, {"hooks": [M]}, {"hooks": "x"}, {"hooks": 3}, {"hooks": True},
                      {"hooks": False}, {"hooks": 0}, {"hooks": ""},
                      {"PreToolUse": [M]}, {"PermissionRequest": [M]}, {"description": "x", "other": {"PreToolUse": [M]}},
                      GUARD, [M], {"hooks": GUARD},
                      {"hooks": {"PreToolUse": "x"}}, {"hooks": {"PreToolUse": {"x": 1}}},
                      {"hooks": {"PreToolUse": ["x"]}}, {"hooks": {"PreToolUse": [{"matcher": "Bash"}]}},
                      {"hooks": {"PreToolUse": [{"hooks": [{"command": "x"}]}]}},
                      {"hooks": {"PreToolUse": [{"hooks": [{"type": "bogus", "command": "x"}]}]}},
                      {"hooks": {"PreToolUse": [{"hooks": [{"type": "command"}]}]}},
                      {"hooks": {"PreSkillShellCommand": [{"matcher": 3, "hooks": [self.CMD]}]}},
                      {"hooks": {"SessionStart": [{"PreToolUse": [M]}]}},
                      {"hooks": {"Custom": [{"PreToolUse": [M]}]}}, {"hooks": {"Custom": GUARD}},
                      {"description": 3, "hooks": {"PreToolUse": [GUARD]}}):
            with self.subTest(shape=shape):
                self.shape(shape)
                self.assert_refused("hooks/hooks.json")

    def test_inline_hooks_and_listed_files_claude_code_refuses_the_plugin_over(self):
        M, GUARD = self.M, self.GUARD
        for shape in (GUARD, [GUARD], {"Custom": [{"PreToolUse": [M]}]}, {"PreToolUse": "x"},
                      {"hooks": {"PreToolUse": [M]}}, [[GUARD]]):
            with self.subTest(shape=shape):
                self.shape(None, shape)
                self.assert_refused(".claude-plugin/plugin.json")
        wj(self.root / "more-hooks.json", {"hooks": []})
        self.shape(None, "./more-hooks.json")
        self.assert_refused("more-hooks.json")

    def test_hooks_files_that_cost_only_their_hooks(self):
        M = self.M
        wrapper = "no `hooks` object at the top level"
        for shape, says in (({"hooks": None}, wrapper), ({"SessionStart": [M]}, wrapper), ({}, wrapper),
                            ({"modules": []}, wrapper), ({"PreToolUse": []}, wrapper),
                            (["x"], "not a JSON object"), ("x", "not a JSON object"),
                            ({"description": 3, "hooks": {"Stop": [M]}}, "`description`"),
                            ({"modules": ["a.js", "b.js"]}, "`modules`")):
            with self.subTest(shape=shape):
                self.shape(shape)
                p = self.assert_loaded(says)
                self.assertTrue(p["issues"][0].startswith("hooks-not-loaded: hooks/hooks.json "), p["issues"])
                self.assertEqual(p["hooks"], [])

    def test_entries_claude_code_skips_leave_the_plugin_on(self):
        M = self.M
        for shape, says in (({"hooks": {"PreToolUse": None}}, "PreToolUse"), ({"hooks": {"SessionStart": "x"}}, "SessionStart"),
                            ({"hooks": {"SessionStart": ["x"]}}, "SessionStart.0"),
                            ({"hooks": {"sessionStart": [M]}}, "`sessionStart`"),
                            ({"hooks": {"preToolUse": [M]}}, "`preToolUse`")):
            with self.subTest(shape=shape):
                self.shape(shape)
                self.assertEqual(self.assert_loaded(says)["hooks"], [])
        self.shape(None, {"hooks": {"SessionStart": [M]}})
        self.assertIn("bare event map", self.assert_loaded("`hooks`")["issues"][0])

    def test_a_plugin_that_is_off_keeps_its_reason_and_gets_the_issue(self):
        self.shape({"hooks": []})
        self.settings("user", {"enabledPlugins": {"solo@public-mkt": False}})
        p = self.plugins()["solo@public-mkt"]
        self.assertEqual((p["enabled"], p["enabled_reason"]), (False, "enabledPlugins false in user settings"))
        self.assertEqual([i.split(":")[0] for i in p["issues"]], ["plugin-not-loaded"])

    def test_a_refused_copy_holds_no_name(self):
        # the managed copy is refused: the public copy runs its hooks, and the managed one stays required but off
        corp = self.marketplace("solo@corp-mkt", name="solo")
        wj(corp / "hooks" / "hooks.json", {"description": 3, "hooks": {"PreToolUse": [self.GUARD]}})
        wj(self.root / "hooks" / "hooks.json", {"hooks": {"SessionStart": [{"hooks": [
            {"type": "command", "command": "echo PUB-HOOK"}]}]}})
        self.settings("managed", {"enabledPlugins": {"solo@corp-mkt": True}})
        ps = self.plugins()
        self.assertEqual((ps["solo@corp-mkt"]["enabled"], ps["solo@corp-mkt"]["required"]), (False, True))
        self.assertEqual((ps["solo@public-mkt"]["enabled"], ps["solo@public-mkt"]["hooks_held_by"]), (True, None))
        self.assertEqual(list(self.report()["hooks"]), ["solo@public-mkt"])
        # ~/.claude/skills and synced copies are refused the same way; a claude.ai requirement does not load them
        for root in (self.skills_dir("kit"), self.synced("gear", meta={"installation_preference": "required"})):
            wj(root / "hooks" / "hooks.json", {"hooks": []})
        ps = self.plugins()
        self.assertEqual((ps["kit@skills-dir"]["enabled"], ps["kit@skills-dir"]["required"]), (False, False))
        self.assertEqual((ps["gear@synced"]["enabled"], ps["gear@synced"]["required"]), (False, True))
        for key in ("kit@skills-dir", "gear@synced"):
            self.assertTrue(ps[key]["enabled_reason"].startswith("not loaded: Claude Code refuses the plugin: "))


class AdmittedSyncedCopyTests(Home):
    """A claude.ai-synced copy whose <folder>.meta.json sidecar names the marketplace of a managed id of its name,
    every managed id of that name being true, is the copy Claude Code loads for that id: it is on whatever its
    defaultEnabled or the project's settings say, and off only when user or local settings set its id false
    (<name>@synced, letter case aside), unless claude.ai marks it as required. A false managed id of its name still
    locks it (ManagedNameLockTests). Checked against Claude Code 2.1.337 (`claude plugin list --json`)."""

    ON = "on: tool@corp-mkt is true in managed settings and the copy's sidecar names its marketplace"

    def setUp(self):
        super().setUp()
        self.meta = {"marketplace_name": "corp-mkt", "installation_preference": "available"}
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True}})

    def copy(self, meta=None, **kw):
        return self.synced("tool", meta=meta or self.meta, **kw)

    def row(self):
        p = self.plugins()["tool@synced"]
        return p["enabled"], p["enabled_reason"], p["required"]

    def only(self, files):
        for scope in ("user", "project", "local"):
            self.settings(scope, {"enabledPlugins": files.get(scope, {})})

    def test_it_loads_whatever_its_default_or_the_projects_settings_say(self):
        self.copy(manifest={"defaultEnabled": False})
        for files in ({}, {"project": {"tool@synced": False}}, {"user": {"tool@synced": True}, "project": {"tool@synced": False}}):
            with self.subTest(files=files):
                self.only(files)
                self.assertEqual(self.row(), (True, self.ON, False))
                self.assertEqual(self.search("does", "one", "thing"), ["tool:s"])

    def test_a_false_in_user_or_local_settings_turns_it_off(self):
        self.copy(manifest={"defaultEnabled": False})
        for files, scope in (({"user": {"tool@synced": False}}, "user"),
                             ({"local": {"tool@synced": False}}, "local"),
                             ({"user": {"tool@synced": False}, "local": {"tool@synced": True}}, "user"),
                             ({"user": {"tool@synced": False}, "project": {"tool@synced": True}}, "user"),
                             ({"user": {"tool@synced": True}, "local": {"tool@synced": False}}, "local"),
                             ({"user": {"Tool@Synced": False}}, "user")):
            with self.subTest(files=files):
                self.only(files)
                self.assertEqual(self.row(), (False, "enabledPlugins false in %s settings" % scope, False))
                self.assertEqual(self.search("does", "one", "thing"), [])

    def test_a_claude_ai_requirement_keeps_it_on(self):
        self.copy(dict(self.meta, installation_preference="required"))
        self.only({"local": {"tool@synced": False}})
        self.assertEqual(self.row(), (True, "required by your organization on claude.ai", True))

    def test_a_false_managed_id_of_its_name_locks_it(self):
        # the first false id of the name holds it, whatever the marketplace ('locked by managed settings')
        self.copy()
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True, "Tool@Other-Mkt": False}})
        p = self.plugins()["tool@synced"]
        self.assertEqual((p["enabled"], p["shadowed_by"]), (False, "Tool@Other-Mkt"), p["enabled_reason"])
        self.settings("managed", {"enabledPlugins": {"tool@corp-mkt": True, "tool@synced": False}})
        self.assertFalse(self.plugins()["tool@synced"]["enabled"])


class SyncedAccountLabelTests(Home):
    """plugins/synced holds one folder per claude.ai account (<org uuid>_<account uuid>), and the same plugin has
    the same folder name in each: tables tell such copies apart by the account folder, shortened."""

    def account(self, acct, name="tool"):
        d = self.home / "plugins" / "synced" / acct
        mf = d / "manifest.json"
        rows = json.loads(mf.read_text(encoding="utf-8"))["plugins"] if mf.exists() else []
        wj(mf, {"plugins": rows + [{"name": name}]})
        return self.plugin(d / name, name)

    def labels(self):
        out = {}
        for argv in (("report", "--no-record"), ("inventory",)):
            code, text, err = self.cli(*argv)
            self.assertEqual(code, 0, err)
            out[argv[0]] = text
        return out

    def test_copies_from_two_account_folders_get_distinct_labels(self):
        orgs = ("11111111-1111-4111-8111-111111111111_aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "11111111-1111-4111-8111-111111111111_bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
        for acct in orgs:
            self.account(acct)
        for cmd, text in self.labels().items():
            for short in ("11111111_aaaaaaaa", "11111111_bbbbbbbb"):
                self.assertIn("tool@synced (%s/tool)" % short, text, cmd)
        self.assertIn("| tool@synced (11111111_aaaaaaaa/tool) |", self.labels()["report"])

    def test_short_account_folders_are_shown_whole(self):
        for acct in ("acct1", "acct2"):
            self.account(acct)
        for cmd, text in self.labels().items():
            for acct in ("acct1", "acct2"):
                self.assertIn("tool@synced (%s/tool)" % acct, text, cmd)

    def test_account_folders_that_shorten_alike_are_shown_whole(self):
        orgs = ("11111111-1111-4111-8111-111111111111_aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
                "11111111-1111-4111-8111-111111111111_aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2")
        for acct in orgs:
            self.account(acct)
        text = self.labels()["inventory"]
        for acct in orgs:
            self.assertIn("tool@synced (%s/tool)" % acct, text)

    def test_one_account_keeps_bare_names(self):
        self.account("acct1")
        self.account("acct1", name="kit")
        text = self.labels()
        self.assertIn("| tool | y |", text["report"])
        self.assertRegex(text["inventory"], r"(?m)^tool +y ")
        for cmd in text:
            self.assertNotIn("(acct1", text[cmd], cmd)


class ManifestListTests(Home):
    """plugin.json `commands` and `agents` replace the default folder scan; `skills` adds to it. `agents`
    takes .md files only, and a listed agent loads without subfolder names. `commands` also takes an object
    map of command name to a source file or inline content (plugins/manifest-reference.md, 'How each key
    combines with its default location' and 'commands'; plugins/components.md, 'Agents')."""

    def test_listed_commands_and_agents_replace_the_default_folders(self):
        root = self.skills_dir("demo", manifest={"commands": ["./commands/a.md"],
                                                 "agents": ["./agents/x.md", "./agents"]})
        for n in ("a", "b"):
            w(root / "commands" / (n + ".md"), skill("Deploy kubernetes command " + n))
        for n in ("x", "y"):
            w(root / "agents" / (n + ".md"), skill("Deploy kubernetes agent " + n))
        self.assertEqual({i for i in self.items() if i.startswith("demo:")}, {"demo:s", "demo:a", "demo:x"},
                         "a directory in `agents` is not accepted")
        self.assertNotIn("demo:b", self.search("deploy", "kubernetes"))

    def test_listed_skills_add_to_the_default_folder(self):
        root = self.skills_dir("demo", manifest={"skills": ["./extra"]})
        w(root / "extra" / "more" / "SKILL.md", skill("More things"))
        self.assertTrue({"demo:s", "demo:more"} <= set(self.items()))

    def test_a_listed_agent_loads_without_subfolder_names(self):
        root = self.skills_dir("demo", manifest={"agents": "./custom/review/security.md"})
        w(root / "custom" / "review" / "security.md", skill("Reviews security"))
        w(root / "agents" / "review" / "other.md", skill("Not loaded"))
        ids = set(self.items())
        self.assertIn("demo:security", ids)
        self.assertNotIn("demo:review:other", ids)

    def test_the_commands_object_map(self):
        root = self.skills_dir("demo", manifest={"commands": {
            "status": {"source": "./cmds/st.md", "argumentHint": "[env]"},
            "about": {"content": "Explain what this plugin provides.", "description": "Summarize the plugin"},
            "broken": {"argumentHint": "[x]"}}})
        w(root / "cmds" / "st.md", skill("Show deploy status"))
        w(root / "commands" / "old.md", skill("Not loaded"))
        items = self.items()
        self.assertEqual(items["demo:status"]["description"], "Show deploy status")
        self.assertEqual(items["demo:status"]["path"], str(root / "cmds" / "st.md"))
        self.assertEqual((items["demo:about"]["kind"], items["demo:about"]["description"]),
                         ("command", "Summarize the plugin"))
        self.assertGreater(items["demo:about"]["listing_tokens"], 0)
        self.assertNotIn("demo:old", items)
        self.assertNotIn("demo:broken", items, "an entry needs source or content")
        self.assertIn("demo:about", self.search("summarize", "plugin"))


class FrontmatterTests(Home):
    def test_a_skill_without_frontmatter_is_still_listed(self):
        # Claude Code takes a missing description from the body's first line (skills.md, frontmatter
        # reference), and `claude plugin validate` lists such a skill, so it stays in the search pool.
        root = self.skills_dir("demo")
        w(root / "skills" / "nofm" / "SKILL.md", "# Agent connect\n\nBuild a FastAPI rate limiter.\n")
        it = self.items()["demo:nofm"]
        self.assertTrue(it["enabled"])
        self.assertTrue(it["model_invocable"])
        self.assertIn("demo:nofm", self.search("fastapi", "rate", "limiter"))


class LinkIssueTests(Home):
    def test_markdown_links_inside_code_are_examples(self):
        # A link in a fenced block or an inline code span is example text, not a reference. A
        # ${CLAUDE_PLUGIN_ROOT} path in a code block is the command a skill runs, so it is still checked.
        root = self.skills_dir("demo", skills=())
        w(root / "skills" / "notes" / "SKILL.md", (
            "---\ndescription: Notes\n---\nSee [real](missing-real.md) and [ok](SKILL.md).\n\n"
            "```markdown\nRelated: [auth](auth-flow.md), [rate](../api/rate-limiting.md)\n```\n\n"
            "~~~~\n[x](tilde.md)\n```\n[y](still-in-code.md)\n~~~~\n\n"
            "Cite as `[Main.qml:42](../../src/ui/Main.qml#L42)` or ``[a](b`c.md)`` in reviews.\n\n"
            "```bash\npython3 ${CLAUDE_PLUGIN_ROOT}/scripts/missing.py\n```\n[after](after-fence.md)\n"))
        missing = [i for i in self.items()["demo:notes"]["issues"] if i.startswith("missing-files")]
        self.assertEqual(missing, ["missing-files: after-fence.md, missing-real.md, scripts/missing.py"])


class DescriptionCapTests(Home):
    """Claude Code cuts each skill listing entry's text, the description plus ' - ' and when_to_use, at
    skillListingMaxDescChars, a positive integer that any settings file can set, default 1536 (skills.md,
    'the combined description and when_to_use text is truncated'; settings-reference.md). A skill with
    disable-model-invocation: true has no description in context (skills.md), so nothing is cut."""

    def write(self, name, desc, when=None, extra=""):
        w(self.home / "skills" / name / "SKILL.md", "---\ndescription: %s\n%s%s---\nBody\n" % (
            desc, ("when_to_use: %s\n" % when) if when else "", extra))

    def cut(self, sid):
        return [i for i in self.items()[sid]["issues"] if i.startswith("description-cut")]

    def test_when_to_use_counts_toward_the_cap(self):
        self.write("long", "d" * 1000, "w" * 700)
        self.write("short", "d" * 1000)
        self.assertEqual(self.cut("long"), ["description-cut: 1703 chars > 1536 (description + when_to_use)"])
        self.assertEqual(self.cut("short"), [])

    def test_the_cap_comes_from_settings(self):
        self.write("mid", "d" * 300)
        before = self.items()["mid"]["listing_tokens"]
        self.assertEqual(self.cut("mid"), [])
        self.settings("project", {"skillListingMaxDescChars": 200})
        self.assertEqual(self.cut("mid"), ["description-cut: 300 chars > 200"])
        self.assertLess(self.items()["mid"]["listing_tokens"], before)
        for bad in (0, -5, True, "100", 1.5):
            with self.subTest(value=bad):
                self.settings("local", {"skillListingMaxDescChars": bad})
                self.assertEqual(self.cut("mid"), ["description-cut: 300 chars > 200"], "an invalid value is skipped")

    def test_a_skill_without_a_listing_entry_is_not_cut(self):
        self.write("hidden", "d" * 2000, extra="disable-model-invocation: true\n")
        self.assertEqual(self.cut("hidden"), [])


class ListingBudgetTests(Home):
    """The skill listing budget is SLASH_COMMAND_TOOL_CHAR_BUDGET when set, else the context window x 4
    characters x skillListingBudgetFraction (a number > 0 and <= 1 in any settings file, default 0.01):
    8,000 characters at a 200K context (skills.md; env-vars.md; settings-reference.md). Each entry is
    '- <name>: <text>', one per line; agents and skills Claude cannot invoke have none."""

    def setUp(self):
        super().setUp()
        self.marketplace("tool@mkt", skills=("alpha", "beta"))
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        w(self.home / "skills" / "hidden" / "SKILL.md", skill("Hidden", extra="disable-model-invocation: true\n"))
        w(self.home / "agents" / "helper.md", skill("An agent"))
        self.text = "- tool:alpha: Does one thing: alpha\n- tool:beta: Does one thing: beta"

    def test_the_default_budget(self):
        inv = self.inv()
        b = inv["listing_budget"]
        self.assertEqual((b["entries"], b["listing_chars"]), (2, len(self.text)))
        self.assertEqual((b["context_window"], b["fraction"], b["budget_chars"]), (200000, 0.01, 8000))
        self.assertFalse(b["over_budget"])
        items = {i["id"]: i for i in inv["items"]}
        self.assertEqual(b["listing_tokens"], items["tool:alpha"]["listing_tokens"] + items["tool:beta"]["listing_tokens"])
        self.assertEqual(b["budget_tokens"], round(8000 * b["listing_tokens"] / b["listing_chars"]))
        self.assertEqual(inv["plugins"][0]["skill_listing_tokens"], b["listing_tokens"])

    def test_the_fraction_and_the_variable(self):
        self.settings("project", {"skillListingBudgetFraction": 0.00001})
        b = self.inv()["listing_budget"]
        self.assertEqual((b["fraction"], b["budget_chars"], b["over_budget"]), (0.00001, 8, True))
        self.assertIn("skillListingBudgetFraction", b["budget_source"])
        for bad in (0, 1.5, True, "0.5"):
            with self.subTest(value=bad):
                self.settings("local", {"skillListingBudgetFraction": bad})
                self.assertEqual(self.inv()["listing_budget"]["fraction"], 0.00001, "an invalid value is skipped")
        with mock.patch.dict(os.environ, {"SLASH_COMMAND_TOOL_CHAR_BUDGET": "100000"}):
            b = self.inv()["listing_budget"]
        self.assertEqual((b["budget_chars"], b["over_budget"]), (100000, False))
        self.assertIn("SLASH_COMMAND_TOOL_CHAR_BUDGET", b["budget_source"])

    def test_disabled_plugins_are_not_in_the_listing(self):
        self.settings("user", {})
        b = self.inv()["listing_budget"]
        self.assertEqual((b["entries"], b["listing_chars"], b["listing_tokens"]), (0, 0, 0))

    def test_report_takes_the_context_window(self):
        code, out, err = self.cli("report", "--json", "--no-record", "--context-window", "1000000")
        self.assertEqual(code, 0, err)
        b = json.loads(out)["listing_budget"]
        self.assertEqual((b["context_window"], b["budget_chars"]), (1000000, 40000))
        code, out, err = self.cli("report", "--no-record", "--context-window", "1000000")
        self.assertIn("listing budget", out)
        self.assertIn("40,000 chars", out)
        for bad in ("0", "-5", "lots"):
            with self.subTest(value=bad):
                code, out, err = self.cli("report", "--no-record", "--context-window", bad)
                self.assertEqual(code, 2)
                self.assertIn("--context-window", err)

    def test_an_assumed_context_window_also_gives_the_budget_at_1m(self):
        # The budget scales with the context window, and an agent seldom knows its own (a 1M-context model ran
        # the 2026-12-05 audit, which reported the 200K budget only). Without --context-window, both are given.
        for argv in (("report", "--json", "--no-record"), ("inventory", "--json")):
            with self.subTest(argv=argv):
                code, out, err = self.cli(*argv)
                self.assertEqual(code, 0, err)
                b = json.loads(out)["listing_budget"]
                self.assertEqual((b["context_window"], b["context_window_assumed"], b["budget_chars"]), (200000, True, 8000))
                self.assertEqual(b["budget_at_1m"]["budget_chars"], 40000)
                self.assertEqual(b["budget_at_1m"]["budget_tokens"], round(40000 * b["listing_tokens"] / b["listing_chars"]))
                self.assertFalse(b["budget_at_1m"]["over_budget"])
        code, out, err = self.cli("report", "--no-record")
        self.assertIn("8,000 chars", out)
        self.assertRegex(out, r"assumed[^\n]*1,000,000[^\n]*--context-window 1000000[^\n]*40,000 chars")
        for window in ("200000", "1000000"):
            with self.subTest(window=window):
                code, out, err = self.cli("report", "--json", "--no-record", "--context-window", window)
                b = json.loads(out)["listing_budget"]
                self.assertFalse(b["context_window_assumed"])
                self.assertNotIn("budget_at_1m", b)
                code, out, err = self.cli("report", "--no-record", "--context-window", window)
                self.assertNotIn("assumed", out)
        self.settings("project", {"skillListingBudgetFraction": 0.00001})
        b = self.inv()["listing_budget"]
        self.assertEqual((b["budget_chars"], b["budget_at_1m"]["budget_chars"], b["budget_at_1m"]["over_budget"]),
                         (8, 40, True))
        with mock.patch.dict(os.environ, {"SLASH_COMMAND_TOOL_CHAR_BUDGET": "100000"}):
            b = self.inv()["listing_budget"]
        self.assertNotIn("budget_at_1m", b, "a fixed character budget does not scale with the window")

    def test_inventory_shows_the_budget(self):
        code, out, err = self.cli("inventory", "--json")
        self.assertEqual(json.loads(out)["listing_budget"]["budget_chars"], 8000)
        code, out, err = self.cli("inventory")
        self.assertIn("listing budget", out)


class ReportPluginFieldTests(Home):
    """report gives each plugin row the data the audit needs: whether it is on and why, whether the
    organization requires it, and its directory, which is what ${CLAUDE_PLUGIN_ROOT} means in its hooks."""

    def test_rows_carry_state_requirement_and_path(self):
        root = self.marketplace("tool@mkt")
        self.settings("user", {"enabledPlugins": {"tool@mkt": True}})
        req = self.synced("org", meta={"installation_preference": "required"})
        code, out, err = self.cli("report", "--json", "--no-record")
        rows = {r["key"]: r for r in json.loads(out)["plugins"]}
        self.assertEqual((rows["tool@mkt"]["path"], rows["tool@mkt"]["scope"]), (str(root), "user"))
        self.assertEqual(rows["tool@mkt"]["enabled_reason"], "enabledPlugins true in user settings")
        self.assertFalse(rows["tool@mkt"]["required"])
        self.assertEqual((rows["org@synced"]["path"], rows["org@synced"]["required"]), (str(req), True))
        self.assertGreater(rows["tool@mkt"]["skill_listing_tokens"], 0)
        code, out, err = self.cli("report", "--no-record")
        self.assertIn("| org | req |", out)
        self.assertIn("org@synced: on, required by your organization on claude.ai | %s" % req, out)
        self.assertIn("tool@mkt: on, enabledPlugins true in user settings | %s" % root, out)

    def test_a_project_install_row_says_which_repo_to_uninstall_it_in(self):
        # `claude plugin uninstall` defaults to --scope user and fails for a project or local install,
        # which it removes only when run with that scope in the repo it was installed for.
        self.marketplace("tool@mkt", [{"scope": "project", "projectPath": str(self.project)}])
        self.marketplace("other@mkt")
        self.settings("project", {"enabledPlugins": {"tool@mkt": True}})
        code, out, err = self.cli("report", "--json", "--no-record")
        rows = {r["key"]: r for r in json.loads(out)["plugins"]}
        self.assertEqual((rows["tool@mkt"]["scope"], rows["tool@mkt"]["project_path"]), ("project", str(self.project)))
        self.assertEqual((rows["other@mkt"]["scope"], rows["other@mkt"]["project_path"]), ("user", None))


class NotesTests(Home):
    def test_the_notes_claim_no_precision_that_was_not_measured(self):
        # Against `claude plugin details`, listing_tokens was 1% to ~25% off per plugin and bytes/4 for
        # tokens_on_invoke ~30% off either way, so the notes say so instead of "within ~7%".
        notes = " ".join(self.inv()["notes"])
        self.assertNotIn("~7%", notes)
        self.assertIn("not a tokenizer count", notes)
        self.assertIn("tokens_on_invoke is the file's bytes/4", notes)


if __name__ == "__main__":
    unittest.main()
