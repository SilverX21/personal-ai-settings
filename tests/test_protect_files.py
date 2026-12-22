"""Run with python3 -B -m unittest discover -s tests -p test_protect_files.py -v.

The policy covers file-edit tools only.
Only synthetic tool events and disposable Git repositories are used.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


HOOK = Path(__file__).resolve().parents[1] / "hooks" / "protect-files.sh"
ALLOW, BLOCK = 0, 2


class ProtectFilesTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hook tests ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.env = dict(PATH=os.environ["PATH"], HOME=str(self.root),
                        GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for command in ("python3", "bash", "git"):
            self.assertIsNotNone(shutil.which(command), f"Missing {command}")

    def check_event(self, payload, expected, **env):
        result = subprocess.run(
            [HOOK], cwd=self.root, env={**self.env, **env},
            input=payload, text=True, capture_output=True, timeout=5,
        )
        self.assertEqual(result.returncode, expected, f"{payload}: {result.stderr}")
        if expected == BLOCK:
            self.assertTrue(result.stderr.strip(), "Explain why the action was blocked")

    def check_path(self, path, expected, tool="Edit", **env):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        event = {"tool_name": tool, "tool_input": {key: str(path)}}
        self.check_event(json.dumps(event), expected, **env)

    def test_secret_files(self):
        for tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
            with self.subTest(tool=tool):
                self.check_path(self.root / ".env.production", BLOCK, tool)
        self.check_path(".env", BLOCK)

    def test_case_alias_on_case_insensitive_volume(self):
        (self.root / ".env").touch()
        if not (self.root / ".ENV").exists():
            self.skipTest("Temporary volume is case-sensitive")
        self.check_path(".ENV", BLOCK)

    def test_editable_files(self):
        for name in (".env.example", ".env.sample", ".env.template", ".env.dist",
                     "appsettings.json", "package.json", "my files/Program.cs"):
            with self.subTest(name=name):
                self.check_path(name, ALLOW)

    def test_generated_files(self):
        for name in ("package-lock.json", "npm-shrinkwrap.json", "packages.lock.json",
                     "yarn.lock", "pnpm-lock.yaml", "bun.lockb", ".terraform.lock.hcl",
                     "terraform.tfstate", "terraform.tfstate.backup"):
            with self.subTest(name=name):
                self.check_path(name, BLOCK)

    def test_unrelated_tools_are_outside_this_hook(self):
        for tool in ("Read", "Bash"):
            with self.subTest(tool=tool):
                self.check_event(json.dumps({"tool_name": tool, "tool_input": {}}), ALLOW)

    def test_invalid_input(self):
        for payload in ("{", '{"tool_name":"Write","tool_input":{}}'):
            with self.subTest(payload=payload):
                self.check_event(payload, BLOCK)

    def test_missing_parser_runtime(self):
        (self.root / "bash").symlink_to(shutil.which("bash"))
        self.check_path(".env", BLOCK, PATH=str(self.root))

    def test_aliases_and_event_cwd(self):
        folder = self.root / "linked files"
        folder.mkdir()
        (folder / "alias.txt").symlink_to(".env")
        (folder / ".env").touch()
        (folder / "loop").symlink_to("loop")
        for name in ("alias.txt", "loop"):
            with self.subTest(name=name):
                self.check_event(json.dumps({"tool_name": "Write", "cwd": str(folder),
                                             "tool_input": {"file_path": name}}), BLOCK)
        (folder / ".env.local").symlink_to("ordinary.txt")
        self.check_path(folder / ".env.local", BLOCK)

    def test_unborn_branch(self):
        self.git("init", "--quiet")
        folder = self.root / "Migrations"
        folder.mkdir()
        (folder / "First.cs").touch()
        self.git("add", ".")
        self.check_path(folder / "First.cs", ALLOW)

    def git(self, *args):
        subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
             "-c", "core.hooksPath=" + os.devnull, *args],
            cwd=self.root, env=self.env, check=True, capture_output=True, timeout=10,
        )

    def test_migrations(self):
        self.git("init", "--quiet")
        folder = self.root / "Data Layer" / "Migrations"
        folder.mkdir(parents=True)
        old = folder / "001_Initial.cs"
        snapshot = folder / "AppModelSnapshot.cs"
        old.touch()
        snapshot.touch()
        self.git("add", ".")
        self.git("commit", "-qm", "Initial migration")
        new = folder / "002_New.cs"
        new.touch()
        self.check_path(new, ALLOW)
        self.git("add", str(new))
        for path, expected in ((old, BLOCK), (old.relative_to(self.root), BLOCK),
                               (snapshot, ALLOW), (new, ALLOW)):
            with self.subTest(path=str(path)):
                self.check_path(path, expected)
        alias = self.root / "alias.cs"
        alias.symlink_to(old)
        self.check_path(alias, BLOCK)
        old.unlink()
        self.check_path(old, BLOCK)
        old.write_text("// modified")
        self.check_path(old, BLOCK)


if __name__ == "__main__":
    unittest.main()
