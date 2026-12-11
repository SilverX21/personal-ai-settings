"""Fixtures for lifecycle tests: an isolated repo, provider, native, state and coordination tree.

Every subprocess gets HOME pointed at the fixture and the coordination override set, and
every variable that could redirect a write to the real home directory is removed. A
class-level guard fails if the real default state or coordination directory changed.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from aisettings import config, fsops
from tests.support import REPO_ROOT, TempTreeCase, inventory

MANAGE = REPO_ROOT / "tools" / "manage.py"
SCRUBBED = ("CLAUDE_CONFIG_DIR", "XDG_STATE_HOME", "LOCALAPPDATA", config.STATE_DIR_ENV, config.COORD_DIR_ENV,
            "PERSONAL_AI_SETTINGS_TEST_BARRIER", "PYTHONPATH")
POSIX_WRITES = fsops.write_support_problem() is None


def _real_defaults() -> dict[str, tuple]:
    home = Path.home()
    result = {}
    for path in (config.default_state_dir(sys.platform, os.environ, home),
                 config.default_coordination_dir(sys.platform, home),
                 config.default_coordination_dir(sys.platform, config.account_home())):
        try:
            st = os.lstat(path)
            result[str(path)] = (st.st_ino, st.st_mtime_ns)
        except FileNotFoundError:
            result[str(path)] = None
    return result


class LifecycleCase(TempTreeCase):
    """Fixture with two skills, two agents, sentinels and helpers to run the CLI."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._real_before = _real_defaults()

    @classmethod
    def tearDownClass(cls) -> None:
        if _real_defaults() != cls._real_before:
            raise AssertionError("a lifecycle test changed the real default state or coordination directory")

    def setUp(self) -> None:
        super().setUp()
        self.coord = self.base / "coord"
        self.barriers = self.base / "barriers"
        self.barriers.mkdir()
        alpha = self.make_skill("alpha", "alpha body\n")
        self.write(alpha / "scripts" / "run.sh", "#!/bin/sh\necho alpha\n")
        os.chmod(alpha / "scripts" / "run.sh", 0o755)
        (alpha / "references" / "empty").mkdir(parents=True)
        self.write(alpha / "notes.txt", "crlf\r\nline\r\n")
        self.make_skill("beta")
        self.make_agent("helper")
        self.make_agent("other")
        self.write_json(self.repo / "third-party" / "manifest.json", {"skills": [], "plugins": {}, "marketplaces": {}})
        self.claude.mkdir()
        self.write(self.claude / "settings.json", '{"model": "claude-sonnet-5-5"}\n')
        self.write(self.home / ".gitconfig", "[user]\n\tname = sentinel\n")
        self.write(self.base / "outside" / "sentinel.txt", "do not touch\n")
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=30)
            for stream in (child.stdout, child.stderr):
                if stream:
                    stream.close()
        super().tearDown()

    # --- environment and commands -----------------------------------------------------

    def env(self, **extra: str) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k not in SCRUBBED}
        env.update(HOME=str(self.home), USERPROFILE=str(self.home), PYTHONDONTWRITEBYTECODE="1",
                   **{config.COORD_DIR_ENV: str(self.coord), "PERSONAL_AI_SETTINGS_TEST_BARRIER": str(self.barriers)})
        env.update(extra)
        return env

    def options(self, repo: Path | None = None, claude: Path | None = None, state: Path | None = None,
                agents: Path | None = None) -> list[str]:
        return ["--repo", str(repo or self.repo), "--claude-dir", str(claude or self.claude),
                "--agents-dir", str(agents or self.agents), "--state-dir", str(state or self.state)]

    def cli(self, *args: str, options: list[str] | None = None, env: dict | None = None,
            timeout: float = 60) -> subprocess.CompletedProcess:
        command = [sys.executable, str(MANAGE), *args, *(self.options() if options is None else options)]
        return subprocess.run(command, capture_output=True, text=True, env=env or self.env(), timeout=timeout)

    def start(self, *args: str, options: list[str] | None = None) -> subprocess.Popen:
        command = [sys.executable, str(MANAGE), *args, *(self.options() if options is None else options)]
        child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env())
        self.children.append(child)
        return child

    def install(self, kind: str, name: str, mode: str, *, apply: bool = True, **kw) -> subprocess.CompletedProcess:
        return self.cli("install", kind, name, "--mode", mode, *(["--apply"] if apply else []), **kw)

    def recover(self, *, apply: bool = True, **kw) -> subprocess.CompletedProcess:
        return self.cli("recover", *(["--apply"] if apply else []), **kw)

    # --- barriers -----------------------------------------------------------------------

    def arm(self, point: str) -> None:
        (self.barriers / f"arm-{point}").touch()

    def wait_reached(self, point: str, child: subprocess.Popen, timeout: float = 60) -> None:
        deadline = time.monotonic() + timeout
        while not (self.barriers / f"reached-{point}").exists():
            if child.poll() is not None:
                out, err = child.communicate()
                self.fail(f"child exited {child.returncode} before reaching {point}:\n{out}\n{err}")
            if time.monotonic() > deadline:
                self.fail(f"child did not reach {point}")
            time.sleep(0.01)

    def release(self, point: str) -> None:
        (self.barriers / f"go-{point}").touch()

    def kill_at(self, point: str, *args: str) -> None:
        """Start a CLI process, wait for it to reach `point`, then terminate it abruptly."""
        self.arm(point)
        child = self.start(*args)
        self.wait_reached(point, child)
        if hasattr(signal, "SIGKILL"):
            os.kill(child.pid, signal.SIGKILL)
        else:
            child.kill()
        child.wait(timeout=30)
        (self.barriers / f"arm-{point}").unlink()
        (self.barriers / f"reached-{point}").unlink()

    def finish(self, child: subprocess.Popen) -> tuple[int, str]:
        out, err = child.communicate(timeout=60)
        return child.returncode, out + err

    # --- inspection ---------------------------------------------------------------------

    def state_doc(self) -> dict | None:
        files = list((self.state / "profiles").glob("*/state.json")) if (self.state / "profiles").exists() else []
        if not files:
            return None
        self.assertEqual(len(files), 1, files)
        return json.loads(files[0].read_text(encoding="utf-8"))

    def receipts(self) -> dict:
        doc = self.state_doc()
        return doc["receipts"] if doc else {}

    def staging_entries(self) -> list[str]:
        root = self.state / "profiles"
        if not root.exists():
            return []
        return sorted(p.name for p in root.glob("*/staging/*"))

    def sentinels(self) -> dict:
        return {"settings": (self.claude / "settings.json").read_bytes(),
                "gitconfig": (self.home / ".gitconfig").read_bytes(),
                "outside": inventory(self.base / "outside"),
                "repo": inventory(self.repo)}

    def assert_ok(self, result: subprocess.CompletedProcess, code: int = 0) -> None:
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    def require_posix_writes(self) -> None:
        if not POSIX_WRITES:
            self.skipTest(f"lifecycle writes unavailable here: {fsops.write_support_problem()}")


def skip_unless_posix_writes(cls):
    return unittest.skipUnless(POSIX_WRITES, f"lifecycle writes unavailable: {fsops.write_support_problem()}")(cls)
