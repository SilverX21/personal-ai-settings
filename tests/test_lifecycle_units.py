"""Lifecycle building blocks: recovery decisions, state validation, strict inventory, locks and guards."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import manage
from aisettings import config, coord, fsops, inventory, lifecycle, state
from aisettings.config import COORD_DIR_ENV as COORD, Paths, resolve_paths
from tests.lifecycle_support import LifecycleCase, skip_unless_posix_writes
from tests.support import REPO_ROOT, TempTreeCase
from tests.support import inventory as tree_inventory

OP = "0" * 32
FP = "sha256:" + "a" * 64


class DecideTest(unittest.TestCase):
    def test_every_row(self) -> None:
        O = lifecycle.Observation
        rows = [
            ("staging", O("-", "-"), "discard"),
            ("committed", O("-", "-"), "finish"),
            ("intent", O("ours", "absent"), "discard"),
            ("intent", O("ours", "foreign"), "discard"),
            ("intent", O("absent", "ours"), "unpublish"),
            ("intent", O("absent", "absent"), "discard"),
            ("intent", O("absent", "foreign"), "blocked"),
            ("intent", O("absent", "modified"), "blocked"),
            ("intent", O("absent", "parent-changed"), "blocked"),
            ("intent", O("partial", "absent"), "blocked"),
            ("intent", O("foreign", "absent"), "blocked"),
            ("intent", O("unknown", "unknown"), "blocked"),
            ("rolling-back", O("ours", "absent"), "discard"),
            ("rolling-back", O("partial", "absent"), "blocked"),
            ("removing", O("ours", "absent"), "discard"),
            ("removing", O("partial", "absent"), "discard"),
            ("removing", O("absent", "absent"), "discard"),
            ("removing", O("absent", "ours"), "discard"),
            ("removing", O("foreign", "absent"), "blocked"),
            ("removing", O("unknown", "unknown"), "blocked"),
            ("rolling-back", O("absent", "absent"), "discard"),
            ("rolling-back", O("absent", "ours"), "unpublish"),
            ("rolling-back", O("foreign", "absent"), "blocked"),
            ("rolling-back", O("absent", "modified"), "blocked"),
        ]
        for phase, obs, action in rows:
            with self.subTest(phase=phase, obs=obs):
                self.assertEqual(lifecycle.decide(phase, obs)[0], action)


def receipt(**changes) -> dict:
    base = {"profile": {"key": "f" * 32, "root": "/c"}, "kind": "skill", "id": "alpha", "destination": "skills/alpha", "mode": "copy",
            "object": {"type": "dir", "dev": 1, "ino": 2}, "fingerprint": FP, "link_target": None,
            "source_fingerprint": FP, "provenance": {"operation": OP, "action": "install", "repo": "/r",
                                                    "source": "skills/alpha", "committed_at": "t"}}
    base.update(changes)
    return base


def document(receipts=None, pending=None, **changes) -> bytes:
    body = {"schema": state.SCHEMA, "version": 1, "profile": "f" * 32,
            "receipts": {"skill:alpha": receipt()} if receipts is None else receipts, "pending": pending}
    body.update(changes)
    return json.dumps(body).encode()


class StateValidationTest(unittest.TestCase):
    def test_valid_document(self) -> None:
        doc = state.parse(document(), "f" * 32)
        self.assertIn("skill:alpha", doc.receipts)

    def test_fail_closed_rows(self) -> None:
        pending = {"operation": OP, "action": "install", "phase": "staging", "kind": "skill", "id": "alpha",
                   "destination": "skills/alpha", "mode": "copy", "object": None, "fingerprint": FP,
                   "link_target": None, "source_fingerprint": FP, "parent": None, "source": "skills/alpha",
                   "started_at": "t"}
        bad = {
            "other profile": document(profile="e" * 32),
            "schema": document(schema="x"),
            "version": document(version=2),
            "bool version": document(version=True),
            "receipt key mismatch": document({"skill:beta": receipt()}),
            "receipt from another profile": document({"skill:alpha": receipt(profile={"key": "e" * 32,
                                                                                       "root": "/c"})}),
            "receipt without profile": document({"skill:alpha": {k: v for k, v in receipt().items()
                                                                 if k != "profile"}}),
            "receipt profile not an object": document({"skill:alpha": receipt(profile="f" * 32)}),
            "receipt profile key malformed": document({"skill:alpha": receipt(profile={"key": "x", "root": "/c"})}),
            "receipt profile empty root": document({"skill:alpha": receipt(profile={"key": "f" * 32, "root": ""})}),
            "receipt profile extra field": document({"skill:alpha": receipt(profile={"key": "f" * 32, "root": "/c",
                                                                                       "x": 1})}),
            "traversal destination": document({"skill:alpha": receipt(destination="skills/../../x")}),
            "unsafe id": document({"skill:../x": receipt(id="../x", destination="skills/../x")}),
            "nfd id": document({"skill:é": receipt(id="é", destination="skills/é")}),
            "object type vs mode": document({"skill:alpha": receipt(mode="symlink", link_target="/x",
                                                                     fingerprint=None)}),
            "copy without fingerprint": document({"skill:alpha": receipt(fingerprint=None)}),
            "negative inode": document({"skill:alpha": receipt(object={"type": "dir", "dev": 1, "ino": -1})}),
            "unknown phase": document(pending={**pending, "phase": "maybe"}),
            "staging with identity": document(pending={**pending, "object": {"type": "dir", "dev": 1, "ino": 2}}),
            "intent without parent": document(pending={**pending, "phase": "intent",
                                                       "object": {"type": "dir", "dev": 1, "ino": 2}}),
            "operation id": document(pending={**pending, "operation": "../x"}),
            "not an object": b"[]",
            "invalid utf-8": b"\xff",
        }
        for label, raw in bad.items():
            with self.subTest(label):
                with self.assertRaises(state.StateError):
                    state.parse(raw, "f" * 32)

    def test_names(self) -> None:
        self.assertIsNone(state.name_problem("skill", "aws-master"))
        self.assertIsNone(state.name_problem("agent", "plan-code.md"))
        for kind, name in (("skill", ".."), ("skill", "a/b"), ("skill", "a\\b"), ("skill", ".hidden"),
                           ("skill", "trailing."), ("skill", "é"), ("skill", "ç"), ("agent", "x"),
                           ("other", "x")):
            with self.subTest(name=name):
                self.assertIsNotNone(state.name_problem(kind, name))
        self.assertTrue(state.alias_of("Alpha", "alpha"))
        self.assertTrue(state.alias_of("é", "é"))
        self.assertFalse(state.alias_of("alpha", "alpha"))


class StrictInventoryTest(TempTreeCase):
    def make(self) -> os.PathLike:
        skill = self.make_skill("alpha")
        (skill / "empty").mkdir()
        self.write(skill / ".DS_Store", "finder\n")
        return skill

    def test_complete_and_sensitive_to_every_change(self) -> None:
        skill = self.make()
        first = inventory.inventory_path(skill)
        self.assertIn((".DS_Store", "file"), [e[:2] for e in first.entries])
        self.assertIn(("empty", "dir"), first.entries)
        self.assertEqual(first, inventory.inventory_path(skill))
        changes = [lambda: self.write(skill / "SKILL.md", (skill / "SKILL.md").read_text().replace("\n", "\r\n")),
                   lambda: (skill / "empty" / "nested").mkdir(),
                   lambda: (skill / ".DS_Store").unlink()]
        if fsops.POSIX:
            changes.append(lambda: os.chmod(skill / "SKILL.md", 0o755))
        seen = {first.fingerprint}
        for change in changes:
            change()
            fp = inventory.inventory_path(skill).fingerprint
            self.assertNotIn(fp, seen)
            seen.add(fp)

    def test_refuses_what_it_cannot_vouch_for(self) -> None:
        skill = self.make()
        self.require_symlinks()
        os.symlink("SKILL.md", skill / "link.md")
        with self.assertRaisesRegex(inventory.InventoryError, "symbolic link"):
            inventory.inventory_path(skill)
        os.unlink(skill / "link.md")
        os.link(skill / "SKILL.md", self.base / "hard")
        with self.assertRaisesRegex(inventory.InventoryError, "hard-linked"):
            inventory.inventory_path(skill)
        os.unlink(self.base / "hard")
        inventory.inventory_path(skill)

    def test_a_write_during_hashing_is_refused(self) -> None:
        skill = self.make()
        target = skill / "SKILL.md"
        original = target.read_bytes()

        def append() -> None:
            with open(target, "ab") as f:
                f.write(b"appended mid-read\n")

        def same_size() -> None:
            st = os.stat(target)
            target.write_bytes(original.upper())
            os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))

        def chmod_only() -> None:
            os.chmod(target, 0o755)

        cases = {"grows": append, "same size, new mtime": same_size}
        if fsops.POSIX:
            cases["mode change (ctime)"] = chmod_only
        real_read = os.read
        for label, change in cases.items():
            with self.subTest(label):
                target.write_bytes(original)
                os.chmod(target, 0o644)
                fired = []

                def read_then_change(fd, n):
                    chunk = real_read(fd, n)
                    if chunk and not fired and os.fstat(fd).st_ino == os.stat(target).st_ino:
                        fired.append(True)
                        change()
                    return chunk

                with mock.patch.object(inventory.os, "read", side_effect=read_then_change):
                    with self.assertRaisesRegex(inventory.InventoryError, "changed while it was being read"):
                        inventory.inventory_path(skill)
                self.assertEqual(fired, [True])
        target.write_bytes(original)
        inventory.inventory_path(skill)

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_junction_is_refused_on_windows(self) -> None:
        skill = self.make()
        target = self.base / "junction-target"
        target.mkdir()
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(skill / "junction"), str(target)],
                              capture_output=True, text=True)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        with self.assertRaisesRegex(inventory.InventoryError, "reparse point|symbolic link"):
            inventory.inventory_path(skill)

    @unittest.skipUnless(os.name == "nt", "Windows hard-link detection")
    def test_hard_link_count_is_reported_on_windows(self) -> None:
        skill = self.make()
        os.link(skill / "SKILL.md", self.base / "hard")
        self.assertGreater(os.lstat(skill / "SKILL.md").st_nlink, 1, "st_nlink not populated on this Windows build")
        with self.assertRaisesRegex(inventory.InventoryError, "hard-linked"):
            inventory.inventory_path(skill)


@skip_unless_posix_writes
class ExclusiveRenameTest(TempTreeCase):
    def test_refuses_every_occupied_name_and_moves_into_a_vacant_one(self) -> None:
        self.require_symlinks()
        with fsops.Dir.open_trusted(self.base) as work:
            work.mkdir("src")
            work.mkdir("empty-dir")
            self.write(self.base / "file", "x")
            work.symlink("missing", "dangling", True)
            for occupied in ("empty-dir", "file", "dangling"):
                with self.subTest(occupied):
                    with self.assertRaises(FileExistsError):
                        fsops.exclusive_rename(work, "src", work, occupied)
            fsops.exclusive_rename(work, "src", work, "vacant")
            self.assertTrue((self.base / "vacant").is_dir())
            fsops.probe_exclusive_rename(work)
            self.assertFalse(os.path.lexists(self.base / ".probe"))

    def test_unsafe_component_names_are_rejected(self) -> None:
        with fsops.Dir.open_trusted(self.base) as work:
            for name in ("..", "a/b", "", "."):
                with self.assertRaises(ValueError):
                    work.lstat(name)

    def test_open_child_refuses_a_link(self) -> None:
        self.require_symlinks()
        (self.base / "real").mkdir()
        self.dir_link(self.base / "real", self.base / "link")
        with fsops.Dir.open_trusted(self.base) as work:
            with self.assertRaises(OSError):
                work.open_child("link")


class WriteGateTest(unittest.TestCase):
    @unittest.skipUnless(fsops.POSIX, "the POSIX capability checks must pass first")
    def test_unvalidated_platforms_stay_disabled_unless_the_suite_is_validating(self) -> None:
        env = {k: v for k, v in os.environ.items() if k != fsops.VALIDATION_ENV}
        with mock.patch.object(fsops, "_exclusive_rename_function", return_value=object()):
            with mock.patch.dict(os.environ, env, clear=True):
                self.assertIn("not validated on freebsd14", fsops.write_support_problem("freebsd14"))
                self.assertIsNone(fsops.write_support_problem("darwin"))
                self.assertIsNone(fsops.write_support_problem("linux"))
            for value in ("0", "yes", ""):
                with self.subTest(value=value), mock.patch.dict(os.environ, {**env, fsops.VALIDATION_ENV: value},
                                                                 clear=True):
                    self.assertIn("not validated", fsops.write_support_problem("freebsd14"))
            with mock.patch.dict(os.environ, {**env, fsops.VALIDATION_ENV: "1"}, clear=True):
                self.assertIsNone(fsops.write_support_problem("freebsd14"))
        self.assertIn("not implemented on Windows", fsops.write_support_problem("win32"))


class WindowsGuardTest(TempTreeCase):
    @unittest.skipUnless(os.name == "nt", "the directory-handle guard is Windows-only")
    def test_guard_blocks_rename_and_junction_substitution(self) -> None:
        guarded = self.base / "skills"
        guarded.mkdir()
        elsewhere = self.base / "elsewhere"
        elsewhere.mkdir()
        with fsops.windows_dir_guard(guarded):
            with self.assertRaises(OSError):
                os.rename(guarded, self.base / "moved")
            with self.assertRaises(OSError):
                os.rmdir(guarded)
        os.rename(guarded, self.base / "moved")  # released: the same rename now works
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(guarded), str(elsewhere)],
                              capture_output=True, text=True)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        with self.assertRaises(fsops.SubstitutionError):
            with fsops.windows_dir_guard(guarded):
                pass

    @unittest.skipUnless(os.name == "nt", "Windows exclusive rename")
    def test_os_rename_refuses_occupied_names_on_windows(self) -> None:
        (self.base / "src").mkdir()
        (self.base / "empty").mkdir()
        self.write(self.base / "file", "x")
        for occupied in ("empty", "file"):
            with self.assertRaises(FileExistsError):
                os.rename(self.base / "src", self.base / occupied)


class CoordinationTest(LifecycleCase):
    def paths(self, claude=None, state=None):
        return resolve_paths(str(self.repo), str(claude or self.claude), str(self.agents), str(state or self.state),
                             environ={"PERSONAL_AI_SETTINGS_COORD_DIR": str(self.coord)}, platform=sys.platform,
                             home=self.home)

    def test_paths_require_an_absolute_coordination_directory(self) -> None:
        self.assertTrue(self.paths().coordination.is_absolute())
        fields = {f: getattr(self.paths(), f) for f in ("repo", "claude", "agents", "state")}
        with self.assertRaises(TypeError):
            Paths(**fields)  # no silent default
        for bad in (Path(), Path("relative/coord")):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    Paths(**fields, coordination=bad)

    @unittest.skipUnless(os.name == "posix", "the password database is POSIX-only")
    def test_unknown_account_home_blocks_writes_but_not_reporting(self) -> None:
        import pwd

        entry = pwd.getpwuid(os.getuid())
        broken = {"no passwd entry": mock.patch("pwd.getpwuid", side_effect=KeyError(os.getuid())),
                  "empty home": mock.patch("pwd.getpwuid", return_value=SimpleNamespace(pw_dir="")),
                  "relative home": mock.patch("pwd.getpwuid", return_value=SimpleNamespace(pw_dir="home/me"))}
        env = {k: v for k, v in self.env().items() if k != COORD}
        fixture = ["--repo", str(self.repo), "--claude-dir", str(self.claude), "--agents-dir", str(self.agents),
                   "--state-dir", str(self.state)]

        def run(*args: str) -> tuple[int, str]:
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                return manage.main([*args, *fixture]), out.getvalue()

        with mock.patch.dict(os.environ, {**env, COORD: str(self.coord)}, clear=True):
            doctor_code, _ = run("doctor")
        writes_enabled = fsops.write_support_problem() is None

        for label, patch in broken.items():
            with self.subTest(label), patch, mock.patch.dict(os.environ, env, clear=True):
                with self.assertRaises(config.AccountHomeError):
                    config.account_home()
                paths = resolve_paths(str(self.repo), environ={"HOME": str(self.home)}, platform="linux",
                                      home=self.home)
                self.assertIsNone(paths.coordination, "never replaced by $HOME")
                self.assertIn("coordination directory unknown", config.coordination_dir_problem(paths))
                override = resolve_paths(str(self.repo), environ={COORD: str(self.base / "c")}, platform="linux",
                                         home=self.home)
                self.assertEqual(override.coordination, self.base / "c")
                before = tree_inventory(self.base)
                code, out = run("status")
                self.assertNotEqual(code, 2, out)
                self.assertIn("coordination directory unknown", out)
                self.assertIn("First-party skills", out)
                code, out = run("doctor")
                self.assertEqual(code, doctor_code, "an unknown coordination directory warns, never fails doctor")
                self.assertIn("coordination directory", out)
                self.assertIn("lifecycle writes are blocked", out)
                for args in (("install", "skill", "alpha", "--mode", "copy"),
                             ("install", "skill", "alpha", "--mode", "copy", "--apply"),
                             ("recover", "--apply"), ("rebind", "--apply")):
                    code, out = run(*args)
                    self.assertEqual(code, 1, f"{args}: {out}")
                    if writes_enabled or "--apply" not in args:
                        self.assertIn("coordination directory unknown", out)
                self.assertEqual(tree_inventory(self.base), before, "nothing was created")
        self.assertEqual(config.account_home(), Path(entry.pw_dir))

    def test_coordination_follows_the_account_home_not_home(self) -> None:
        paths = resolve_paths(str(self.repo), environ={"HOME": "/elsewhere"}, platform="linux",
                              home=Path("/elsewhere"), account_home_dir=Path("/account"))
        self.assertEqual(paths.coordination,
                         Path("/account").resolve() / ".local" / "state" / "personal-ai-settings" / "coordination")
        self.assertEqual(paths.state, Path("/elsewhere").resolve() / ".local" / "state" / "personal-ai-settings")

    @unittest.skipUnless(os.name == "posix", "the password database is POSIX-only")
    def test_a_different_home_variable_resolves_the_same_coordination_directory(self) -> None:
        code = "from aisettings.config import resolve_paths; print(resolve_paths().coordination)"
        env = {k: v for k, v in os.environ.items() if k != "PERSONAL_AI_SETTINGS_COORD_DIR"}
        seen = set()
        for home in (str(self.home), str(self.base / "elsewhere")):
            result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30,
                                    env={**env, "HOME": home, "PYTHONPATH": str(REPO_ROOT / "tools"),
                                         "PYTHONDONTWRITEBYTECODE": "1"})
            self.assertEqual(result.returncode, 0, result.stderr)
            seen.add(result.stdout.strip())
        self.assertEqual(len(seen), 1, seen)
        self.assertNotIn(str(self.base), seen.pop())

    @unittest.skipUnless(os.name == "posix", "the root lock is POSIX-only (Windows writes are disabled)")
    def test_root_lock_is_shared_across_coordination_directories(self) -> None:
        code = ("import sys, time; from pathlib import Path; from aisettings import coord\n"
                "l = coord.RootLock(coord.profile_for(Path(sys.argv[1]))); l.acquire(); print('held', flush=True); "
                "time.sleep(60)")
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "tools"), "PYTHONDONTWRITEBYTECODE": "1"}
        holder = subprocess.Popen([sys.executable, "-c", code, str(self.claude)], stdout=subprocess.PIPE,
                                  text=True, env=env)
        self.children.append(holder)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        before = tree_inventory(self.claude)
        with self.assertRaisesRegex(coord.LockBusy, "configuration root"):
            coord.RootLock(coord.profile_for(self.claude)).acquire()
        holder.kill()
        holder.wait(timeout=30)
        lock = coord.RootLock(coord.profile_for(self.claude))
        lock.acquire()
        lock.release()
        self.assertEqual(tree_inventory(self.claude), before, "the root lock writes nothing into the root")

    def test_aliases_share_one_profile(self) -> None:
        self.require_symlinks()
        alias = self.base / "alias"
        self.dir_link(self.claude, alias)
        self.assertEqual(coord.profile_for(self.claude), coord.profile_for(alias))
        self.assertIsNone(coord.profile_for(self.base / "missing"))

    def test_reading_a_binding_creates_nothing(self) -> None:
        before = tree_inventory(self.base)
        profile = coord.profile_for(self.claude)
        self.assertEqual(coord.bound_state_dir(self.paths(), profile), (self.paths().state, None))
        self.assertEqual(tree_inventory(self.base), before)

    @skip_unless_posix_writes
    def test_binding_pins_the_state_directory(self) -> None:
        profile = coord.profile_for(self.claude)
        coord.prepare_coordination_dir(self.paths())
        coord.ensure_binding(self.paths(), profile)
        other = self.paths(state=self.base / "other")
        with self.assertRaisesRegex(coord.CoordinationError, "manage.py rebind"):
            coord.ensure_binding(other, profile)
        bound, mismatch = coord.bound_state_dir(other, profile)
        self.assertEqual(coord.real(bound), coord.real(self.state))
        self.assertIn("bound to state directory", mismatch)
        coord.binding_path(self.paths(), profile).write_text("{")
        with self.assertRaises(coord.CoordinationError):
            coord.read_binding(self.paths(), profile)

    def test_kernel_lock_is_exclusive_across_processes_and_released_on_exit(self) -> None:
        self.coord.mkdir()
        lock = self.coord / "p.lock"
        code = ("import sys, time; from pathlib import Path; from aisettings import coord\n"
                "l = coord.ProfileLock(Path(sys.argv[1])); l.acquire(); print('held', flush=True); time.sleep(60)")
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT / "tools"), "PYTHONDONTWRITEBYTECODE": "1"}
        holder = subprocess.Popen([sys.executable, "-c", code, str(lock)], stdout=subprocess.PIPE, text=True, env=env)
        self.children.append(holder)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        with self.assertRaises(coord.LockBusy):
            coord.ProfileLock(lock).acquire()
        holder.kill()
        holder.wait(timeout=30)
        # Windows releases a terminated process's locks shortly after exit, not instantly.
        deadline = time.monotonic() + 5
        while True:
            try:
                with coord.ProfileLock(lock):
                    break
            except coord.LockBusy:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.05)
        self.assertTrue(lock.exists())


class ReadOnlyCommandsTest(LifecycleCase):
    """status, doctor, validate and previews change nothing, with absent, present and pending state."""

    def snapshot(self):
        return tree_inventory(self.base)

    def run_read_only(self) -> None:
        before = self.snapshot()
        self.cli("status")
        self.cli("doctor")
        self.cli("validate", options=["--repo", str(self.repo)])
        self.install("skill", "beta", "copy", apply=False)
        self.install("agent", "helper.md", "symlink", apply=False)
        self.recover(apply=False)
        self.cli("rebind", options=self.options(state=self.base / "elsewhere"))
        self.assertEqual(self.snapshot(), before)

    def test_absent_state(self) -> None:
        self.run_read_only()
        self.assertFalse(self.coord.exists())
        self.assertFalse(self.state.exists())

    @skip_unless_posix_writes
    def test_present_and_pending_state(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        self.run_read_only()
        self.kill_at("intent", "install", "agent", "other.md", "--mode", "copy", "--apply")
        self.run_read_only()

    def test_preview_of_missing_root_creates_nothing(self) -> None:
        shutil.rmtree(self.claude)
        self.run_read_only()


if __name__ == "__main__":
    unittest.main()
