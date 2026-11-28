"""Registry and JSON reading: malformed input and special files."""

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


if __name__ == "__main__":
    unittest.main()
