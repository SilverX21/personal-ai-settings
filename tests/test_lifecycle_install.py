"""`install`: selectivity, retry, ownership, preview and path safety, through the real CLI."""

from __future__ import annotations

import io
import json
import os
import shutil
import stat
import unittest
from contextlib import redirect_stdout
from unittest import mock

import manage
from aisettings import fsops
from tests.lifecycle_support import LifecycleCase, skip_unless_posix_writes
from tests.support import inventory


def tree(path):
    """Inventory of a directory tree, or of one entry, without following links."""
    if os.path.isdir(path) and not os.path.islink(path):
        return inventory(path)
    st = os.lstat(path)
    if stat.S_ISLNK(st.st_mode):
        return {"": ("link", os.readlink(path))}
    return {"": ("file", path.read_bytes(), stat.S_IMODE(st.st_mode))}


@skip_unless_posix_writes
class SelectivityAndRetryTest(LifecycleCase):
    def test_each_kind_and_mode_installs_only_the_selected_component(self) -> None:
        cases = [("skill", "alpha", "copy"), ("agent", "helper.md", "copy"),
                 ("skill", "beta", "symlink"), ("agent", "other.md", "symlink")]
        sentinels = self.sentinels()
        for number, (kind, name, mode) in enumerate(cases, start=1):
            with self.subTest(kind=kind, name=name, mode=mode):
                section = "skills" if kind == "skill" else "agents"
                before = inventory(self.claude)
                self.assert_ok(self.install(kind, name, mode))
                after = inventory(self.claude)
                added = sorted(set(after) - set(before))
                self.assertTrue(all(a == section or a.startswith(f"{section}/{name}") for a in added), added)
                target = self.claude / section / name
                source = self.repo / section / name
                if mode == "copy":
                    self.assertFalse(target.is_symlink())
                    self.assertEqual(tree(target), tree(source))
                else:
                    self.assertEqual(os.readlink(target), os.path.realpath(source))
                doc = self.state_doc()
                self.assertEqual(len(doc["receipts"]), number)
                self.assertIsNone(doc["pending"])
                self.assertEqual(self.staging_entries(), [])
        self.assertEqual(self.sentinels(), sentinels)
        self.assertFalse((self.home / ".agents").exists())

    def test_copied_skill_keeps_permissions_and_works_without_the_source(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        target = self.claude / "skills" / "alpha"
        self.assertTrue(os.access(target / "scripts" / "run.sh", os.X_OK))
        self.assertFalse(os.access(target / "SKILL.md", os.X_OK))
        self.assertTrue((target / "references" / "empty").is_dir())
        self.assertEqual((target / "notes.txt").read_bytes(), b"crlf\r\nline\r\n")
        shutil.rmtree(self.repo / "skills" / "alpha")
        self.assertIn(b"alpha body", (target / "SKILL.md").read_bytes())
        status = self.cli("status").stdout
        self.assertIn("skill:alpha (no longer in repo)", status)
        self.assertIn("managed copy (copy intact)", status)
        self.assertNotIn("ownership unknown  1: alpha", status)

    def test_intact_retry_is_a_no_op(self) -> None:
        for kind, name, mode in (("skill", "alpha", "copy"), ("agent", "helper.md", "symlink")):
            with self.subTest(mode=mode):
                self.assert_ok(self.install(kind, name, mode))
                before = (inventory(self.base), self.state_doc())
                result = self.install(kind, name, mode)
                self.assert_ok(result)
                self.assertIn("nothing to do", result.stdout)
                self.assertEqual((inventory(self.base), self.state_doc()), before)


@skip_unless_posix_writes
class OwnershipTest(LifecycleCase):
    def assert_blocked(self, result, *phrases: str) -> None:
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("blocked", result.stdout)
        for phrase in phrases:
            self.assertIn(phrase, result.stdout)

    def test_matching_unmanaged_copy_and_link_stay_unmanaged(self) -> None:
        self.require_symlinks()
        self.copy_tree(self.repo / "skills" / "alpha", self.claude / "skills" / "alpha")
        os.makedirs(self.claude / "agents")
        os.symlink(os.path.realpath(self.repo / "agents" / "helper.md"), self.claude / "agents" / "helper.md")
        before = inventory(self.claude)
        self.assert_blocked(self.install("skill", "alpha", "copy"), "unmanaged")
        self.assert_blocked(self.install("agent", "helper.md", "symlink"), "unmanaged")
        self.assertEqual(inventory(self.claude), before)
        self.assertEqual(self.receipts(), {})
        self.assertIn("ownership unknown", self.cli("status").stdout)

    def test_empty_directory_and_dangling_link_occupy_the_slot(self) -> None:
        self.require_symlinks()
        (self.claude / "skills" / "alpha").mkdir(parents=True)
        self.dir_link(self.base / "missing", self.claude / "skills" / "beta")
        before = inventory(self.claude)
        self.assert_blocked(self.install("skill", "alpha", "copy"), "occupied")
        self.assert_blocked(self.install("skill", "beta", "copy"), "occupied")
        self.assertEqual(inventory(self.claude), before)

    def test_copy_drift_blocks_retry_and_is_reported(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        target = self.claude / "skills" / "alpha"
        edits = {"edited bytes": lambda: self.write(target / "SKILL.md", "edited\n"),
                 "extra file": lambda: self.write(target / "references" / "empty" / "new.md"),
                 "line endings": lambda: self.write(target / "notes.txt", "crlf\nline\n"),
                 "executable bit": lambda: os.chmod(target / "scripts" / "run.sh", 0o644)}
        pristine = self.base / "pristine"
        self.copy_tree(target, pristine)
        for label, edit in edits.items():
            with self.subTest(label):
                shutil.rmtree(target / "references")
                for entry in pristine.iterdir():
                    dest = target / entry.name
                    if entry.is_dir():
                        shutil.rmtree(dest, ignore_errors=True)
                        shutil.copytree(entry, dest)
                    else:
                        shutil.copy2(entry, dest)
                os.chmod(target / "scripts" / "run.sh", 0o755)
                self.assertIn("copy intact", self.cli("status").stdout)
                edit()
                status = self.cli("status").stdout
                self.assertIn("managed copy, drift", status)
                before = inventory(target)
                self.assert_blocked(self.install("skill", "alpha", "copy"), "drift")
                self.assertEqual(inventory(target), before)

    def test_symlink_source_drift_is_not_a_conflict(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "symlink"))
        self.write(self.repo / "skills" / "alpha" / "SKILL.md", "---\nname: alpha\ndescription: t\n---\nnew\n")
        status = self.cli("status").stdout
        self.assertIn("managed symlink (link intact); source drift", status)
        self.assert_ok(self.install("skill", "alpha", "symlink"))

    def test_symlink_source_drift_follows_the_linked_checkout_not_repo(self) -> None:
        checkout_b = self.base / "checkout-b"
        shutil.copytree(self.repo, checkout_b, symlinks=True)
        self.assert_ok(self.install("skill", "alpha", "symlink"))
        from_b = self.options(repo=checkout_b)
        edited = "---\nname: alpha\ndescription: t\n---\nnew\n"
        self.write(checkout_b / "skills" / "alpha" / "SKILL.md", edited)
        status = self.cli("status", options=from_b).stdout
        self.assertIn("managed symlink (link intact)", status)
        self.assertNotIn("source drift", status, "an edit in another checkout is not drift of this link")
        self.write(self.repo / "skills" / "alpha" / "SKILL.md", edited)
        self.assertIn("managed symlink (link intact); source drift", self.cli("status", options=from_b).stdout)
        self.assertIn("managed symlink (link intact); source drift", self.cli("status").stdout)

    def test_copy_retry_of_other_content_is_not_a_noop(self) -> None:
        checkout_b = self.base / "checkout-b"
        shutil.copytree(self.repo, checkout_b, symlinks=True)
        self.write(checkout_b / "skills" / "alpha" / "SKILL.md", "---\nname: alpha\ndescription: t\n---\nB\n")
        self.assert_ok(self.install("skill", "alpha", "copy"))
        target = self.claude / "skills" / "alpha"
        installed, receipts = inventory(target), self.receipts()
        self.assertIn("nothing to do", self.install("skill", "alpha", "copy").stdout)
        edit_source = lambda: self.write(self.repo / "skills" / "alpha" / "SKILL.md",  # noqa: E731
                                         "---\nname: alpha\ndescription: t\n---\nedited\n")
        for label, options, before in (("another checkout", self.options(repo=checkout_b), None),
                                       ("source edited since install", None, edit_source)):
            with self.subTest(label):
                if before:
                    before()
                for apply in (False, True):
                    result = self.install("skill", "alpha", "copy", apply=apply, options=options)
                    self.assert_blocked(result, "installed copy differs from the requested source")
                    self.assertNotIn("nothing to do", result.stdout)
                self.assertEqual(inventory(target), installed)
                self.assertEqual(self.receipts(), receipts)

    def test_symlink_retry_from_another_checkout_is_not_a_noop(self) -> None:
        checkout_b = self.base / "checkout-b"
        shutil.copytree(self.repo, checkout_b, symlinks=True)
        self.assert_ok(self.install("skill", "alpha", "symlink"))
        link = self.claude / "skills" / "alpha"
        text, receipts = os.readlink(link), self.receipts()
        for apply in (False, True):
            with self.subTest(apply=apply):
                args = ["install", "skill", "alpha", "--mode", "symlink"] + (["--apply"] if apply else [])
                result = self.cli(*args, options=self.options(repo=checkout_b))
                self.assert_blocked(result, "installed link points to", "retargeting a managed link")
                self.assertNotIn("nothing to do", result.stdout)
                self.assertEqual(os.readlink(link), text)
                self.assertEqual(self.receipts(), receipts)
        self.assertIn("nothing to do", self.install("skill", "alpha", "symlink").stdout)

    def test_retargeted_or_replaced_link_is_a_conflict(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "symlink"))
        link = self.claude / "skills" / "alpha"
        text = os.readlink(link)
        for label, change in (("retargeted", lambda: self.dir_link(self.repo / "skills" / "beta", link)),
                              ("replaced", lambda: self.dir_link(text, link))):
            with self.subTest(label):
                os.unlink(link)
                change()
                self.assertIn("managed symlink, conflict", self.cli("status").stdout)
                self.assert_blocked(self.install("skill", "alpha", "symlink"), "conflict")
                self.assertTrue(link.is_symlink())

    def test_mode_change_is_refused(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        before = inventory(self.claude)
        self.assert_blocked(self.install("skill", "alpha", "symlink"), "changing mode is not supported")
        self.assertEqual(inventory(self.claude), before)

    def test_missing_managed_object_blocks_install(self) -> None:
        self.assert_ok(self.install("agent", "helper.md", "copy"))
        os.unlink(self.claude / "agents" / "helper.md")
        self.assertIn("managed copy, missing", self.cli("status").stdout)
        self.assert_blocked(self.install("agent", "helper.md", "copy"), "missing")
        self.assertFalse((self.claude / "agents" / "helper.md").exists())

    def test_malformed_or_unsupported_state_fails_closed(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        state_file = next((self.state / "profiles").glob("*/state.json"))
        good = json.loads(state_file.read_text())
        bad_docs = {
            "not json": b"{",
            "future version": json.dumps({**good, "version": 2}).encode(),
            "derived destination mismatch": json.dumps({**good, "receipts": {"skill:alpha": {
                **good["receipts"]["skill:alpha"], "destination": "../outside"}}}).encode(),
            "unknown field": json.dumps({**good, "extra": 1}).encode(),
            "receipt from another profile": json.dumps({**good, "receipts": {"skill:alpha": {
                **good["receipts"]["skill:alpha"], "profile": {"key": "e" * 32, "root": "/elsewhere"}}}}).encode(),
        }
        for label, raw in bad_docs.items():
            with self.subTest(label):
                state_file.write_bytes(raw)
                before = inventory(self.claude)
                status = self.cli("status")
                self.assertIn("installs are blocked", status.stdout)
                self.assert_blocked(self.install("skill", "beta", "copy"))
                self.assertEqual(self.recover().returncode, 1)
                self.assertEqual(self.recover(apply=False).returncode, 1)
                self.assertEqual(state_file.read_bytes(), raw)
                self.assertEqual(inventory(self.claude), before)

    def test_receipt_records_the_bound_profile(self) -> None:
        for kind, name, mode in (("skill", "alpha", "copy"), ("agent", "helper.md", "symlink")):
            with self.subTest(mode=mode):
                self.assert_ok(self.install(kind, name, mode))
        doc = self.state_doc()
        binding_file = next(self.coord.glob("*.json"))
        binding = json.loads(binding_file.read_text(encoding="utf-8"))
        for key, recorded in doc["receipts"].items():
            with self.subTest(key=key):
                self.assertEqual(recorded["profile"], {"key": doc["profile"], "root": os.path.realpath(self.claude)})
                self.assertEqual(recorded["profile"]["key"], binding_file.stem)
                self.assertEqual(recorded["profile"]["root"], binding["claude_root"])

    def test_missing_state_leaves_the_object_unmanaged(self) -> None:
        self.assert_ok(self.install("skill", "alpha", "copy"))
        next((self.state / "profiles").glob("*/state.json")).unlink()
        self.assertIn("ownership unknown", self.cli("status").stdout)
        self.assert_blocked(self.install("skill", "alpha", "copy"), "unmanaged")

    def test_native_ownership_blocks_and_an_unavailable_check_blocks(self) -> None:
        lock = self.agents / ".skill-lock.json"
        cases = {
            "listed in the native lock": lambda: self.write_json(lock, {"version": 3, "skills": {"Alpha": {}}}),
            "native folder": lambda: (self.agents / "skills" / "alpha").mkdir(parents=True),
            "malformed lock": lambda: self.write(lock, "{"),
            "lock with a wrong shape": lambda: self.write_json(lock, {"skills": []}),
        }
        for label, make in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.agents, ignore_errors=True)
                make()
                before = inventory(self.agents)
                self.assert_blocked(self.install("skill", "alpha", "copy"), "native")
                self.assertFalse((self.claude / "skills" / "alpha").exists())
                self.assertEqual(inventory(self.agents), before)
        shutil.rmtree(self.agents)
        self.write_json(lock, {"version": 3, "skills": {"other": {}}})
        self.assert_ok(self.install("skill", "alpha", "copy"))  # absent name, readable lock

    def test_unavailable_native_check_blocks_preview_and_apply(self) -> None:
        """Native ownership cannot be ruled out, so nothing is written (spec: "an unavailable native
        ownership check"; an absent registry is distinguished from an unreadable one)."""
        lock = self.agents / ".skill-lock.json"
        native_skills = self.agents / "skills"
        posix_perms = os.name == "posix" and os.geteuid() != 0
        def native_root_file() -> None:
            shutil.rmtree(self.agents)
            self.agents.write_text("not a directory\n", encoding="utf-8")

        def native_root_link_to_file() -> None:
            shutil.rmtree(self.agents)
            (self.base / "agents-file").write_text("x\n", encoding="utf-8")
            os.symlink(self.base / "agents-file", self.agents)

        cases = {"dangling lock": ("dangling link", lambda: os.symlink(self.base / "no-such-lock.json", lock), None),
                 "native root is a file": ("~/.agents is a file, not a directory", native_root_file, None),
                 "native root links to a file": ("~/.agents is a symlink", native_root_link_to_file, None)}
        if posix_perms:
            cases["unreadable lock"] = ("skills lock is unreadable",
                                        lambda: self.write_json(lock, {"version": 3, "skills": {}}), lock)
            cases["unreadable native skills/"] = ("~/.agents/skills: PermissionError",
                                                  lambda: native_skills.mkdir(parents=True), native_skills)
        self.require_symlinks()
        for label, (phrase, make, locked) in cases.items():
            with self.subTest(label):
                if os.path.islink(self.agents) or self.agents.is_file():
                    self.agents.unlink()
                shutil.rmtree(self.agents, ignore_errors=True)
                self.agents.mkdir()
                make()
                root_bytes = (os.readlink(self.agents) if os.path.islink(self.agents)
                              else self.agents.read_bytes() if self.agents.is_file() else None)
                if locked is not None:
                    os.chmod(locked, 0)
                try:
                    tree = locked is None and root_bytes is None
                    before = (inventory(self.claude), inventory(self.agents) if tree else None)
                    for apply in (False, True):
                        result = self.install("skill", "alpha", "copy", apply=apply)
                        self.assert_blocked(result, "native ownership check unavailable", phrase)
                    self.assertEqual(inventory(self.claude), before[0])
                    if tree:
                        self.assertEqual(inventory(self.agents), before[1])
                        self.assertTrue(os.path.islink(lock))
                    elif root_bytes is not None:
                        self.assertEqual(os.readlink(self.agents) if os.path.islink(self.agents)
                                         else self.agents.read_bytes(), root_bytes)
                    self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))
                    self.assertEqual(self.receipts(), {})
                    self.assertEqual(sorted(self.coord.glob("*.json")) if self.coord.exists() else [], [])
                finally:
                    if locked is not None:
                        os.chmod(locked, 0o755 if locked == native_skills else 0o644)
                if locked == lock:
                    self.assertEqual(json.loads(lock.read_text()), {"version": 3, "skills": {}})

    def test_unreadable_source_blocks(self) -> None:
        if os.name != "posix" or os.geteuid() == 0:
            self.skipTest("needs POSIX permissions and a non-root user")
        sub = self.repo / "skills" / "alpha" / "scripts"
        os.chmod(sub, 0)
        try:
            self.assert_blocked(self.install("skill", "alpha", "copy"), "source cannot be verified")
        finally:
            os.chmod(sub, 0o755)
        self.assertFalse((self.claude / "skills" / "alpha").exists())

    def test_unsupported_entries_in_the_source_block(self) -> None:
        self.require_symlinks()
        skill = self.repo / "skills" / "alpha"
        cases = {
            "nested symlink": lambda: os.symlink("SKILL.md", skill / "alias.md"),
            "hard link": lambda: os.link(skill / "SKILL.md", self.base / "outside" / "hard"),
        }
        if hasattr(os, "mkfifo"):
            cases["fifo"] = lambda: os.mkfifo(skill / "pipe")
        for label, make in cases.items():
            with self.subTest(label):
                make()
                self.assert_blocked(self.install("skill", "alpha", "copy"), "source cannot be verified")
                self.assertFalse((self.claude / "skills" / "alpha").exists())
                for extra in (skill / "alias.md", skill / "pipe", self.base / "outside" / "hard"):
                    if os.path.lexists(extra):
                        os.unlink(extra)

    def test_case_alias_in_the_install_directory_blocks(self) -> None:
        (self.claude / "skills").mkdir()
        try:
            (self.claude / "skills" / "ALPHA").mkdir()
        except FileExistsError:
            self.skipTest("unexpected")
        result = self.install("skill", "alpha", "copy")
        self.assert_blocked(result)
        self.assertTrue("only by case" in result.stdout or "occupied" in result.stdout, result.stdout)
        self.assertEqual(os.listdir(self.claude / "skills"), ["ALPHA"])

    def test_symlinked_install_directory_is_a_conflict(self) -> None:
        self.require_symlinks()
        elsewhere = self.base / "outside" / "skills"
        elsewhere.mkdir()
        self.dir_link(elsewhere, self.claude / "skills")
        self.assert_blocked(self.install("skill", "alpha", "copy"), "not a plain directory")
        self.assertEqual(os.listdir(elsewhere), [])

    def test_unknown_or_unsafe_names_are_usage_errors(self) -> None:
        for name in ("missing", "../alpha", "alpha/", "helper"):
            with self.subTest(name):
                kind = "agent" if name == "helper" else "skill"
                self.assertEqual(self.install(kind, name, "copy").returncode, 2)
        self.assertEqual(self.cli("install", "skill", "alpha").returncode, 2)  # --mode is required
        self.assertFalse(self.coord.exists())


@skip_unless_posix_writes
class PathSafetyTest(LifecycleCase):
    def test_target_occupied_after_preflight_is_preserved(self) -> None:
        self.require_symlinks()
        for label, occupy in (("directory", lambda t: t.mkdir()),
                              ("dangling link", lambda t: self.dir_link(self.base / "nowhere", t))):
            with self.subTest(label):
                target = self.claude / "skills" / "alpha"
                self.arm("intent")
                child = self.start("install", "skill", "alpha", "--mode", "copy", "--apply")
                self.wait_reached("intent", child)
                occupy(target)
                before = tree(target)
                self.release("intent")
                code, out = self.finish(child)
                self.assertEqual(code, 1, out)
                self.assertIn("became occupied", out)
                self.assertEqual(tree(target), before)
                doc = self.state_doc()
                self.assertEqual(doc["receipts"], {})
                self.assertIsNone(doc["pending"])
                self.assertEqual(self.staging_entries(), [])
                for name in ("arm-intent", "reached-intent", "go-intent"):
                    (self.barriers / name).unlink()
                if target.is_symlink():
                    target.unlink()
                else:
                    target.rmdir()

    def test_source_changed_during_staging_is_refused(self) -> None:
        self.arm("staged")
        child = self.start("install", "skill", "alpha", "--mode", "copy", "--apply")
        self.wait_reached("staged", child)
        self.write(self.repo / "skills" / "alpha" / "SKILL.md", "changed mid-copy\n")
        self.release("staged")
        code, out = self.finish(child)
        self.assertEqual(code, 1, out)
        self.assertIn("source changed during staging", out)
        self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))
        self.assertIsNone(self.state_doc()["pending"])

    def test_install_directory_substituted_before_publication(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir()
        elsewhere = self.base / "outside" / "redirected"
        elsewhere.mkdir()
        self.arm("intent")
        child = self.start("install", "skill", "alpha", "--mode", "copy", "--apply")
        self.wait_reached("intent", child)
        os.rename(self.claude / "skills", self.claude / "skills.moved")
        self.dir_link(elsewhere, self.claude / "skills")
        self.release("intent")
        code, out = self.finish(child)
        self.assertEqual(code, 1, out)
        self.assertIn("replaced", out)
        self.assertEqual(os.listdir(elsewhere), [])
        self.assertEqual(os.listdir(self.claude / "skills.moved"), [])
        self.assertIsNone(self.state_doc()["pending"])

    def test_install_directory_substituted_after_publication_is_preserved(self) -> None:
        self.require_symlinks()
        (self.claude / "skills").mkdir()
        self.arm("published")
        child = self.start("install", "skill", "alpha", "--mode", "copy", "--apply")
        self.wait_reached("published", child)
        os.rename(self.claude / "skills", self.claude / "skills.moved")
        (self.claude / "skills").mkdir()
        self.release("published")
        code, out = self.finish(child)
        self.assertEqual(code, 1, out)
        self.assertIn("pending transaction", out)
        doc = self.state_doc()
        self.assertEqual(doc["receipts"], {})
        self.assertEqual(doc["pending"]["phase"], "intent")
        moved = self.claude / "skills.moved" / "alpha"
        snapshot = inventory(moved)
        result = self.recover()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("preserved", result.stdout)
        self.assertEqual(inventory(moved), snapshot)
        self.assertIsNotNone(self.state_doc()["pending"])

    def test_unsupported_exclusive_rename_fails_before_any_change(self) -> None:
        before = inventory(self.base)
        out = io.StringIO()
        with mock.patch.object(fsops, "_exclusive_rename_function", return_value=None), \
                mock.patch.dict(os.environ, self.env(), clear=True), redirect_stdout(out):
            code = manage.main(["install", "skill", "alpha", "--mode", "copy", "--apply", *self.options()])
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("no exclusive (no-replace) rename", out.getvalue())
        self.assertEqual(inventory(self.base), before)

    def test_symlink_capability_denied_has_no_copy_fallback(self) -> None:
        out = io.StringIO()
        with mock.patch.object(fsops, "symlink_problem", return_value="symlink creation unavailable: denied"), \
                mock.patch.dict(os.environ, self.env(), clear=True), redirect_stdout(out):
            code = manage.main(["install", "skill", "alpha", "--mode", "symlink", "--apply", *self.options()])
        self.assertEqual(code, 1, out.getvalue())
        self.assertIn("no fallback to copy", out.getvalue())
        self.assertFalse(os.path.lexists(self.claude / "skills" / "alpha"))
        self.assertIsNone(self.state_doc()["pending"])
        self.assertEqual(self.staging_entries(), [])

    def test_unwritable_install_directory_fails_cleanly(self) -> None:
        if os.geteuid() == 0:
            self.skipTest("root ignores directory permissions")
        (self.claude / "skills").mkdir()
        os.chmod(self.claude / "skills", 0o555)
        try:
            result = self.install("skill", "alpha", "copy")
        finally:
            os.chmod(self.claude / "skills", 0o755)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(os.listdir(self.claude / "skills"), [])
        doc = self.state_doc()
        self.assertIsNone(doc["pending"])
        self.assertEqual(doc["receipts"], {})


class WindowsGateTest(LifecycleCase):
    @unittest.skipUnless(os.name == "nt", "Windows-only gate")
    def test_windows_apply_is_refused_with_a_clear_reason(self) -> None:
        before = inventory(self.base)
        result = self.install("skill", "alpha", "copy")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("not implemented on Windows", result.stdout)
        after = inventory(self.base)
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("coord")},
                         {k: v for k, v in before.items() if not k.startswith("coord")})
        self.assertFalse(os.path.lexists(self.claude / "skills"))

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_existing_junction_occupies_the_slot_and_is_untouched(self) -> None:
        import subprocess  # noqa: PLC0415

        (self.claude / "skills").mkdir()
        target = self.base / "outside" / "junction-target"
        target.mkdir()
        junction = self.claude / "skills" / "alpha"
        made = subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(target)],
                              capture_output=True, text=True)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        before = os.lstat(junction)
        result = self.install("skill", "alpha", "copy", apply=False)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("occupied by an unmanaged", result.stdout)
        after = os.lstat(junction)
        self.assertEqual((before.st_ino, before.st_mode, getattr(before, "st_file_attributes", 0)),
                         (after.st_ino, after.st_mode, getattr(after, "st_file_attributes", 0)))
        self.assertEqual(os.listdir(target), [])

    def test_preview_works_on_every_platform(self) -> None:
        before = inventory(self.base)
        result = self.install("skill", "alpha", "copy", apply=False)
        self.assertIn("install skill alpha as copy", result.stdout)
        self.assertEqual(inventory(self.base), before)


if __name__ == "__main__":
    unittest.main()
