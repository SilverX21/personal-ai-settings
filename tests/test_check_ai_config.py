"""Isolated read-only CLI tests for tools/check_ai_config.py."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "check_ai_config.py"


class CheckAiConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / "home"
        self.repo = self.root / "repo"
        self.project = self.root / "work-project"
        self.home.mkdir()
        self.repo.mkdir()
        self.project.mkdir()

        self.kernel = "# AGENTS.md\n\nShared kernel rules.\n"
        (self.repo / "AGENTS.md").write_text(self.kernel, encoding="utf-8")

        # Populate aligned live surfaces in isolated home.
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".codex").mkdir(parents=True)
        (self.home / ".gemini" / "config").mkdir(parents=True)
        (self.home / ".config" / "opencode").mkdir(parents=True)
        (self.home / ".claude" / "CLAUDE.md").write_text(self.kernel, encoding="utf-8")
        (self.home / ".codex" / "AGENTS.md").write_text(
            self.kernel + "\n## Codex routing\nLocal suffix.\n", encoding="utf-8"
        )
        (self.home / ".gemini" / "config" / "AGENTS.md").write_text(
            self.kernel + "\n## Graphify\nGraphify suffix.\n", encoding="utf-8"
        )
        (self.home / "AGENTS.md").write_text(
            self.kernel + "\n## Graphify\nGraphify suffix.\n", encoding="utf-8"
        )
        (self.home / ".config" / "opencode" / "AGENTS.md").write_text(
            self.kernel + "\n## OpenCode\nOpenCode suffix.\n", encoding="utf-8"
        )

        # Clean codex config + claude config with matching pinned MCP version.
        (self.home / ".codex" / "config.toml").write_text(
            f'[projects."{self.project}"]\ntrust_level = "trusted"\n\n'
            '[mcp_servers.playwright]\ncommand = "npx"\n'
            'args = ["-y", "@playwright/mcp@0.0.83"]\n'
            'env = { SECRET_TOKEN = "super-secret-codex-value" }\n',
            encoding="utf-8",
        )
        (self.home / ".claude.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "playwright": {
                            "command": "npx",
                            "args": ["-y", "@playwright/mcp@0.0.83", "--token=super-secret-claude-arg"],
                            "env": {"API_KEY": "super-secret-claude-env"},
                        }
                    }
                }
            ),
            encoding="utf-8",
        )

        # Clean skill installed via symlink into ~/.claude/skills.
        skill_dir = self.repo / "skills" / "dotnet-master"
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            "---\nname: dotnet-master\nversion: 2.0.0\n---\nBody\n", encoding="utf-8"
        )
        (self.home / ".claude" / "skills").mkdir(parents=True)
        (self.home / ".claude" / "skills" / "dotnet-master").symlink_to(skill_dir)

    def inventory(self):
        return {
            p: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.lstat().st_size)
            for p in self.root.rglob("*")
        }

    def run_cli(self, *args):
        before = self.inventory()
        result = subprocess.run(
            [sys.executable, "-IB", str(SCRIPT), "--home", str(self.home), "--repo", str(self.repo), *args],
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(self.inventory(), before, "read-only check modified files")
        self.assertNotIn("Traceback", result.stderr)
        combined = result.stdout + result.stderr
        for secret in ("super-secret-codex-value", "super-secret-claude-arg", "super-secret-claude-env"):
            self.assertNotIn(secret, combined)
        return result

    def test_clean_setup_exits_zero(self):
        res = self.run_cli()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Summary: 0 finding(s), 0 error(s)", res.stdout)

    def test_missing_trusted_path_detected(self):
        missing = self.root / "gone-project"
        cfg = self.home / ".codex" / "config.toml"
        cfg.write_text(
            cfg.read_text(encoding="utf-8") + f'\n[projects."{missing}"]\ntrust_level = "trusted"\n',
            encoding="utf-8",
        )
        res = self.run_cli("--check", "trusted-paths")
        self.assertEqual(res.returncode, 1)
        self.assertIn(f"missing trusted path in ~/.codex/config.toml: {missing}", res.stdout)
        self.assertNotIn(str(self.project), res.stdout)

    def test_kernel_drift_and_missing_surface(self):
        (self.home / ".claude" / "CLAUDE.md").write_text("# Drifted\n", encoding="utf-8")
        (self.home / ".config" / "opencode" / "AGENTS.md").unlink()
        res = self.run_cli("--check", "kernel-drift")
        self.assertEqual(res.returncode, 1)
        self.assertIn("claude drifted from repo AGENTS.md", res.stdout)
        self.assertIn("missing opencode instruction file", res.stdout)

    def test_duplicate_skills_broken_links_and_trash_ignored(self):
        # Copy (not symlink) in ~/.codex/skills triggers duplicate + version mismatch.
        dup = self.home / ".codex" / "skills" / "dotnet-master"
        dup.mkdir(parents=True)
        (dup / "SKILL.md").write_text(
            "---\nname: dotnet-master\nversion: 1.0.0\n---\nOld body\n", encoding="utf-8"
        )
        # Broken symlink in ~/.agents/skills.
        (self.home / ".agents" / "skills").mkdir(parents=True)
        (self.home / ".agents" / "skills" / "broken-skill").symlink_to(self.root / "does-not-exist")
        # .trash copy should be ignored.
        trash = self.home / ".agents" / "skills" / ".trash" / "dotnet-master"
        trash.mkdir(parents=True)
        (trash / "SKILL.md").write_text("---\nname: dotnet-master\nversion: 0.1.0\n---\n", encoding="utf-8")
        # Synced container UUID should never be printed in output.
        synced = self.home / ".agents" / "skills" / "synced" / "org-uuid-secret-1234" / "dotnet-master"
        synced.mkdir(parents=True)
        (synced / "SKILL.md").write_text("---\nname: dotnet-master\nversion: 1.0.0\n---\nSynced\n", encoding="utf-8")

        res = self.run_cli("--check", "skills", "--check", "versions")
        self.assertEqual(res.returncode, 1)
        self.assertIn("duplicate skill 'dotnet-master' across 3 distinct trees", res.stdout)
        self.assertIn("broken symlink in agents: broken-skill", res.stdout)
        self.assertIn("skill 'dotnet-master' version differs in codex: 1.0.0 vs repo 2.0.0", res.stdout)
        self.assertNotIn("0.1.0", res.stdout)
        self.assertNotIn("org-uuid-secret-1234", res.stdout)

    def test_same_version_different_hash_and_mcp_drift(self):
        dup = self.home / ".agents" / "skills" / "dotnet-master"
        dup.mkdir(parents=True)
        (dup / "SKILL.md").write_text(
            "---\nname: dotnet-master\nversion: 2.0.0\n---\nEdited body\n", encoding="utf-8"
        )
        cfg = self.home / ".codex" / "config.toml"
        cfg.write_text(
            cfg.read_text(encoding="utf-8").replace("@playwright/mcp@0.0.83", "@playwright/mcp@latest"),
            encoding="utf-8",
        )
        res = self.run_cli("--check", "versions", "--json")
        self.assertEqual(res.returncode, 1)
        payload = json.loads(res.stdout)
        messages = [f["message"] for f in payload["findings"]]
        self.assertTrue(any("SKILL.md hash differs in agents" in m for m in messages), messages)
        self.assertTrue(any("unpinned MCP package in codex server 'playwright': @playwright/mcp@latest" in m for m in messages), messages)
        self.assertTrue(any("MCP package version mismatch for '@playwright/mcp'" in m for m in messages), messages)

    def test_malformed_config_returns_exit_two(self):
        (self.home / ".codex" / "config.toml").write_text("not = [valid toml", encoding="utf-8")
        res = self.run_cli("--check", "trusted-paths")
        self.assertEqual(res.returncode, 2)
        self.assertIn("ERROR", res.stdout)

    def test_missing_canonical_agents_returns_exit_two(self):
        (self.repo / "AGENTS.md").unlink()
        res = self.run_cli("--check", "kernel-drift")
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot read canonical", res.stdout)


if __name__ == "__main__":
    unittest.main()
