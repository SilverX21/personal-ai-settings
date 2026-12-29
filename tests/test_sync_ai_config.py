"""Isolated unit tests for tools/sync_ai_config.py (never touches live $HOME)."""

from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNC_SCRIPT = REPO_ROOT / "tools" / "sync_ai_config.py"
CHECK_SCRIPT = REPO_ROOT / "tools" / "check_ai_config.py"


def tree_snapshot(root: Path) -> dict[str, tuple[str, bytes | str]]:
    snap: dict[str, tuple[str, bytes | str]] = {}
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root))
        if p.is_symlink():
            snap[rel] = ("link", str(p.readlink()))
        elif p.is_file():
            snap[rel] = ("file", p.read_bytes())
        elif p.is_dir():
            snap[rel] = ("dir", "")
    return snap


class SyncAiConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.home.mkdir()
        self.repo.mkdir()

        self.kernel = "# AGENTS.md\n\nShared kernel rules.\n"
        (self.repo / "AGENTS.md").write_text(self.kernel, encoding="utf-8")
        (self.repo / "adapters" / "codex").mkdir(parents=True)
        (self.repo / "adapters" / "antigravity").mkdir(parents=True)
        (self.repo / "adapters" / "opencode").mkdir(parents=True)

        (self.repo / "adapters" / "codex" / "AGENTS.suffix.md.in").write_text(
            "## Routing\nRead `{repo}/skills/dotnet-master/SKILL.md`.\n",
            encoding="utf-8",
        )
        (self.repo / "adapters" / "antigravity" / "AGENTS.suffix.md").write_text(
            "## graphify\nUse graphify.\n",
            encoding="utf-8",
        )
        (self.repo / "adapters" / "opencode" / "AGENTS.suffix.md").write_text(
            "## OpenCode Preferences\nUse Plan mode.\n",
            encoding="utf-8",
        )

    def run_sync(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-IB", str(SYNC_SCRIPT), *args, "--home", str(self.home), "--repo", str(self.repo)],
            capture_output=True,
            text=True,
            check=False,
        )

    def write_aligned_home(self) -> None:
        res = self.run_sync("plan", "--json")
        self.assertEqual(res.returncode, 1, res.stderr)
        token = json.loads(res.stdout)["confirm_token"]
        apply_res = self.run_sync("apply", "--confirm", token)
        self.assertEqual(apply_res.returncode, 0, apply_res.stderr)

    def test_apply_then_check_and_kernel_drift_clean(self) -> None:
        self.write_aligned_home()
        check_res = self.run_sync("check")
        self.assertEqual(check_res.returncode, 0, check_res.stdout + check_res.stderr)
        self.assertIn("Summary: 0 change(s), 0 error(s)", check_res.stdout)

        # Verify {repo} expansion in Codex output.
        codex_text = (self.home / ".codex" / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn(f"{self.repo.resolve()}/skills/dotnet-master/SKILL.md", codex_text)
        self.assertNotIn("{repo}", codex_text)

        # Verify check_ai_config.py agrees there is 0 kernel drift.
        health = subprocess.run(
            [
                sys.executable, "-IB", str(CHECK_SCRIPT),
                "--home", str(self.home), "--repo", str(self.repo),
                "--check", "kernel-drift",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(health.returncode, 0, health.stdout + health.stderr)

    def test_plan_is_read_only_and_emits_token(self) -> None:
        before = tree_snapshot(self.home)
        res = self.run_sync("plan", "--json")
        after = tree_snapshot(self.home)
        self.assertEqual(res.returncode, 1)
        self.assertEqual(before, after)
        data = json.loads(res.stdout)
        self.assertEqual(len(data["confirm_token"]), 16)
        self.assertEqual(len(data["targets"]), 5)
        self.assertTrue(all(t["status"] == "missing" for t in data["targets"]))

    def test_apply_requires_exact_confirm_token(self) -> None:
        before = tree_snapshot(self.home)
        res_no_token = self.run_sync("apply")
        self.assertEqual(res_no_token.returncode, 2)
        self.assertEqual(before, tree_snapshot(self.home))

        res_bad_token = self.run_sync("apply", "--confirm", "0000000000000000")
        self.assertEqual(res_bad_token.returncode, 2)
        self.assertEqual(before, tree_snapshot(self.home))

    def test_apply_creates_verified_backup_and_preserves_unrelated_files(self) -> None:
        # Seed drifted Claude file + untouched Codex agent & config files.
        (self.home / ".claude").mkdir(parents=True)
        old_claude = b"# Old custom CLAUDE.md\nSECRET_MARKER_DO_NOT_PRINT\n"
        (self.home / ".claude" / "CLAUDE.md").write_bytes(old_claude)
        (self.home / ".codex" / "agents").mkdir(parents=True)
        agent_file = self.home / ".codex" / "agents" / "aws-architect.agent.toml"
        agent_file.write_text('name = "aws-architect"\n', encoding="utf-8")

        plan_res = self.run_sync("plan", "--json")
        self.assertNotIn("SECRET_MARKER_DO_NOT_PRINT", plan_res.stdout + plan_res.stderr)
        token = json.loads(plan_res.stdout)["confirm_token"]

        backup_root = self.root / "backups"
        apply_res = self.run_sync("apply", "--confirm", token, "--backup-dir", str(backup_root))
        self.assertEqual(apply_res.returncode, 0, apply_res.stdout + apply_res.stderr)
        self.assertNotIn("SECRET_MARKER_DO_NOT_PRINT", apply_res.stdout + apply_res.stderr)

        # Backup directory exists with 0700 mode, 0600 backup file, valid SHA256SUMS, and README.
        backup_dirs = list(backup_root.iterdir())
        self.assertEqual(len(backup_dirs), 1)
        bdir = backup_dirs[0]
        self.assertEqual(stat.S_IMODE(bdir.stat().st_mode), 0o700)
        bak = bdir / "claude-CLAUDE.md.bak"
        self.assertEqual(bak.read_bytes(), old_claude)
        self.assertEqual(stat.S_IMODE(bak.stat().st_mode), 0o600)
        sums = (bdir / "SHA256SUMS").read_text(encoding="utf-8")
        self.assertIn(f"{sha256(old_claude).hexdigest()}  claude-CLAUDE.md.bak", sums)
        self.assertTrue((bdir / "README.md").is_file())

        # Target file updated with 0644; unrelated Codex agent untouched.
        self.assertEqual(stat.S_IMODE((self.home / ".claude" / "CLAUDE.md").stat().st_mode), 0o644)
        self.assertEqual(agent_file.read_text(encoding="utf-8"), 'name = "aws-architect"\n')

    def test_target_filtering_updates_only_selected_surface(self) -> None:
        plan_res = self.run_sync("plan", "--target", "claude", "--json")
        self.assertEqual(plan_res.returncode, 1)
        token = json.loads(plan_res.stdout)["confirm_token"]

        apply_res = self.run_sync("apply", "--target", "claude", "--confirm", token)
        self.assertEqual(apply_res.returncode, 0, apply_res.stderr)
        self.assertTrue((self.home / ".claude" / "CLAUDE.md").is_file())
        self.assertFalse((self.home / ".codex" / "AGENTS.md").exists())
        self.assertFalse((self.home / ".gemini" / "config" / "AGENTS.md").exists())
        self.assertFalse((self.home / "AGENTS.md").exists())
        self.assertFalse((self.home / ".config" / "opencode" / "AGENTS.md").exists())

    def test_refuses_symlink_destination(self) -> None:
        (self.home / ".claude").mkdir(parents=True)
        outside = self.root / "outside.md"
        outside.write_text("keep me", encoding="utf-8")
        (self.home / ".claude" / "CLAUDE.md").symlink_to(outside)

        res = self.run_sync("check", "--target", "claude")
        self.assertEqual(res.returncode, 2)
        self.assertIn("refusing symlink destination", res.stdout)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep me")

    def test_missing_kernel_returns_error_exit_2(self) -> None:
        (self.repo / "AGENTS.md").unlink()
        res = self.run_sync("check")
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot read canonical kernel", res.stdout)


if __name__ == "__main__":
    unittest.main()
