"""Registry and JSON reading: malformed input, special files, identifier comparability."""

from __future__ import annotations

import os
import unittest
from unittest import mock

from aisettings import registries as reg
from tests.support import TempTreeCase, run_isolated

POSIX_SPECIAL = unittest.skipUnless(hasattr(os, "mkfifo"),
                                    "named pipes are not filesystem objects on Windows")


class JsonReaderTest(TempTreeCase):
    def test_deeply_nested_json_is_malformed_not_a_crash(self) -> None:
        path = self.write(self.base / "deep.json", "[" * 200_000)
        self.assertEqual(reg.read_json_object(path).status, "malformed")

    def test_oversized_integer_is_malformed_not_a_crash(self) -> None:
        path = self.write(self.base / "bigint.json", '{"a": ' + "1" * 5000 + "}")
        self.assertEqual(reg.read_json_object(path).status, "malformed")

    def test_invalid_utf8_error_does_not_echo_content(self) -> None:
        path = self.base / "bad.json"
        path.write_bytes(b'{"token": "\xff\xfe secret"}')
        doc = reg.read_json_object(path)
        self.assertEqual(doc.status, "malformed")
        # Only a position: the codec's own message quotes the offending byte.
        self.assertEqual(doc.error, "not valid UTF-8 at byte 11")

    def test_oversized_file_is_reported(self) -> None:
        path = self.write(self.base / "big.json", "{}")
        with mock.patch.object(reg, "MAX_JSON_BYTES", 1):
            self.assertEqual(reg.read_json_object(path).error, "file too large")

    @POSIX_SPECIAL
    def test_symlink_to_named_pipe_does_not_block(self) -> None:
        self.require_symlinks()
        fifo = self.base / "pipe"
        os.mkfifo(fifo)
        link = self.base / "settings.json"
        os.symlink(fifo, link)
        result = run_isolated("from pathlib import Path; from aisettings.registries import read_json_object; "
                              f"print(read_json_object(Path({str(link)!r})).status)")
        self.assertEqual(result.stdout.strip(), "not-a-file", result.stderr)


class SkillLockShapeTest(TempTreeCase):
    def test_entries_with_wrong_type_keep_their_names(self) -> None:
        path = self.write_json(self.base / "lock.json", {"version": 3, "skills": {"ok": {}, "bad": "x"}})
        lock = reg.read_skill_lock(path)
        self.assertEqual(set(lock.skills), {"ok"})
        self.assertEqual(lock.names, {"ok", "bad"})
        self.assertEqual(lock.malformed, ["bad"])


class FolderHashTest(unittest.TestCase):
    TREE_A, TREE_B = "a" * 40, "b" * 40
    SHA_A = "c" * 64

    def test_kinds(self) -> None:
        cases = {None: "missing", "": "missing", 5: "invalid", "abc": "unrecognized",
                 self.TREE_A: "git-tree", self.TREE_A.upper(): "git-tree", self.SHA_A: "content-sha256"}
        for value, kind in cases.items():
            with self.subTest(value=value):
                self.assertEqual(reg.folder_hash_kind(value), kind)

    def test_comparison(self) -> None:
        cases = [((self.TREE_A, self.TREE_A.upper()), "same"),
                 ((self.TREE_A, self.TREE_B), "different"),
                 ((self.TREE_A, self.SHA_A), "not-comparable"),
                 (("abc", "abc"), "not-comparable"),
                 ((None, self.TREE_A), "no-pin"),
                 ((self.TREE_A, None), "not-recorded"),
                 ((self.TREE_A, 7), "not-recorded")]
        for (pin, observed), expected in cases:
            with self.subTest(pin=pin, observed=observed):
                self.assertEqual(reg.compare_folder_hashes(pin, observed), expected)


class PluginValuesTest(TempTreeCase):
    def test_settings_plugin_values_are_never_coerced(self) -> None:
        path = self.write_json(self.base / "settings.json",
                               {"enabledPlugins": {"on@m": True, "off@m": False, "text@m": "false"}})
        view = reg.read_settings_view(path)
        self.assertEqual(view.plugins_status, "ok")
        self.assertEqual(view.plugins.explicit, {"on@m": True, "off@m": False})
        self.assertEqual(view.plugins.invalid, ("text@m",))
        self.assertEqual(view.plugins.names, {"on@m", "off@m", "text@m"})

    def test_missing_key_wrong_type_and_unreadable_are_distinct(self) -> None:
        cases = [({"model": "x"}, "absent"), ({"enabledPlugins": []}, "invalid")]
        for data, expected in cases:
            with self.subTest(expected=expected):
                path = self.write_json(self.base / "settings.json", data)
                self.assertEqual(reg.read_settings_view(path).plugins_status, expected)
        broken = self.write(self.base / "broken.json", "{")
        self.assertEqual(reg.read_settings_view(broken).plugins_status, "unknown")
        self.assertEqual(reg.read_settings_view(self.base / "none.json").plugins_status, "absent")

    def test_dangling_settings_link_is_unknown_not_absent(self) -> None:
        # The configuration exists but cannot be read, so nothing is known about it.
        self.require_symlinks()
        link = self.base / "settings.json"
        os.symlink(self.base / "gone.json", link)
        self.assertEqual(reg.read_settings_view(link).plugins_status, "unknown")


if __name__ == "__main__":
    unittest.main()
