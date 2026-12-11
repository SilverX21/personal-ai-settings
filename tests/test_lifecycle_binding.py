"""Profile binding: created only by an apply that will write, and moved only by an explicit rebind."""

from __future__ import annotations

import json
import os
import unittest
from types import SimpleNamespace
from unittest import mock

from aisettings import lifecycle
from aisettings.config import resolve_paths
from tests.lifecycle_support import LifecycleCase, skip_unless_posix_writes
from tests.support import inventory

INSTALL_ALPHA = ("install", "skill", "alpha", "--mode", "copy", "--apply")


@skip_unless_posix_writes
class LateBindingTest(LifecycleCase):
    def bindings(self) -> list:
        return sorted(self.coord.glob("*.json")) if self.coord.exists() else []

    def test_blocked_first_apply_binds_nothing(self) -> None:
        (self.claude / "skills" / "alpha").mkdir(parents=True)  # unmanaged occupant
        result = self.install("skill", "alpha", "copy")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(self.bindings(), [])
        self.assertFalse(self.state.exists())
        other = self.base / "other-state"
        self.assert_ok(self.install("skill", "beta", "copy", options=self.options(state=other)))
        binding = json.loads(self.bindings()[0].read_text(encoding="utf-8"))
        self.assertEqual(binding["state_dir"], os.path.realpath(other))

    def test_state_on_another_filesystem_is_refused_before_binding(self) -> None:
        with mock.patch.object(lifecycle, "filesystem_problem", return_value="state directory is not on the "
                               "same filesystem"), mock.patch.dict(os.environ, self.env(), clear=True):
            paths = resolve_paths(*map(str, (self.repo, self.claude, self.agents, self.state)))
            outcome = lifecycle.apply_install(paths, lifecycle.discover(paths, "skill", "alpha"), "copy")
        self.assertEqual(outcome.code, 1, outcome.text())
        self.assertIn("same filesystem", outcome.text())
        self.assertEqual(self.bindings(), [])
        self.assertFalse(self.state.exists())
        self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))


    def test_preview_reports_a_state_on_another_filesystem(self) -> None:
        with mock.patch.object(lifecycle, "filesystem_problem", return_value="state directory is not on the "
                               "same filesystem"), mock.patch.dict(os.environ, self.env(), clear=True):
            paths = resolve_paths(*map(str, (self.repo, self.claude, self.agents, self.state)))
            outcome = lifecycle.preview_install(paths, lifecycle.discover(paths, "skill", "alpha"), "copy")
        self.assertEqual(outcome.code, 1, outcome.text())
        self.assertIn("same filesystem", outcome.text())
        self.assertNotIn("ready", outcome.text())

    def test_write_and_read_agree_on_where_state_may_live(self) -> None:
        """A layout accepted when the binding is written is accepted when it is read, and the reverse."""
        outer = self.base / "outer"
        nested = {"claude": outer / "claude", "agents": outer / "agents"}
        for d in nested.values():
            (d / "skills").mkdir(parents=True)
        contains = self.options(claude=nested["claude"], state=outer)
        contains[contains.index("--agents-dir") + 1] = str(nested["agents"])
        for apply in (False, True):
            result = self.install("skill", "alpha", "copy", apply=apply, options=contains)
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("overlaps provider-owned directory", result.stdout)
        self.assertEqual(self.bindings(), [])
        self.assertFalse(os.path.lexists(nested["claude"] / "skills" / "alpha"))
        self.require_symlinks()
        alias = self.base / "state-alias"
        self.dir_link(self.base, alias)
        aliased = self.options(state=alias / "aliased-state")
        self.assert_ok(self.install("skill", "alpha", "copy", options=aliased))
        status = self.cli("status", options=aliased).stdout
        self.assertIn("managed copy (copy intact)", status)
        self.assertNotIn("cannot be trusted", status)

    def test_aliased_native_directory_matches_the_binding(self) -> None:
        self.require_symlinks()
        self.agents.mkdir(exist_ok=True)
        self.assert_ok(self.install("skill", "alpha", "copy"))
        alias = self.base / "agents-alias"
        self.dir_link(self.agents, alias)
        spelled = self.options()
        spelled[spelled.index("--agents-dir") + 1] = str(alias)
        result = self.install("skill", "beta", "copy", options=spelled)
        self.assert_ok(result)
        self.assertNotIn("bound to native directory", result.stdout)


class FilesystemProblemTest(LifecycleCase):
    def test_compares_the_nearest_existing_state_ancestor_with_the_install_directory(self) -> None:
        paths = resolve_paths(*map(str, (self.repo, self.claude, self.agents, self.base / "new" / "state")),
                              environ={}, home=self.home)
        self.assertIsNone(lifecycle.filesystem_problem(paths, "skills"))
        real_stat = os.stat

        def other_device(path, *args, **kwargs):
            st = real_stat(path, *args, **kwargs)
            if os.fspath(path) == os.fspath(self.base):
                return SimpleNamespace(st_dev=st.st_dev + 1, st_ino=st.st_ino)
            return st

        with mock.patch.object(lifecycle.os, "stat", other_device):
            problem = lifecycle.filesystem_problem(paths, "skills")
        self.assertIn("not on the same filesystem", problem)


@skip_unless_posix_writes
class TamperedBindingTest(LifecycleCase):
    """The binding's directories are data: an untrusted value blocks, it is never read or written."""

    def cases(self) -> dict:
        claude, agents = str(self.claude), str(self.agents)
        return {
            "relative state_dir": {"state_dir": "relative/state"},
            "state_dir with ..": {"state_dir": str(self.state) + "/../state"},
            "state_dir inside the config root": {"state_dir": claude + "/pais-state"},
            "state_dir is the config root": {"state_dir": claude},
            "state_dir contains the config root": {"state_dir": str(self.claude.parent)},
            "state_dir inside the native dir": {"state_dir": agents + "/pais-state"},
            "relative native_dir": {"native_dir": "agents"},
            "native_dir inside the config root": {"native_dir": claude + "/agents"},
        }

    def test_untrusted_bound_paths_block_every_command(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        files = sorted(self.coord.glob("*.json"))
        self.assertEqual(len(files), 1)
        binding_file, good = files[0], json.loads(files[0].read_text(encoding="utf-8"))
        for label, change in self.cases().items():
            with self.subTest(label):
                raw = json.dumps({**good, **change}).encode()
                binding_file.write_bytes(raw)
                before = inventory(self.base)
                status = self.cli("status")
                self.assertIn("cannot be trusted", status.stdout)
                self.assertNotIn("1 managed component", status.stdout)
                for args in (("install", "skill", "beta", "--mode", "copy"), ("recover",), ("rebind",)):
                    for apply in (False, True):
                        result = self.cli(*args, *(["--apply"] if apply else []))
                        self.assertEqual(result.returncode, 1, f"{args} apply={apply}: {result.stdout}")
                        self.assertIn("cannot be trusted", result.stdout)
                self.assertEqual(inventory(self.base), before, "nothing was created, moved or rewritten")
                self.assertEqual(binding_file.read_bytes(), raw)
        binding_file.write_text(json.dumps(good), encoding="utf-8")
        self.assertIn("managed copy (copy intact)", self.cli("status").stdout)


@skip_unless_posix_writes
class RebindTest(LifecycleCase):
    def other(self):
        return self.options(state=self.base / "other-state")

    def binding(self) -> dict:
        files = sorted(self.coord.glob("*.json"))
        self.assertEqual(len(files), 1)
        return json.loads(files[0].read_text(encoding="utf-8"))

    def bind_without_receipts(self) -> None:
        """A bound profile whose state holds nothing: an interrupted install, then recovered."""
        self.kill_at("staging", *INSTALL_ALPHA)
        self.assert_ok(self.recover())
        doc = self.state_doc()
        self.assertEqual((doc["receipts"], doc["pending"]), ({}, None))

    def test_unbound_profile_has_nothing_to_rebind(self) -> None:
        before = inventory(self.base)
        for apply in (False, True):
            result = self.cli("rebind", *(["--apply"] if apply else []), options=self.other())
            self.assert_ok(result)
            self.assertIn("not bound yet", result.stdout)
        self.assertFalse(any(self.coord.glob("*.json")) if self.coord.exists() else False)
        self.assertEqual({k: v for k, v in inventory(self.base).items() if not k.startswith("coord")},
                         {k: v for k, v in before.items() if not k.startswith("coord")})

    def test_rebind_moves_an_empty_binding_after_preview(self) -> None:
        self.bind_without_receipts()
        blocked = self.install("skill", "beta", "copy", options=self.other())
        self.assertEqual(blocked.returncode, 1, blocked.stdout)
        self.assertIn("manage.py rebind", blocked.stdout)
        before = inventory(self.base)
        preview = self.cli("rebind", options=self.other())
        self.assert_ok(preview)
        self.assertIn("preview only", preview.stdout)
        self.assertEqual(inventory(self.base), before)
        self.assert_ok(self.cli("rebind", "--apply", options=self.other()))
        self.assertEqual(self.binding()["state_dir"], os.path.realpath(self.base / "other-state"))
        self.assertTrue(self.state.exists(), "the old state directory is left as it is")
        self.assertIn("nothing to do", self.cli("rebind", "--apply", options=self.other()).stdout)
        self.assert_ok(self.install("skill", "beta", "copy", options=self.other()))
        old = self.install("skill", "alpha", "copy")
        self.assertEqual(old.returncode, 1, old.stdout)
        self.assertIn("bound to state directory", old.stdout)

    def test_rebind_refuses_while_receipts_or_pending_work_exist(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        self.kill_at("intent", "install", "agent", "helper.md", "--mode", "copy", "--apply")
        cases = {"pending": "pending transaction", "receipts": "receipt(s)"}
        for label, phrase in cases.items():
            with self.subTest(label):
                if label == "receipts":
                    self.assert_ok(self.recover())
                binding = self.binding()
                for apply in (False, True):
                    result = self.cli("rebind", *(["--apply"] if apply else []), options=self.other())
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn(phrase, result.stdout)
                self.assertEqual(self.binding(), binding)
                self.assertFalse((self.base / "other-state").exists())

    def test_rebind_refuses_when_the_bound_state_is_unreadable(self) -> None:
        self.bind_without_receipts()
        next((self.state / "profiles").glob("*/state.json")).write_text("{", encoding="utf-8")
        binding = self.binding()
        result = self.cli("rebind", "--apply", options=self.other())
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("cannot be read", result.stdout)
        self.assertEqual(self.binding(), binding)

    def test_native_directory_alone_can_move_with_receipts_present(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        moved = self.options(agents=self.base / "other-agents")
        self.assertIn("bound to native directory", self.install("skill", "beta", "copy", options=moved).stdout)
        self.assert_ok(self.cli("rebind", "--apply", options=moved))
        self.assertEqual(self.binding()["native_dir"], os.path.realpath(self.base / "other-agents"))
        self.assertIn("managed copy (copy intact)", self.cli("status", options=moved).stdout)


if __name__ == "__main__":
    unittest.main()
