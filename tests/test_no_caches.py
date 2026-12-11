"""Running the read-only commands must not write bytecode caches next to the tooling."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from tests.support import REPO_ROOT, TempTreeCase, inventory


class NoCacheWritesTest(TempTreeCase):
    def test_read_only_commands_and_previews_leave_the_tools_directory_unchanged(self) -> None:
        tools = self.base / "tools-copy"
        shutil.copytree(REPO_ROOT / "tools", tools, ignore=shutil.ignore_patterns("__pycache__"))
        self.make_skill("alpha")
        before = {"tools": inventory(tools), "fixture": inventory(self.repo)}
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        env["PERSONAL_AI_SETTINGS_COORD_DIR"] = str(self.base / "coord")
        commands = (["status"], ["doctor"], ["install", "skill", "alpha", "--mode", "copy"], ["recover"],
                    ["rebind"])
        for command in commands:
            result = subprocess.run(
                [sys.executable, str(tools / "manage.py"), *command, "--repo", str(self.repo),
                 "--claude-dir", str(self.claude), "--agents-dir", str(self.agents),
                 "--state-dir", str(self.state)],
                capture_output=True, text=True, env=env, timeout=60)
            self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        self.assertEqual(before, {"tools": inventory(tools), "fixture": inventory(self.repo)})
        self.assertFalse(os.path.lexists(self.state))
        self.assertFalse(os.path.lexists(self.base / "coord"))


if __name__ == "__main__":
    unittest.main()
