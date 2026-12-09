"""`status` against isolated fixtures: classification, ownership, registries, read-only."""

from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stdout
from pathlib import PureWindowsPath
from unittest import mock

import manage
from aisettings import status
from aisettings.config import resolve_paths
from tests.support import TempTreeCase, inventory


class StatusTestCase(TempTreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_skill("alpha")
        self.make_skill("beta")
        self.make_agent("helper")
        self.write_json(self.repo / "config" / "settings.json", {"model": "claude-sonnet-5-5"})
        self.write_json(self.repo / "third-party" / "manifest.json", {"skills": [], "plugins": {}, "marketplaces": {}})

    def paths(self):
        return resolve_paths(str(self.repo), str(self.claude), str(self.agents), str(self.state),
                             environ={}, platform="linux", home=self.home)

    def report(self) -> status.StatusReport:
        return status.build_status(self.paths())

    def find(self, report, section: str, subject: str):
        return [f for f in report.findings if f.section == section and f.subject == subject]

    def one(self, report, section: str, subject: str):
        matches = self.find(report, section, subject)
        self.assertEqual(len(matches), 1, [(f.section, f.subject, f.message) for f in report.findings])
        return matches[0]


class InstalledComponentTest(StatusTestCase):
    def test_missing_installation_directories(self) -> None:
        report = self.report()
        self.assertEqual(self.one(report, "First-party skills", "alpha").message, "not installed")
        self.assertEqual(self.one(report, "First-party agents", "helper.md").message, "not installed")
        self.assertEqual(report.attention, 0, [(f.subject, f.message) for f in report.findings
                                                if f.severity == status.ATTENTION])

    def test_identical_copy_does_not_establish_ownership(self) -> None:
        self.copy_tree(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.INFO)
        self.assertIn("identical", finding.message)
        self.assertIn("ownership unknown", finding.message)

    def test_divergent_copy_is_reported_as_attention_not_as_unauthorized(self) -> None:
        self.copy_tree(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        self.write(self.claude / "skills" / "alpha" / "SKILL.md", "local edit\n")
        self.write(self.claude / "skills" / "alpha" / "references" / "extra.md")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.ATTENTION)
        self.assertIn("not necessarily unauthorized", finding.message)
        self.assertIn("SKILL.md", finding.message)
        self.assertIn("references/extra.md", finding.message)

    def test_line_ending_only_difference(self) -> None:
        self.write(self.claude / "agents" / "helper.md",
                   (self.repo / "agents" / "helper.md").read_text().replace("\n", "\r\n"))
        finding = self.one(self.report(), "First-party agents", "helper.md")
        self.assertIn("line endings", finding.message)

    def test_unexpected_type_at_target(self) -> None:
        self.write(self.claude / "skills" / "alpha", "a file where a directory belongs\n")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertIn("unexpected type", finding.message)

    def test_valid_symlink_to_repo_does_not_establish_ownership(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir(parents=True)
        self.dir_link(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.INFO)
        self.assertIn("symlink to this repo", finding.message)
        self.assertIn("ownership unknown", finding.message)

    def test_relative_symlink_to_repo(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir(parents=True)
        self.dir_link(os.path.relpath(self.repo / "skills" / "alpha", self.claude / "skills"),
                   self.claude / "skills" / "alpha")
        self.assertIn("symlink to this repo", self.one(self.report(), "First-party skills", "alpha").message)

    def test_symlink_pointing_elsewhere(self) -> None:
        self.require_symlinks()
        elsewhere = self.write(self.base / "elsewhere" / "SKILL.md").parent
        (self.claude / "skills").mkdir(parents=True)
        self.dir_link(elsewhere, self.claude / "skills" / "alpha")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.ATTENTION)
        self.assertIn("points elsewhere", finding.message)

    def test_dangling_symlink(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir(parents=True)
        self.dir_link(self.base / "gone", self.claude / "skills" / "alpha")
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.ATTENTION)
        self.assertIn("dangling", finding.message)

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "POSIX permission bits do not restrict root or Windows ACLs")
    def test_unreadable_installed_copy(self) -> None:
        self.copy_tree(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        os.chmod(self.claude / "skills" / "alpha", 0)
        finding = self.one(self.report(), "First-party skills", "alpha")
        self.assertEqual(finding.severity, status.ATTENTION)
        self.assertIn("incomplete", finding.message)


class OwnershipAndCollisionTest(StatusTestCase):
    def test_unmanaged_entries_have_unknown_ownership(self) -> None:
        self.write(self.claude / "skills" / "mystery" / "SKILL.md")
        self.write(self.claude / "agents" / "stranger.agent.md")
        report = self.report()
        unknown = self.one(report, "Other installed skills (not in this repo)", "ownership unknown")
        self.assertIn("mystery", unknown.message)
        agents = self.one(report, "Other installed agents (not in this repo)", "ownership unknown")
        self.assertIn("stranger.agent.md", agents.message)

    def test_native_registry_marks_externally_managed(self) -> None:
        self.require_symlinks()
        self.write(self.agents / "skills" / "vendor" / "SKILL.md")
        self.write_json(self.agents / ".skill-lock.json", {"version": 3, "skills": {"vendor": {}, "listed": {}}})
        (self.claude / "skills").mkdir(parents=True)
        self.dir_link(self.agents / "skills" / "vendor", self.claude / "skills" / "vendor")
        self.write(self.claude / "skills" / "listed" / "SKILL.md")
        report = self.report()
        section = "Other installed skills (not in this repo)"
        self.assertIn("vendor", self.one(report, section, "externally managed").message)
        self.assertIn("files not verified", self.one(report, section, "externally managed").message)
        self.assertIn("listed", self.one(report, section, "listed in native lock").message)

    def test_name_collision_with_native_lock_and_native_directory(self) -> None:
        self.write(self.agents / "skills" / "alpha" / "SKILL.md")
        self.write_json(self.agents / ".skill-lock.json", {"version": 3, "skills": {"alpha": {}}})
        messages = [f.message for f in self.find(self.report(), "Name collisions", "alpha")]
        self.assertTrue(any("native skills lock" in m for m in messages), messages)
        self.assertTrue(any("same name exists" in m for m in messages), messages)

    def test_case_only_name_difference_is_a_collision(self) -> None:
        self.write(self.claude / "skills" / "Alpha" / "SKILL.md")
        report = self.report()
        exact = os.path.exists(self.claude / "skills" / "alpha")
        if exact:  # case-insensitive filesystem: the path *is* the repo component's target
            self.assertEqual(len(self.find(report, "First-party skills", "alpha")), 1)
        else:
            self.assertTrue(self.find(report, "Name collisions", "Alpha"))


class RegistryAndThirdPartyTest(StatusTestCase):
    def test_missing_registries_are_informational(self) -> None:
        report = self.report()
        for label in ("skills CLI lock", "plugin registry", "marketplace registry"):
            finding = self.one(report, "Native registries and settings", label)
            self.assertEqual(finding.severity, status.INFO)
            self.assertIn("not present", finding.message)

    def test_malformed_and_wrongly_shaped_registries(self) -> None:
        self.write(self.agents / ".skill-lock.json", "{not json")
        self.write_json(self.claude / "plugins" / "installed_plugins.json", {"plugins": []})
        self.write(self.claude / "plugins" / "known_marketplaces.json", "[]")
        self.write(self.claude / "settings.json", "﻿{broken")
        report = self.report()
        section = "Native registries and settings"
        self.assertIn("malformed", self.one(report, section, "skills CLI lock").message)
        self.assertIn("unexpected-shape", self.one(report, section, "plugin registry").message)
        self.assertIn("unexpected-shape", self.one(report, section, "marketplace registry").message)
        self.assertIn("malformed", self.one(report, section, "live settings").message)

    def test_desired_versus_observed_third_party_state(self) -> None:
        self.write_json(self.repo / "third-party" / "manifest.json", {
            "skills": [{"name": "kept", "pinnedFolderHash": "a" * 40},
                       {"name": "moved", "pinnedFolderHash": "b" * 40},
                       {"name": "gone", "pinnedFolderHash": "c" * 40}],
            "plugins": {"p1@m": True, "p2@m": False},
            "marketplaces": {"m": "org/m"},
        })
        self.write_json(self.agents / ".skill-lock.json", {"version": 3, "skills": {
            "kept": {"skillFolderHash": "a" * 40}, "moved": {"skillFolderHash": "f" * 40}, "new": {}}})
        self.write(self.agents / "skills" / "kept" / "SKILL.md")
        self.write(self.agents / "skills" / "moved" / "SKILL.md")
        self.write(self.agents / "skills" / "loose" / "SKILL.md")
        self.write_json(self.claude / "plugins" / "installed_plugins.json", {"version": 2, "plugins": {"p1@m": [], "p3@x": []}})
        self.write_json(self.claude / "plugins" / "known_marketplaces.json", {"m": {}, "x": {}})
        self.write_json(self.claude / "settings.json", {"model": "claude-sonnet-5-5",
                                                       "enabledPlugins": {"p1@m": True, "p3@x": True},
                                                       "env": {"SECRET_TOKEN": "do-not-print"}})
        report = self.report()
        section = "Third-party (desired vs observed)"
        self.assertIn("gone", self.one(report, section, "skills desired, not observed").message)
        self.assertIn("moved", self.one(report, section, "skills at a different revision").message)
        self.assertIn("new", self.one(report, section, "skills observed, not desired").message)
        self.assertIn("new", self.one(report, section, "lock entries without a folder").message)
        self.assertIn("loose", self.one(report, section, "native folders without a lock entry (ownership unknown)").message)
        self.assertIn("p2@m", self.one(report, section, "plugins desired, not installed").message)
        self.assertIn("p3@x", self.one(report, section, "plugins installed, not desired").message)
        self.assertIn("p3@x", self.one(report, section, "plugins set in live settings, not desired").message)
        self.assertIn("p2@m", self.one(report, section, "plugins unspecified in live settings").message)
        self.assertIn("x", self.one(report, section, "marketplaces known, not desired").message)
        matched = self.one(report, section, "skills at the pinned revision")
        self.assertEqual(matched.severity, status.INFO)
        self.assertIn("installed files not verified", matched.message)
        rendered = status.render(report)
        self.assertNotIn("do-not-print", rendered)
        self.assertNotIn("SECRET_TOKEN", rendered)

    def third_party(self, pins: dict, lock_entries: dict, lock_version=3) -> status.StatusReport:
        self.write_json(self.repo / "third-party" / "manifest.json", {
            "skills": [{"name": n, "pinnedFolderHash": p} for n, p in pins.items()],
            "plugins": {}, "marketplaces": {}})
        self.write_json(self.agents / ".skill-lock.json", {"version": lock_version, "skills": lock_entries})
        for name in lock_entries:
            self.write(self.agents / "skills" / name / "SKILL.md")
        return self.report()

    def test_hash_mismatch_is_drift_only_when_formats_are_comparable(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.third_party({"tree": "a" * 40, "mixed": "a" * 40, "odd": "zzz", "nopin": None,
                                   "nohash": "a" * 40, "content": "d" * 64},
                                  {"tree": {"skillFolderHash": "b" * 40}, "mixed": {"skillFolderHash": "c" * 64},
                                   "odd": {"skillFolderHash": "zzz"}, "nopin": {"skillFolderHash": "a" * 40},
                                   "nohash": {"skillFolderHash": ""}, "content": {"skillFolderHash": "d" * 64}})
        different = self.one(report, section, "skills at a different revision").message
        self.assertEqual(different.split(": ")[-1], "tree")
        # The reader must know which kind of identifier matched or differed.
        self.assertIn("git tree SHA-1", different)
        self.assertIn("content SHA-256", self.one(report, section, "skills at the pinned revision").message)
        unverified = self.one(report, section, "skill hashes not comparable (unverified)").message
        self.assertIn("mixed", unverified)
        self.assertIn("odd", unverified)
        self.assertIn("nohash", self.one(report, section, "skills without a recorded hash").message)
        self.assertIn("nopin", self.one(report, section, "skills without a pin").message)

    def test_unknown_lock_version_makes_every_hash_unverified(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.third_party({"tree": "a" * 40}, {"tree": {"skillFolderHash": "b" * 40}}, lock_version=4)
        self.assertEqual(self.find(report, section, "skills at a different revision"), [])
        self.assertIn("version 4", self.one(report, section, "skill hashes not compared").message)

    def test_malformed_lock_entry_is_not_reported_as_missing(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.third_party({"odd": "a" * 40}, {"odd": "not an object"})
        self.assertEqual(self.find(report, section, "skills desired, not observed"), [])
        self.assertIn("odd", self.one(report, section, "lock entries with an unexpected shape").message)

    def test_wrongly_typed_manifest_sections_do_not_crash(self) -> None:
        for bad in ({"skills": 5}, {"skills": True}, {"skills": ["x"]}, {"plugins": []}, {"marketplaces": "m"}):
            with self.subTest(bad=bad):
                self.write_json(self.repo / "third-party" / "manifest.json", bad)
                finding = self.one(self.report(), "Third-party (desired vs observed)", "third-party/manifest.json")
                self.assertIn("unexpected-shape", finding.message)

    def plugin_report(self, desired: dict, settings) -> status.StatusReport:
        self.write_json(self.repo / "third-party" / "manifest.json",
                        {"skills": [], "plugins": desired, "marketplaces": {}})
        target = self.claude / "settings.json"
        if os.path.lexists(target):
            os.unlink(target)
        if settings == "dangling":
            self.require_symlinks()
            self.claude.mkdir(parents=True, exist_ok=True)
            os.symlink(self.base / "gone.json", target)
        elif isinstance(settings, str):
            self.write(target, settings)
        else:
            self.write_json(self.claude / "settings.json", settings)
        return self.report()

    def test_explicit_false_differs_from_unspecified(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.plugin_report({"off@m": False, "on@m": True}, {"enabledPlugins": {"on@m": True}})
        self.assertIn("off@m", self.one(report, section, "plugins unspecified in live settings").message)
        self.assertEqual(self.find(report, section, "plugin enabled state differs"), [])
        report = self.plugin_report({"off@m": False}, {"enabledPlugins": {"off@m": True}})
        self.assertIn("off@m", self.one(report, section, "plugin enabled state differs").message)

    def test_plugin_values_that_are_not_booleans_are_reported(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.plugin_report({"p@m": True}, {"enabledPlugins": {"p@m": "false"}})
        self.assertIn("p@m", self.one(report, section, "plugin enabled values not true/false").message)
        self.assertEqual(self.find(report, section, "plugin enabled state differs"), [])

    def test_desired_plugin_with_invalid_value_is_still_desired(self) -> None:
        # A bad value makes the enabled state unknown, not the plugin undesired.
        section = "Third-party (desired vs observed)"
        self.write_json(self.claude / "plugins" / "installed_plugins.json", {"version": 2, "plugins": {"p@m": []}})
        report = self.plugin_report({"p@m": "yes"}, {"enabledPlugins": {"p@m": True}})
        self.assertEqual(self.find(report, section, "plugins installed, not desired"), [])
        self.assertEqual(self.find(report, section, "plugins set in live settings, not desired"), [])
        self.assertIn("p@m", self.one(report, section, "plugin enabled values not true/false").message)

    def test_live_only_plugin_with_invalid_value_is_reported_as_not_desired(self) -> None:
        section = "Third-party (desired vs observed)"
        report = self.plugin_report({}, {"enabledPlugins": {"x@m": "yes"}})
        self.assertIn("x@m", self.one(report, section, "plugins set in live settings, not desired").message)
        self.assertIn("x@m", self.one(report, section, "plugin enabled values not true/false").message)

    def test_unreadable_settings_make_plugin_state_unknown(self) -> None:
        section = "Third-party (desired vs observed)"
        for settings in ("{broken", {"enabledPlugins": ["p@m"]}, "dangling"):
            with self.subTest(settings=settings):
                report = self.plugin_report({"p@m": True}, settings)
                self.assertIn("unknown", self.one(report, section, "plugin enabled state").message)


class ModelDriftTest(StatusTestCase):
    def test_default_model_and_agent_model_drift(self) -> None:
        self.write_json(self.claude / "settings.json", {"model": "opus"})
        self.write(self.claude / "agents" / "helper.md", "---\nname: helper\n---\nbody\n")
        report = self.report()
        self.assertIn("live settings opus", self.one(report, "Model configuration", "default model").message)
        self.assertIn("no model line", self.one(report, "Model configuration", "helper.md").message)

    def test_model_line_outside_front_matter_is_ignored(self) -> None:
        self.write(self.claude / "agents" / "helper.md", "---\nname: helper\n---\nmodel: claude-opus-5-5\n")
        report = self.report()
        self.assertIn("no model line", self.one(report, "Model configuration", "helper.md").message)

    def test_model_line_in_crlf_front_matter_matches_repo(self) -> None:
        self.write(self.claude / "agents" / "helper.md",
                   "---\r\nname: helper\r\nmodel: claude-sonnet-5-5\r\n---\r\nbody\r\n")
        self.assertEqual(self.find(self.report(), "Model configuration", "helper.md"), [])

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "POSIX permission bits do not restrict root or Windows ACLs")
    def test_unreadable_agent_is_not_reported_as_missing_model(self) -> None:
        installed = self.write(self.claude / "agents" / "helper.md", "---\nname: helper\n---\n")
        os.chmod(installed, 0)
        try:
            messages = [f.message for f in self.find(self.report(), "Model configuration", "helper.md")]
        finally:
            os.chmod(installed, 0o644)
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("not checked", messages[0])

    def test_relative_claude_config_dir_is_flagged(self) -> None:
        paths = resolve_paths(str(self.repo), None, str(self.agents), str(self.state),
                              environ={"CLAUDE_CONFIG_DIR": "relative/claude"}, platform="linux", home=self.home)
        finding = self.one(status.build_status(paths), "Native registries and settings", "CLAUDE_CONFIG_DIR")
        self.assertEqual(finding.severity, status.ATTENTION)
        self.assertIn(str(self.home / ".claude"), finding.message)

    def test_relative_state_dir_variable_is_not_flagged(self) -> None:
        paths = resolve_paths(str(self.repo), str(self.claude), str(self.agents), None,
                              environ={"PERSONAL_AI_SETTINGS_STATE_DIR": "rel/state"}, platform="linux",
                              home=self.home)
        report = status.build_status(paths)
        self.assertEqual(self.find(report, "Native registries and settings", "CLAUDE_CONFIG_DIR"), [])
        self.assertFalse([f for f in report.findings if "rel/state" in f.message])

    def test_state_directory_inside_provider_directory(self) -> None:
        paths = resolve_paths(str(self.repo), str(self.claude), str(self.agents), str(self.claude / "state"),
                              environ={}, platform="linux", home=self.home)
        report = status.build_status(paths)
        self.assertEqual(self.one(report, "Native registries and settings", "state directory").severity,
                         status.ATTENTION)


class ReadOnlyStatusTest(StatusTestCase):
    def test_status_leaves_every_fixture_byte_unchanged(self) -> None:
        self.copy_tree(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        self.write(self.claude / "skills" / "mystery" / "SKILL.md")
        self.write_json(self.agents / ".skill-lock.json", {"version": 3, "skills": {"x": {"unknown": [1]}}})
        self.write(self.claude / "settings.json", "{broken")
        before = inventory(self.base)
        out = io.StringIO()
        with redirect_stdout(out):
            code = manage.main(["status", "--repo", str(self.repo), "--claude-dir", str(self.claude),
                                "--agents-dir", str(self.agents), "--state-dir", str(self.state)])
        self.assertEqual(code, 1)
        self.assertEqual(before, inventory(self.base))
        self.assertFalse(os.path.lexists(self.state))
        self.assertIn("read-only", out.getvalue())

    def test_exit_code_zero_when_nothing_needs_attention(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out):
            code = manage.main(["status", "--repo", str(self.repo), "--claude-dir", str(self.claude),
                                "--agents-dir", str(self.agents), "--state-dir", str(self.state)])
        self.assertEqual(code, 0, out.getvalue())

    def test_exit_code_two_for_invalid_repo(self) -> None:
        with redirect_stdout(io.StringIO()):
            code = manage.main(["status", "--repo", str(self.base / "not-a-repo"),
                                "--claude-dir", str(self.claude), "--state-dir", str(self.state)])
        self.assertEqual(code, 2)


class ShortenHomeTest(unittest.TestCase):
    # Fixtures use the platform's own separator: on Windows, Path("/Users/a") is "\Users\a".
    SEP = os.sep
    HOME = str(manage.Path("/Users/a"))

    def shorten(self, text: str, home) -> str:
        with mock.patch.object(manage.Path, "home", return_value=home):
            return manage._shorten_home(text)

    def test_home_is_replaced_only_as_a_whole_path_component(self) -> None:
        home, sep = self.HOME, self.SEP
        text = f"{home}{sep}.claude ({home}b{sep}x) {home}"
        self.assertEqual(self.shorten(text, manage.Path(home)), f"~{sep}.claude ({home}b{sep}x) ~")

    def test_home_inside_a_longer_path_is_kept(self) -> None:
        text = f"{self.SEP}Volumes{self.SEP}x{self.HOME}{self.SEP}y"
        self.assertEqual(self.shorten(text, manage.Path(self.HOME)), text)

    def test_root_home_is_never_shortened(self) -> None:
        text = f"{self.SEP}etc{self.SEP}x"
        self.assertEqual(self.shorten(text, manage.Path(self.SEP)), text)

    def test_windows_style_home_on_any_platform(self) -> None:
        home = PureWindowsPath(r"C:\Users\a")
        text = r"C:\Users\a\.claude (C:\Users\ab\x)"
        self.assertEqual(self.shorten(text, home), r"~\.claude (C:\Users\ab\x)")


if __name__ == "__main__":
    unittest.main()
