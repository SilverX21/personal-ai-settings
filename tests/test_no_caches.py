"""Running the read-only commands must not write bytecode caches next to the tooling."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

from tests.support import REPO_ROOT, TempTreeCase, inventory


class NoCacheWritesTest(TempTreeCase):
    def test_status_and_doctor_leave_the_tools_directory_unchanged(self) -> None:
        tools = self.base / "tools-copy"
        shutil.copytree(REPO_ROOT / "tools", tools, ignore=shutil.ignore_patterns("__pycache__"))
        self.make_skill("alpha")
        before = {"tools": inventory(tools), "fixture": inventory(self.repo)}
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        for command in ("status", "doctor"):
            result = subprocess.run(
                [sys.executable, str(tools / "manage.py"), command, "--repo", str(self.repo),
                 "--claude-dir", str(self.claude), "--agents-dir", str(self.agents),
                 "--state-dir", str(self.state)],
                capture_output=True, text=True, env=env, timeout=60)
            self.assertIn(result.returncode, (0, 1), result.stdout + result.stderr)
        self.assertEqual(before, {"tools": inventory(tools), "fixture": inventory(self.repo)})
        self.assertFalse(os.path.lexists(self.state))


if __name__ == "__main__":
    unittest.main()
