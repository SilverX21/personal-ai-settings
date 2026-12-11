"""Interrupted installs, recovery convergence and concurrent writers, with real processes and locks."""

from __future__ import annotations

import json
import os
import shutil
import unittest

from tests.lifecycle_support import LifecycleCase, skip_unless_posix_writes
from tests.support import inventory

INSTALL_ALPHA = ("install", "skill", "alpha", "--mode", "copy", "--apply")


@skip_unless_posix_writes
class InterruptedInstallTest(LifecycleCase):
    def assert_vacant_and_clean(self) -> None:
        self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))
        doc = self.state_doc()
        self.assertEqual(doc["receipts"], {})
        self.assertIsNone(doc["pending"])
        self.assertEqual(self.staging_entries(), [])

    def test_kill_at_each_install_point_then_recover(self) -> None:
        expectations = {"staging": "discard", "staged": "discard", "intent": "discard",
                        "published": "unpublish", "committed": "finish"}
        for point, action in expectations.items():
            for mode in ("copy", "symlink"):
                with self.subTest(point=point, mode=mode):
                    sentinels = self.sentinels()
                    self.kill_at(point, "install", "skill", "alpha", "--mode", mode, "--apply")
                    doc = self.state_doc()
                    self.assertIsNotNone(doc["pending"], point)
                    status = self.cli("status")
                    self.assertIn("pending transaction", status.stdout)
                    blocked = self.install("skill", "beta", "copy")
                    self.assertEqual(blocked.returncode, 1, blocked.stdout)
                    self.assertIn("run `recover` first", blocked.stdout)
                    before = inventory(self.base)
                    preview = self.recover(apply=False)
                    self.assert_ok(preview)
                    self.assertIn(f"plan         {action}", preview.stdout)
                    self.assertEqual(inventory(self.base), before)
                    self.assert_ok(self.recover())
                    if point == "committed":
                        self.assertTrue(os.path.lexists(self.claude / "skills" / "alpha"))
                        self.assertIn("skill:alpha", self.state_doc()["receipts"])
                        self.assertIsNone(self.state_doc()["pending"])
                        self.assertEqual(self.staging_entries(), [])
                        self.assertIn(f"managed {mode}", self.cli("status").stdout)
                        self.assertIn("nothing to do", self.install("skill", "alpha", mode).stdout)
                        self._reset()
                    else:
                        self.assert_vacant_and_clean()
                    self.assertEqual(self.sentinels(), sentinels)
                    self.assertIn("nothing pending", self.recover().stdout)

    def _reset(self) -> None:
        """Forget a committed install so the next subtest starts from a vacant slot."""
        target = self.claude / "skills" / "alpha"
        if target.is_symlink():
            target.unlink()
        else:
            shutil.rmtree(target)
        shutil.rmtree(self.state)

    def test_kill_during_recovery_converges(self) -> None:
        phases = {"rollback-intent": "rolling-back", "rollback-moved": "rolling-back", "removing": "removing"}
        for point, phase in phases.items():
            with self.subTest(point=point):
                self.kill_at("published", *INSTALL_ALPHA)
                self.kill_at(point, "recover", "--apply")
                self.assertEqual(self.state_doc()["pending"]["phase"], phase)
                self.assert_ok(self.recover())
                self.assert_vacant_and_clean()
                self.assert_ok(self.recover())  # repeating is harmless

    def test_foreign_object_at_destination_is_preserved(self) -> None:
        self.kill_at("published", *INSTALL_ALPHA)
        target = self.claude / "skills" / "alpha"
        shutil.rmtree(target)
        self.write(target / "foreign.md", "someone else's\n")
        before = inventory(target)
        result = self.recover()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("destination: foreign", result.stdout)
        self.assertIn("pending record kept", result.stdout)
        self.assertEqual(inventory(target), before)
        op = self.state_doc()["pending"]["operation"]
        self.assertIn(op, result.stdout)
        shutil.rmtree(target)  # the owner resolves the conflict
        self.assert_ok(self.recover())
        self.assert_vacant_and_clean()

    def test_preview_and_apply_agree_on_a_committed_phase_without_receipt(self) -> None:
        self.kill_at("committed", *INSTALL_ALPHA)
        state_file = next((self.state / "profiles").glob("*/state.json"))
        doc = json.loads(state_file.read_text(encoding="utf-8"))
        self.assertEqual(doc["pending"]["phase"], "committed")
        doc["receipts"] = {}
        state_file.write_text(json.dumps(doc), encoding="utf-8")
        before = inventory(self.base)
        preview = self.recover(apply=False)
        self.assertEqual(preview.returncode, 1, preview.stdout)
        self.assertIn("plan         blocked: committed transaction has no receipt", preview.stdout)
        self.assertEqual(inventory(self.base), before)
        applied = self.recover()
        self.assertEqual(applied.returncode, 1, applied.stdout)
        self.assertIn("plan         blocked: committed transaction has no receipt", applied.stdout)
        self.assertEqual(inventory(self.base), before)

    def test_renamed_install_directory_is_preserved_not_cleared(self) -> None:
        self.kill_at("published", *INSTALL_ALPHA)
        skills, moved = self.claude / "skills", self.claude / "skills.moved"
        os.rename(skills, moved)
        before = inventory(moved)
        result = self.recover()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("destination: parent-changed", result.stdout)
        self.assertEqual(inventory(moved), before)
        self.assertIsNotNone(self.state_doc()["pending"])
        os.rename(moved, skills)
        self.assert_ok(self.recover())
        self.assert_vacant_and_clean()

    def test_installed_object_edited_before_commit_is_preserved(self) -> None:
        self.kill_at("published", *INSTALL_ALPHA)
        target = self.claude / "skills" / "alpha"
        self.write(target / "SKILL.md", "edited after publication\n")
        before = inventory(target)
        result = self.recover()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("destination: modified", result.stdout)
        self.assertEqual(inventory(target), before)
        self.assertIsNotNone(self.state_doc()["pending"])

    def test_object_edited_before_the_rollback_move_stays_at_the_destination(self) -> None:
        self.kill_at("published", *INSTALL_ALPHA)
        target = self.claude / "skills" / "alpha"
        self.arm("rollback-intent")
        child = self.start("recover", "--apply")
        self.wait_reached("rollback-intent", child)
        self.write(target / "SKILL.md", "edited during recovery\n")
        before = inventory(target)
        self.release("rollback-intent")
        code, out = self.finish(child)
        self.assertEqual(code, 1, out)
        self.assertIn("left in place, pending record kept", out)
        self.assertEqual(inventory(target), before)
        self.assertEqual(list((self.state / "profiles").glob("*/staging/*/object")), [])
        self.assertEqual(self.state_doc()["pending"]["phase"], "rolling-back")
        self.assertEqual(self.state_doc()["receipts"], {})
        again = self.recover()
        self.assertEqual(again.returncode, 1, again.stdout)
        self.assertIn("destination: modified", again.stdout)
        self.assertEqual(inventory(target), before)

    def test_object_edited_after_the_final_check_is_preserved_in_staging(self) -> None:
        """The residual window between the last check and the rename: nothing is deleted."""
        self.kill_at("published", *INSTALL_ALPHA)
        self.arm("rollback-checked")
        child = self.start("recover", "--apply")
        self.wait_reached("rollback-checked", child)
        self.write(self.claude / "skills" / "alpha" / "SKILL.md", "edited during recovery\n")
        self.release("rollback-checked")
        code, out = self.finish(child)
        self.assertEqual(code, 1, out)
        self.assertIn("preserved in staging", out)
        staged = next((self.state / "profiles").glob("*/staging/*/object"))
        self.assertEqual((staged / "SKILL.md").read_text(), "edited during recovery\n")
        self.assertEqual(self.state_doc()["pending"]["phase"], "rolling-back")
        again = self.recover()
        self.assertEqual(again.returncode, 1, again.stdout)
        self.assertTrue(staged.exists())

    def test_permission_failure_during_recovery_then_retry(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        self.kill_at("published", *INSTALL_ALPHA)
        os.chmod(self.claude / "skills", 0o555)
        try:
            result = self.recover()
            self.assertEqual(result.returncode, 1, result.stdout)
            self.assertIn("run recover again", result.stdout)
            self.assertTrue((self.claude / "skills" / "alpha" / "SKILL.md").exists())
            self.assertIsNotNone(self.state_doc()["pending"])
        finally:
            os.chmod(self.claude / "skills", 0o755)
        self.assert_ok(self.recover())
        self.assert_vacant_and_clean()

    def test_state_write_failure_leaves_no_receipt(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        self.arm("published")
        child = self.start(*INSTALL_ALPHA)
        self.wait_reached("published", child)
        profile = next((self.state / "profiles").iterdir())
        os.chmod(profile, 0o555)
        try:
            self.release("published")
            code, out = self.finish(child)
        finally:
            os.chmod(profile, 0o700)
        self.assertEqual(code, 1, out)
        self.assertIn("did not complete", out)
        doc = self.state_doc()
        self.assertEqual(doc["receipts"], {})
        self.assertEqual(doc["pending"]["phase"], "intent")
        self.assert_ok(self.recover())
        self.assert_vacant_and_clean()


@skip_unless_posix_writes
class ConcurrentWritersTest(LifecycleCase):
    def _variants(self):
        checkout = self.base / "checkout-2"
        shutil.copytree(self.repo, checkout, symlinks=True)
        alias = self.base / "claude-alias"
        self.dir_link(self.claude, alias)
        return {
            "alternate checkout": self.options(repo=checkout),
            "path alias": self.options(claude=alias),
            "state override": self.options(state=self.base / "other-state"),
        }

    def test_one_writer_per_profile_and_pending_work_cannot_be_bypassed(self) -> None:
        self.require_symlinks()
        variants = self._variants()
        for label, second in variants.items():
            with self.subTest(label):
                self.arm("intent")
                holder = self.start(*INSTALL_ALPHA)
                self.wait_reached("intent", holder)
                contender = self.cli("install", "skill", "beta", "--mode", "copy", "--apply", options=second)
                self.assertEqual(contender.returncode, 1, contender.stdout)
                self.assertIn("another process holds the writer lock", contender.stdout)
                contender_recover = self.cli("recover", "--apply", options=second)
                self.assertEqual(contender_recover.returncode, 1)
                self.assertIn("another process holds the writer lock", contender_recover.stdout)
                holder.kill()
                holder.wait(timeout=30)
                for name in ("arm-intent", "reached-intent"):
                    (self.barriers / name).unlink()
                after_kill = self.cli("install", "skill", "beta", "--mode", "copy", "--apply", options=second)
                self.assertEqual(after_kill.returncode, 1, after_kill.stdout)
                self.assertTrue("run `recover` first" in after_kill.stdout or "bound to state directory"
                                in after_kill.stdout, after_kill.stdout)
                self.assertFalse(os.path.lexists(self.claude / "skills" / "beta"))
                status = self.cli("status", options=second)
                self.assertIn("pending transaction", status.stdout)
                # Explicit recovery takes the released lock through the contender's own spelling.
                recovered = self.cli("recover", "--apply", options=second)
                if label == "state override":
                    # A different --state-dir cannot hide or clear the pending work: it is refused and
                    # pointed at the bound directory, which then recovers it.
                    self.assertEqual(recovered.returncode, 1, recovered.stdout)
                    self.assertIn("bound to state directory", recovered.stdout)
                    self.assertIsNotNone(self.state_doc()["pending"])
                    self.assertFalse((self.base / "other-state").exists())
                    bound = second[:second.index("--state-dir") + 1] + [str(self.state)]
                    recovered = self.cli("recover", "--apply", options=bound)
                self.assert_ok(recovered)
                self.assertIn("rolled back", recovered.stdout)
                self.assertIsNone(self.state_doc()["pending"])
                self.assertEqual(self.state_doc()["receipts"], {})
                self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))
                self.assertFalse((self.base / "other-state").exists())
                self.assertIn("nothing pending", self.cli("recover", "--apply", options=second).stdout
                              if label != "state override" else self.recover().stdout)

    def split_env(self) -> dict:
        """A writer of the same profile that sees a different HOME and coordination directory."""
        other_home = self.base / "other-home"
        other_home.mkdir(exist_ok=True)
        return self.env(HOME=str(other_home), USERPROFILE=str(other_home),
                        PERSONAL_AI_SETTINGS_COORD_DIR=str(self.base / "other-coord"))

    def test_split_coordination_cannot_write_concurrently(self) -> None:
        self.arm("intent")
        holder = self.start(*INSTALL_ALPHA)
        self.wait_reached("intent", holder)
        for args in (("install", "skill", "beta", "--mode", "copy", "--apply"), ("recover", "--apply"),
                     ("rebind", "--apply")):
            with self.subTest(command=args[0]):
                result = self.cli(*args, env=self.split_env())
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("writer lock on configuration root", result.stdout)
        self.assertFalse(os.path.lexists(self.claude / "skills" / "beta"))
        self.assertEqual(list((self.base / "other-coord").glob("*.json")), [])
        self.assertFalse((self.base / "other-home").joinpath("Library").exists())
        self.release("intent")
        code, out = self.finish(holder)
        self.assertEqual(code, 0, out)
        self.assertIn("skill:alpha", self.state_doc()["receipts"])

    def test_split_coordination_after_a_crash_cannot_overwrite_or_lose_data(self) -> None:
        """The documented seam: a different coordination directory does not see the pending record,
        but the vacant-slot rule and recovery's identity checks still prevent any loss."""
        for point in ("intent", "published"):
            with self.subTest(point=point):
                self.kill_at(point, *INSTALL_ALPHA)
                split = self.cli("install", "skill", "alpha", "--mode", "copy", "--apply",
                                 options=self.options(state=self.base / "split-state"), env=self.split_env())
                target = self.claude / "skills" / "alpha"
                if point == "published":
                    self.assertEqual(split.returncode, 1, split.stdout)
                    self.assertIn("occupied by an unmanaged", split.stdout)
                    self.assert_ok(self.recover())
                    self.assertFalse(os.path.lexists(target))
                else:
                    self.assert_ok(split)
                    installed = inventory(target)
                    result = self.recover()
                    self.assert_ok(result)
                    self.assertIn("discard", result.stdout)
                    self.assertEqual(inventory(target), installed, "the other writer's install is untouched")
                    status = self.cli("status", options=self.options(state=self.base / "split-state"),
                                      env=self.split_env())
                    self.assertIn("managed copy (copy intact)", status.stdout)
                    shutil.rmtree(target)
                    shutil.rmtree(self.base / "split-state")
                    shutil.rmtree(self.base / "other-coord")
                self.assertIsNone(self.state_doc()["pending"])

    def test_lock_file_stays_and_is_reusable_after_a_killed_holder(self) -> None:
        self.kill_at("staging", *INSTALL_ALPHA)
        locks = list(self.coord.glob("*.lock"))
        self.assertEqual(len(locks), 1)
        self.assert_ok(self.recover())
        self.assertEqual(list(self.coord.glob("*.lock")), locks)
        self.assert_ok(self.install("skill", "alpha", "copy"))


if __name__ == "__main__":
    unittest.main()
