"""Shared test fixtures: isolated temporary trees and filesystem inventories.

Nothing here touches the real home directory. Every fixture lives under a fresh
temporary directory that is removed after the test.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def run_isolated(code: str, timeout: float = 10) -> subprocess.CompletedProcess:
    """Run `code` in a child Python, so a call that blocks fails the test instead of hanging it."""
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "tools"), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                          timeout=timeout)


def symlinks_supported(base: Path) -> tuple[bool, str]:
    """Probe symlink creation inside an isolated test directory."""
    probe_target = base / ".probe-target"
    probe_link = base / ".probe-link"
    probe_target.mkdir(exist_ok=True)
    try:
        os.symlink(probe_target, probe_link, target_is_directory=True)
    except (OSError, NotImplementedError) as exc:
        return False, f"symlink creation unavailable: {exc}"
    finally:
        if probe_link.is_symlink():
            probe_link.unlink()
        probe_target.rmdir()
    return True, ""


def inventory(root: Path) -> dict[str, tuple]:
    """Map every entry under root (without following links) to a comparable signature."""
    result: dict[str, tuple] = {}
    if not os.path.lexists(root):
        return result
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(os.scandir(current))
        except OSError as exc:
            result[str(current.relative_to(root))] = ("unreadable", type(exc).__name__)
            continue
        for entry in entries:
            path = Path(entry.path)
            rel = path.relative_to(root).as_posix()
            st = os.lstat(path)
            if stat.S_ISLNK(st.st_mode):
                result[rel] = ("link", os.readlink(path))
            elif stat.S_ISDIR(st.st_mode):
                result[rel] = ("dir", stat.S_IMODE(st.st_mode))
                stack.append(path)
            else:
                try:
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    digest = "unreadable"
                result[rel] = ("file", digest, stat.S_IMODE(st.st_mode))
    return result


class TempTreeCase(unittest.TestCase):
    """Creates a fake repository and a fake home directory per test."""

    def setUp(self) -> None:
        # Spaces and non-ASCII characters on purpose: real paths contain both.
        self._tmp = tempfile.TemporaryDirectory(prefix="pais test ")
        self.base = Path(self._tmp.name) / "fixture ç"
        self.base.mkdir()
        self.repo = self.base / "repo"
        self.home = self.base / "home"
        self.claude = self.home / ".claude"
        self.agents = self.home / ".agents"
        self.state = self.base / "state"
        self.repo.mkdir()
        self.home.mkdir()

    def tearDown(self) -> None:
        # Restore permissions changed by permission tests so cleanup can succeed.
        for dirpath, dirnames, _ in os.walk(self.base, followlinks=False):
            for name in dirnames:
                path = Path(dirpath) / name
                if not path.is_symlink():
                    try:
                        os.chmod(path, 0o755)
                    except OSError:
                        pass
        self._tmp.cleanup()

    # --- builders -----------------------------------------------------------

    def write(self, path: Path, text: str = "content\n") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")
        return path

    def write_json(self, path: Path, data) -> Path:
        return self.write(path, json.dumps(data, indent=2))

    def make_skill(self, name: str, body: str = "body\n") -> Path:
        skill = self.repo / "skills" / name
        self.write(skill / "SKILL.md", f"---\nname: {name}\ndescription: test\n---\n{body}")
        return skill

    def make_agent(self, name: str, model: str | None = "claude-sonnet-5-5") -> Path:
        front = f"model: {model}\n" if model else ""
        return self.write(self.repo / "agents" / f"{name}.md", f"---\nname: {name}\n{front}---\nbody\n")

    def copy_tree(self, src: Path, dest: Path) -> None:
        shutil.copytree(src, dest, symlinks=True)

    def dir_link(self, target, link) -> None:
        # Windows needs to know a link is a directory link, even when the target is
        # relative or missing; the flag is ignored on POSIX.
        os.symlink(target, link, target_is_directory=True)

    def require_symlinks(self) -> None:
        ok, reason = symlinks_supported(self.base)
        if not ok:
            self.skipTest(reason)
