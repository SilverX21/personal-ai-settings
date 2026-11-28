"""Behavior of the legacy Bash installer, run against an isolated fake home.

The script is copied into a temporary fake repository and run with HOME and
CLAUDE_CONFIG_DIR pointing at a temporary fake home, so the real environment is never
touched. POSIX only: the legacy installer is a Bash script that creates symlinks.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from tests.support import REPO_ROOT, TempTreeCase, inventory

BASH = shutil.which("bash")


@unittest.skipIf(os.name == "nt", "legacy install.sh is POSIX-only (Bash + symlinks); see tools/README.md")
@unittest.skipIf(BASH is None, "bash not found on PATH")
class LegacyInstallerTest(TempTreeCase):
    def setUp(self) -> None:
        super().setUp()
        shutil.copy2(REPO_ROOT / "install.sh", self.repo / "install.sh")
        self.make_skill("alpha")
        self.make_skill("beta")
        self.make_agent("helper")
        # Desired third-party state pointing at a source that does not exist: any
        # attempt to fetch it fails locally, without network access.
        self.write_json(self.repo / "third-party" / "manifest.json", {
            "skills": [{"name": "remote-skill", "url": (self.base / "no-such-remote").as_uri(),
                        "skillPath": "skills/remote-skill/SKILL.md"}],
        })
        self.write_json(self.repo / "third-party" / "skill-lock.json",
                        {"version": 3, "skills": {"repo-only-entry": {"source": "x/y"}}})
        # Native lock owned by the skills CLI, with metadata the repository does not know.
        self.native_lock = self.write_json(self.agents / ".skill-lock.json", {
            "version": 3, "skills": {"native-entry": {"source": "a/b", "unknownField": 1}},
            "dismissed": {}, "lastSelectedAgents": ["claude-code"],
        })
        self.write(self.agents / "skills" / "native-entry" / "SKILL.md")

    def run_installer(self, *args: str, claude_config_dir: str | None = None) -> subprocess.CompletedProcess:
        env = {"HOME": str(self.home), "CLAUDE_CONFIG_DIR": claude_config_dir or str(self.claude),
               "PATH": os.environ.get("PATH", ""), "LC_ALL": "C"}
        return subprocess.run([BASH, str(self.repo / "install.sh"), *args], cwd=self.repo,
                              env=env, capture_output=True, text=True, timeout=60)

    def snapshot(self) -> dict:
        return {"home": inventory(self.home), "repo": inventory(self.repo)}

    # --- preview ----------------------------------------------------------------

    def test_default_invocation_is_a_preview_and_changes_nothing(self) -> None:
        before = self.snapshot()
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(before, self.snapshot())
        self.assertIn("preview", result.stdout.lower())
        self.assertIn("would link", result.stdout)

    def test_preview_with_conflicts_changes_nothing(self) -> None:
        self.write(self.claude / "skills" / "alpha" / "SKILL.md", "unmanaged\n")
        before = self.snapshot()
        result = self.run_installer()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(before, self.snapshot())

    # --- native lock and third-party --------------------------------------------

    def test_apply_never_writes_the_native_lock(self) -> None:
        before = self.native_lock.read_bytes()
        result = self.run_installer("--apply")
        self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        self.assertEqual(before, self.native_lock.read_bytes())
        self.assertEqual(sorted(p.name for p in self.agents.iterdir()), [".skill-lock.json", "skills"])

    def test_apply_does_not_fetch_or_link_third_party_skills(self) -> None:
        native_before = inventory(self.agents)
        result = self.run_installer("--apply")
        self.assertEqual(native_before, inventory(self.agents))
        self.assertFalse((self.agents / "skills" / "remote-skill").exists())
        self.assertFalse(os.path.lexists(self.claude / "skills" / "native-entry"))
        self.assertNotIn("fetched", result.stdout)

    # --- existing components ----------------------------------------------------

    def test_apply_preserves_unmanaged_directory_and_reports_conflict(self) -> None:
        unmanaged = self.write(self.claude / "skills" / "alpha" / "SKILL.md", "live copy\n")
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(unmanaged.read_text(), "live copy\n")
        self.assertFalse((self.claude / "skills" / "alpha").is_symlink())
        self.assertFalse((self.claude / ".backups").exists())
        self.assertIn("conflict", result.stdout + result.stderr)

    def test_apply_preserves_existing_file_at_agent_target(self) -> None:
        live = self.write(self.claude / "agents" / "helper.md", "live agent\n")
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(live.read_text(), "live agent\n")
        self.assertFalse(live.is_symlink())

    def test_apply_preserves_symlink_pointing_elsewhere(self) -> None:
        self.require_symlinks()
        elsewhere = self.write(self.base / "elsewhere" / "SKILL.md").parent
        (self.claude / "skills").mkdir(parents=True)
        link = self.claude / "skills" / "alpha"
        os.symlink(elsewhere, link)
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(os.readlink(link), str(elsewhere))

    def test_apply_preserves_dangling_symlink(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir(parents=True)
        link = self.claude / "skills" / "alpha"
        os.symlink(self.base / "gone", link)
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(link.is_symlink())
        self.assertEqual(os.readlink(link), str(self.base / "gone"))
        self.assertIn("dangling", result.stdout + result.stderr)

    def test_apply_links_only_missing_components_and_is_idempotent(self) -> None:
        self.require_symlinks()
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for name in ("alpha", "beta"):
            link = self.claude / "skills" / name
            self.assertTrue(link.is_symlink())
            self.assertEqual(Path(os.readlink(link)).resolve(), (self.repo / "skills" / name).resolve())
        self.assertTrue((self.claude / "agents" / "helper.md").is_symlink())
        after_first = self.snapshot()
        second = self.run_installer("--apply")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(after_first, self.snapshot())

    def test_existing_link_created_by_old_installer_is_accepted(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir(parents=True)
        # The previous installer linked "<repo>/skills/<name>/" with a trailing slash.
        os.symlink(str(self.repo / "skills" / "alpha") + "/", self.claude / "skills" / "alpha")
        result = self.run_installer()
        alpha_lines = [line for line in (result.stdout + result.stderr).splitlines()
                       if line.rstrip().endswith("/skills/alpha")]
        self.assertTrue(alpha_lines, result.stdout)
        self.assertTrue(all("ok" in line and "conflict" not in line for line in alpha_lines), alpha_lines)

    # --- repo git hooks ---------------------------------------------------------

    def git_repo(self) -> list[str]:
        """Make the fake repo a git checkout; return the git command prefix for it."""
        git = shutil.which("git")
        if git is None:
            self.skipTest("git not found on PATH")
        # Fake HOME and no system config: the real user's git config must not apply.
        self.git_env = {"HOME": str(self.home), "PATH": os.environ.get("PATH", ""),
                        "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}
        subprocess.run([git, "init", "-q", str(self.repo)], env=self.git_env, check=True,
                       capture_output=True, timeout=60)
        return [git, "-C", str(self.repo)]

    def hooks_path(self, git: list[str]) -> str:
        result = subprocess.run([*git, "config", "--get", "core.hooksPath"], env=self.git_env,
                                capture_output=True, text=True, timeout=60)
        return result.stdout.strip()

    def test_preview_does_not_set_hooks_path(self) -> None:
        git = self.git_repo()
        result = self.run_installer()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("would set", result.stdout)
        self.assertEqual(self.hooks_path(git), "")

    def test_apply_sets_hooks_path_when_unset(self) -> None:
        git = self.git_repo()
        result = self.run_installer("--apply")
        self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        self.assertEqual(self.hooks_path(git), ".githooks")

    def test_apply_keeps_a_different_hooks_path_and_reports_conflict(self) -> None:
        git = self.git_repo()
        subprocess.run([*git, "config", "core.hooksPath", "custom-hooks"], env=self.git_env,
                       check=True, timeout=60)
        result = self.run_installer("--apply")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("already set to 'custom-hooks'", result.stdout)
        self.assertEqual(self.hooks_path(git), "custom-hooks")

    # --- arguments --------------------------------------------------------------

    def test_removed_link_only_flag_is_rejected_without_changes(self) -> None:
        before = self.snapshot()
        result = self.run_installer("--link-only")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(before, self.snapshot())

    def test_relative_claude_config_dir_is_rejected_without_changes(self) -> None:
        # A relative value would resolve against the cwd, and tools/manage.py ignores it,
        # so the installer and `status` would look at different directories.
        for args in ((), ("--apply",)):
            with self.subTest(args=args):
                before = self.snapshot()
                result = self.run_installer(*args, claude_config_dir="relative-claude")
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(before, self.snapshot())
                self.assertIn("CLAUDE_CONFIG_DIR", result.stderr)

    def test_help_prints_both_usage_lines_without_changes(self) -> None:
        before = self.snapshot()
        result = self.run_installer("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("./install.sh            preview", result.stdout)
        self.assertIn("./install.sh --apply", result.stdout)
        self.assertNotIn("Exit codes", result.stdout)
        self.assertEqual(before, self.snapshot())

    def test_unknown_argument_is_rejected_without_changes(self) -> None:
        before = self.snapshot()
        result = self.run_installer("--force")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(before, self.snapshot())


if __name__ == "__main__":
    unittest.main()
