"""`doctor` and path configuration against isolated fixtures."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import manage
from aisettings import doctor
from aisettings.config import default_state_dir, relative_claude_dir_message, resolve_paths, state_dir_problem
from tests.support import TempTreeCase, inventory


def which_from(available: dict[str, str]):
    return lambda name: available.get(name)


class DoctorTest(TempTreeCase):
    def setUp(self) -> None:
        super().setUp()
        self.make_skill("alpha")
        self.write(self.repo / "AGENTS.md")
        self.write(self.repo / "install.sh", "#!/usr/bin/env bash\necho ok\n")

    def paths(self, state: Path | None = None):
        return resolve_paths(str(self.repo), str(self.claude), str(self.agents), str(state or self.state),
                             environ={}, platform="linux", home=self.home)

    def status_of(self, report, name: str) -> str:
        return next(c.status for c in report.checks if c.name == name)

    def test_missing_optional_dependencies_do_not_fail(self) -> None:
        git = shutil.which("git")
        report = doctor.run_doctor(self.paths(), which=which_from({"git": git} if git else {}),
                                   platform="linux")
        if git:
            self.assertEqual(report.required_failures, 0)
        for tool in ("claude", "npx", "cspell", "graphify"):
            self.assertEqual(self.status_of(report, tool), doctor.INFO)
        self.assertEqual(self.status_of(report, "jq (dotnet-master hooks)"), doctor.WARN)

    def test_missing_required_prerequisite_fails(self) -> None:
        report = doctor.run_doctor(self.paths(), which=which_from({}), platform="linux")
        self.assertEqual(self.status_of(report, "git"), doctor.MISSING)
        self.assertGreaterEqual(report.required_failures, 1)

    def test_old_python_is_a_required_failure(self) -> None:
        report = doctor.run_doctor(self.paths(), which=which_from({}), platform="linux", version_info=(3, 10, 9))
        self.assertEqual(self.status_of(report, "python"), doctor.MISSING)

    def test_state_directory_inside_provider_directory_is_rejected(self) -> None:
        report = doctor.run_doctor(self.paths(self.claude / "state"), which=which_from({}), platform="linux")
        self.assertEqual(self.status_of(report, "state directory location"), doctor.MISSING)

    def test_windows_without_symlink_privilege_is_reported_not_probed(self) -> None:
        report = doctor.run_doctor(self.paths(), which=which_from({"bash": r"C:\Windows\System32\bash.exe"}),
                                   platform="win32",
                                   windows_symlink_signal=lambda: ("unlikely", "Developer Mode off"))
        self.assertEqual(self.status_of(report, "symlink creation"), doctor.WARN)
        self.assertEqual(self.status_of(report, "bash (dotnet-master hooks)"), doctor.WARN)
        self.assertEqual(self.status_of(report, "legacy install.sh / use.sh"), doctor.UNKNOWN)

    def test_windows_unknown_symlink_capability(self) -> None:
        report = doctor.run_doctor(self.paths(), which=which_from({}), platform="win32",
                                   windows_symlink_signal=lambda: ("unknown", "no signal"))
        self.assertEqual(self.status_of(report, "symlink creation"), doctor.UNKNOWN)

    def test_crlf_shell_script_is_flagged(self) -> None:
        self.write(self.repo / "install.sh", "#!/usr/bin/env bash\r\necho ok\r\n")
        report = doctor.run_doctor(self.paths(), which=which_from({}), platform="linux")
        self.assertEqual(self.status_of(report, "shell script line endings"), doctor.WARN)

    @unittest.skipIf(shutil.which("git") is None, "git not available")
    def test_repo_symlinks_checked_out_as_plain_files(self) -> None:
        git = shutil.which("git")
        self.write(self.repo / "target.md")
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        subprocess.run([git, "init", "-q", str(self.repo)], check=True, env=env)
        # Record a symlink in the index without needing symlink support on disk.
        blob = subprocess.run([git, "-C", str(self.repo), "hash-object", "-w", "--stdin"], input=b"target.md",
                              capture_output=True, check=True, env=env).stdout.decode().strip()
        subprocess.run([git, "-C", str(self.repo), "update-index", "--add", "--cacheinfo",
                        f"120000,{blob},link.md"], check=True, env=env)
        self.write(self.repo / "link.md", "target.md")  # what a no-symlink checkout leaves
        report = doctor.run_doctor(self.paths(), which=which_from({"git": git}), platform="linux")
        self.assertEqual(self.status_of(report, "repo symlinks checkout"), doctor.WARN)

    def test_doctor_is_read_only(self) -> None:
        self.write_json(self.agents / ".skill-lock.json", {"version": 3, "skills": {}})
        before = inventory(self.base)
        out = io.StringIO()
        with redirect_stdout(out):
            manage.main(["doctor", "--repo", str(self.repo), "--claude-dir", str(self.claude),
                         "--agents-dir", str(self.agents), "--state-dir", str(self.state)])
        self.assertEqual(before, inventory(self.base))
        self.assertFalse(os.path.lexists(self.state))
        self.assertIn("never create", out.getvalue())


class ConfigTest(unittest.TestCase):
    home = Path("/home/user")

    def test_platform_state_defaults_are_outside_provider_directories(self) -> None:
        self.assertEqual(default_state_dir("darwin", {}, self.home),
                         self.home / "Library" / "Application Support" / "personal-ai-settings")
        self.assertEqual(default_state_dir("linux", {}, self.home),
                         self.home / ".local" / "state" / "personal-ai-settings")
        self.assertEqual(default_state_dir("win32", {}, self.home),
                         self.home / "AppData" / "Local" / "personal-ai-settings")

    def test_relative_xdg_state_home_is_ignored(self) -> None:
        self.assertEqual(default_state_dir("linux", {"XDG_STATE_HOME": "relative"}, self.home),
                         self.home / ".local" / "state" / "personal-ai-settings")

    def test_environment_overrides(self) -> None:
        env = {"CLAUDE_CONFIG_DIR": str(Path("/custom/claude").absolute()),
               "PERSONAL_AI_SETTINGS_STATE_DIR": str(Path("/custom/state").absolute())}
        paths = resolve_paths(repo="/r", environ=env, platform="linux", home=self.home)
        self.assertEqual(paths.claude, Path("/custom/claude").absolute())
        self.assertEqual(paths.state, Path("/custom/state").absolute())
        self.assertIsNone(state_dir_problem(paths))

    def test_explicit_arguments_win_over_environment(self) -> None:
        env = {"CLAUDE_CONFIG_DIR": str(Path("/env/claude").absolute())}
        paths = resolve_paths(repo="/r", claude="/arg/claude", environ=env, platform="linux", home=self.home)
        self.assertEqual(paths.claude, Path("/arg/claude").absolute())

    def test_relative_claude_config_dir_is_recorded_as_ignored(self) -> None:
        env = {"CLAUDE_CONFIG_DIR": "rel/claude", "PERSONAL_AI_SETTINGS_STATE_DIR": "rel/state"}
        paths = resolve_paths(repo="/r", environ=env, platform="linux", home=self.home)
        self.assertEqual(paths.claude, (self.home / ".claude").absolute())
        self.assertEqual(paths.ignored_claude_dir, "rel/claude")
        # The state variable is still ignored when relative, but only CLAUDE_CONFIG_DIR is
        # diagnosed: that is the one the installer also reads (Phase 1.1 brief, section 6).
        # resolve_paths makes paths absolute; on Windows "/home/user" gains a drive letter.
        self.assertEqual(paths.state, default_state_dir("linux", env, self.home).absolute())
        # An explicit option replaces the variable, so nothing was ignored.
        paths = resolve_paths(repo="/r", claude="/arg", environ=env, platform="linux", home=self.home)
        self.assertIsNone(paths.ignored_claude_dir)

    def test_long_relative_claude_config_dir_is_truncated_in_the_message(self) -> None:
        long_value = "rel/" + "x" * 100
        paths = resolve_paths(repo="/r", environ={"CLAUDE_CONFIG_DIR": long_value}, platform="linux", home=self.home)
        message = relative_claude_dir_message(paths)
        self.assertNotIn(long_value, message)
        self.assertIn(repr(long_value[:77] + "..."), message)
        short = resolve_paths(repo="/r", environ={"CLAUDE_CONFIG_DIR": "r" * 80}, platform="linux", home=self.home)
        self.assertIn(repr("r" * 80), relative_claude_dir_message(short))


class DoctorConfigTest(TempTreeCase):
    def test_relative_claude_config_dir_gets_an_actionable_warning(self) -> None:
        self.make_skill("alpha")
        paths = resolve_paths(str(self.repo), None, str(self.agents), str(self.state),
                              environ={"CLAUDE_CONFIG_DIR": "relative/claude"}, platform="linux", home=self.home)
        report = doctor.run_doctor(paths, which=which_from({}), platform="linux")
        check = next(c for c in report.checks if c.name == "CLAUDE_CONFIG_DIR")
        self.assertEqual(check.status, doctor.WARN)
        self.assertIn("relative", check.detail)
        self.assertIn("ignored", check.detail)
        self.assertIn(str(self.home / ".claude"), check.detail)
        self.assertIn("absolute path", check.detail)

    def test_relative_state_dir_variable_is_not_diagnosed(self) -> None:
        self.make_skill("alpha")
        paths = resolve_paths(str(self.repo), str(self.claude), str(self.agents), None,
                              environ={"PERSONAL_AI_SETTINGS_STATE_DIR": "rel/state"}, platform="linux",
                              home=self.home)
        report = doctor.run_doctor(paths, which=which_from({}), platform="linux")
        self.assertNotIn("CLAUDE_CONFIG_DIR", [c.name for c in report.checks])
        self.assertFalse([c for c in report.checks if "rel/state" in c.detail])


if __name__ == "__main__":
    unittest.main()
