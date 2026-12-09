"""Low-level, read-only filesystem inspection."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

from aisettings import fsinspect as fs
from tests.support import TempTreeCase, run_isolated


class InspectPathTest(TempTreeCase):
    def test_missing_and_missing_parent(self) -> None:
        self.assertEqual(fs.inspect_path(self.base / "nope").kind, "missing")
        file = self.write(self.base / "f.txt")
        self.assertEqual(fs.inspect_path(file / "child").kind, "missing")

    def test_file_and_directory(self) -> None:
        file = self.write(self.base / "dir with space" / "ñ.md")
        self.assertEqual(fs.inspect_path(file).kind, "file")
        self.assertEqual(fs.inspect_path(file.parent).kind, "dir")

    def test_symlink_absolute_relative_dangling_and_loop(self) -> None:
        self.require_symlinks()
        target = self.write(self.base / "target" / "x.md").parent
        absolute = self.base / "abs"
        self.dir_link(target, absolute)
        relative = self.base / "rel"
        self.dir_link("target", relative)
        dangling = self.base / "dangling"
        self.dir_link(self.base / "gone", dangling)
        loop_a, loop_b = self.base / "loop-a", self.base / "loop-b"
        self.dir_link(loop_b, loop_a)
        self.dir_link(loop_a, loop_b)
        for link in (absolute, relative):
            info = fs.inspect_path(link)
            self.assertEqual(info.kind, "symlink")
            self.assertTrue(info.target_exists)
            self.assertTrue(fs.same_location(link, target))
        self.assertEqual(fs.inspect_path(relative).link_target, "target")
        self.assertFalse(fs.inspect_path(dangling).target_exists)
        self.assertFalse(fs.inspect_path(loop_a).target_exists)

    def test_reparse_point_is_not_treated_as_directory(self) -> None:
        directory = self.write(self.base / "junction-like" / "x.md").parent
        with mock.patch.object(fs, "_is_reparse", return_value=True):
            self.assertEqual(fs.inspect_path(directory).kind, "reparse")
            signature = fs.tree_signature(self.base)
        self.assertEqual(signature.entries["junction-like"], ("reparse",))
        self.assertNotIn("junction-like/x.md", signature.entries)

    @unittest.skipUnless(sys.platform == "win32", "real junctions exist only on Windows")
    def test_real_windows_junction_is_detected(self) -> None:
        import _winapi  # type: ignore[import-not-found]
        target = self.write(self.base / "jt" / "x.md").parent
        junction = self.base / "junction"
        _winapi.CreateJunction(str(target), str(junction))
        self.assertIn(fs.inspect_path(junction).kind, ("reparse", "symlink"))
        self.assertNotIn("junction/x.md", fs.tree_signature(self.base).entries)

    @unittest.skipIf(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
                     "POSIX permission bits do not restrict root or Windows ACLs")
    def test_unreadable_directory_is_reported_not_raised(self) -> None:
        locked = self.write(self.base / "locked" / "x.md").parent
        os.chmod(locked, 0)
        names, error = fs.list_dir(locked)
        self.assertEqual(names, [])
        self.assertIn("PermissionError", error)
        signature = fs.tree_signature(locked)
        self.assertEqual(signature.entries["."][0], "unreadable")


class TreeComparisonTest(TempTreeCase):
    def make_pair(self) -> tuple[Path, Path]:
        a, b = self.base / "a", self.base / "b"
        for root in (a, b):
            self.write(root / "SKILL.md", "line one\nline two\n")
            self.write(root / "refs" / "r.md", "ref\n")
        return a, b

    def compare(self, a: Path, b: Path) -> fs.Comparison:
        sa, sb = fs.tree_signature(a), fs.tree_signature(b)
        return fs.compare_signatures(sa.entries, sb.entries, sa.truncated or sb.truncated)

    def test_identical(self) -> None:
        self.assertEqual(self.compare(*self.make_pair()).verdict, "identical")

    def test_ignored_noise_files(self) -> None:
        a, b = self.make_pair()
        self.write(b / ".DS_Store", "x")
        self.assertEqual(self.compare(a, b).verdict, "identical")

    def test_divergent_reports_changed_and_one_sided_files(self) -> None:
        a, b = self.make_pair()
        self.write(b / "SKILL.md", "changed\n")
        self.write(a / "only-repo.md")
        self.write(b / "refs" / "only-installed.md")
        result = self.compare(a, b)
        self.assertEqual(result.verdict, "divergent")
        self.assertEqual(result.changed, ("SKILL.md",))
        self.assertEqual(result.only_source, ("only-repo.md",))
        self.assertEqual(result.only_installed, ("refs/only-installed.md",))

    def test_line_endings_only(self) -> None:
        a, b = self.make_pair()
        self.write(b / "SKILL.md", "line one\r\nline two\r\n")
        self.assertEqual(self.compare(a, b).verdict, "line-endings-only")

    def test_crlf_split_across_chunks_still_normalizes(self) -> None:
        a, b = self.base / "a.md", self.base / "b.md"
        body = "x" * 65535
        self.write(a, body + "\n" + "tail\n")
        self.write(b, body + "\r\n" + "tail\r\n")
        sa, sb = fs.file_signature(a), fs.file_signature(b)
        self.assertNotEqual(sa[1], sb[1])
        self.assertEqual(sa[2], sb[2])

    def test_truncated_tree_is_incomplete(self) -> None:
        a, b = self.make_pair()
        sa, sb = fs.tree_signature(a, limit=1), fs.tree_signature(b)
        self.assertTrue(sa.truncated)
        self.assertEqual(fs.compare_signatures(sa.entries, sb.entries, True).verdict, "incomplete")

    def test_uninspected_entries_on_both_sides_are_never_identical(self) -> None:
        # Equal placeholders mean "not looked at", not "same content".
        for placeholder in (("other",), ("reparse",), ("missing",), ("too-large",)):
            with self.subTest(placeholder=placeholder):
                verdict = fs.compare_signatures({"x": placeholder}, {"x": placeholder}).verdict
                self.assertEqual(verdict, "incomplete")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "named pipes are not filesystem objects on Windows")
    def test_named_pipes_in_both_trees_make_the_comparison_incomplete(self) -> None:
        a, b = self.make_pair()
        os.mkfifo(a / "pipe")
        os.mkfifo(b / "pipe")
        self.assertEqual(self.compare(a, b).verdict, "incomplete")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "named pipes are not filesystem objects on Windows")
    def test_file_replaced_by_named_pipe_does_not_block_hashing(self) -> None:
        # Simulates a file swapped for a pipe between lstat and open.
        fifo = self.base / "swapped"
        os.mkfifo(fifo)
        result = run_isolated("from pathlib import Path; from aisettings.fsinspect import file_signature; "
                              f"print(file_signature(Path({str(fifo)!r}))[0])")
        self.assertEqual(result.stdout.strip(), "unreadable", result.stderr)

    def test_file_over_the_hash_limit_is_too_large(self) -> None:
        a, b = self.make_pair()
        with mock.patch.object(fs, "MAX_HASH_BYTES", 4):
            self.assertEqual(fs.file_signature(a / "SKILL.md"), ("too-large",))
            self.assertEqual(self.compare(a, b).verdict, "incomplete")

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "Windows has no O_NOFOLLOW; see tools/README.md")
    def test_directory_swapped_for_a_link_mid_walk_is_not_entered(self) -> None:
        # lstat saw a directory, then it became a link before the walk opened it.
        self.require_symlinks()
        outside = self.write(self.base / "outside" / "big.md").parent
        tree = self.write(self.base / "tree" / "SKILL.md").parent
        self.dir_link(outside, tree / "swapped")
        real_inspect = fs.inspect_path

        def stale_lstat(path):
            return fs.PathInfo("dir") if Path(path).name == "swapped" else real_inspect(path)

        with mock.patch.object(fs, "inspect_path", side_effect=stale_lstat):
            entries = fs.tree_signature(tree).entries
        self.assertNotIn("swapped/big.md", entries)
        self.assertEqual(entries["swapped/"][0], "unreadable")
        self.assertEqual(fs.compare_signatures(entries, entries).verdict, "incomplete")

    def test_links_inside_trees_are_recorded_not_followed(self) -> None:
        self.require_symlinks()
        outside = self.write(self.base / "outside" / "big.md").parent
        tree = self.write(self.base / "tree" / "SKILL.md").parent
        self.dir_link(outside, tree / "escape")
        entries = fs.tree_signature(tree).entries
        self.assertEqual(entries["escape"][0], "link")
        self.assertNotIn("escape/big.md", entries)


if __name__ == "__main__":
    unittest.main()
