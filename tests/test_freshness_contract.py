"""Shared contract tests for the three independent reference-freshness scripts.

The scripts stay separate (ADR 0002); only these tests are shared. Each case builds a
temporary skill root and runs one script as a subprocess with `--root`, so the scripts
are exercised exactly as users run them. Contract: ADR 0005.

Exit codes: 0 no errors (stale is a warning outside strict mode) · 1 metadata errors,
or stale references in strict mode · 2 invalid arguments or runtime errors.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT

SCRIPTS = {
    "aws-master": REPO_ROOT / "skills/aws-master/hooks/reference-freshness.py",
    "azure-master": REPO_ROOT / "skills/azure-master/hooks/reference-freshness.py",
    "terraform-master": REPO_ROOT / "skills/terraform-master/hooks/reference-freshness.py",
}
# Domain decision (kept per ADR 0005 item 5): aws and azure leave README.md out of the
# scope, terraform checks every Markdown file under references/.
README_IN_SCOPE = {"aws-master": False, "azure-master": False, "terraform-master": True}

ENV = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
AS_OF = "2026-12-09"
FRESH = "2026-11-30"  # 9 days before AS_OF
STALE = "2026-09-11"  # 89 days before AS_OF


def meta(value: str) -> str:
    return f"---\nlast_reviewed: {value}\n---\n\n# Title\n"


class FreshnessContractTest(unittest.TestCase):
    def setUp(self) -> None:
        # Spaces and non-ASCII on purpose: real paths contain both.
        self._tmp = tempfile.TemporaryDirectory(prefix="fresh ç ")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def ref(self, rel: str, text: str) -> None:
        path = self.root / "references" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="")

    def run_script(self, name: str, *args: str, as_of: str | None = AS_OF) -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(SCRIPTS[name]), "--root", str(self.root)]
        if as_of is not None:
            cmd += ["--as-of", as_of]
        return subprocess.run(cmd + list(args), capture_output=True, text=True, timeout=30,
                              env=ENV)

    def each(self):
        for name in SCRIPTS:
            with self.subTest(skill=name):
                yield name

    def assertExit(self, result: subprocess.CompletedProcess, code: int) -> None:
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    # --- freshness -----------------------------------------------------------

    def test_fresh_reference_passes(self) -> None:
        self.ref("a.md", meta(FRESH))
        for name in self.each():
            self.assertExit(self.run_script(name), 0)
            self.assertExit(self.run_script(name, "--strict"), 0)

    def test_stale_warns_by_default_and_fails_in_strict_mode(self) -> None:
        self.ref("a.md", meta(STALE))
        for name in self.each():
            warn = self.run_script(name)
            self.assertExit(warn, 0)
            self.assertIn("a.md", warn.stdout + warn.stderr)
            self.assertIn("stale", (warn.stdout + warn.stderr).lower())
            self.assertExit(self.run_script(name, "--strict"), 1)

    def test_exact_threshold_boundary(self) -> None:
        # 45 days exactly is fresh, 46 is stale.
        for name in self.each():
            self.ref("a.md", meta("2026-10-25"))  # 45 days before AS_OF
            self.assertExit(self.run_script(name, "--strict"), 0)
            self.ref("a.md", meta("2026-10-24"))  # 46 days
            self.assertExit(self.run_script(name, "--strict"), 1)

    def test_custom_threshold_and_legacy_alias(self) -> None:
        self.ref("a.md", meta("2026-12-01"))  # 8 days
        for name in self.each():
            for flag in ("--threshold-days", "--max-age-days"):
                self.assertExit(self.run_script(name, "--strict", flag, "8"), 0)
                self.assertExit(self.run_script(name, "--strict", flag, "7"), 1)

    def test_zero_threshold_is_valid(self) -> None:
        self.ref("a.md", meta(AS_OF))
        for name in self.each():
            self.assertExit(self.run_script(name, "--strict", "--threshold-days", "0"), 0)

    def test_leap_day_dates(self) -> None:
        self.ref("a.md", meta("2024-02-29"))
        for name in self.each():
            self.assertExit(self.run_script(name, "--strict", as_of="2024-04-14"), 0)  # 45 days
            self.assertExit(self.run_script(name, "--strict", as_of="2024-04-15"), 1)  # 46 days
        self.ref("a.md", meta("2023-02-29"))  # not a real date
        for name in self.each():
            self.assertExit(self.run_script(name), 1)

    def test_as_of_makes_evaluation_deterministic(self) -> None:
        self.ref("a.md", meta("2026-09-11"))
        for name in self.each():
            self.assertExit(self.run_script(name, "--strict", as_of="2026-09-12"), 0)
            self.assertExit(self.run_script(name, "--strict", as_of="2027-01-01"), 1)

    # --- metadata ------------------------------------------------------------

    def test_quoted_dates_are_accepted(self) -> None:
        for quoted in (f'"{FRESH}"', f"'{FRESH}'"):
            self.ref("a.md", meta(quoted))
            for name in self.each():
                self.assertExit(self.run_script(name, "--strict"), 0)

    def test_missing_metadata_is_an_error_in_every_mode(self) -> None:
        self.ref("a.md", meta(FRESH))
        self.ref("b.md", "# No metadata\n")
        for name in self.each():
            for extra in ((), ("--strict",)):
                result = self.run_script(name, *extra)
                self.assertExit(result, 1)
                self.assertIn("b.md", result.stdout + result.stderr)

    def test_last_reviewed_inside_a_code_fence_is_not_metadata(self) -> None:
        # An example line in a fenced block documents the format; it is not a review date.
        for fence in ("```", "~~~"):
            self.ref("a.md", f"# Title\n\n{fence}yaml\nlast_reviewed: {FRESH}\n{fence}\n")
            for name in self.each():
                result = self.run_script(name)
                self.assertExit(result, 1)
                self.assertIn("missing", (result.stdout + result.stderr).lower())

    def test_fenced_example_before_real_metadata_is_ignored(self) -> None:
        self.ref("a.md", f"# Title\n\n```\nlast_reviewed: not-a-date\n```\n\nlast_reviewed: {FRESH}\n")
        for name in self.each():
            self.assertExit(self.run_script(name, "--strict"), 0)

    def test_invalid_metadata_is_an_error_in_every_mode(self) -> None:
        for bad in ("2026-13-01", "2026-02-30", "soon", "2026/09/11", "20260911", "2026-9-1",
                    f"\"{FRESH}'", ""):
            self.ref("a.md", meta(bad))
            for name in self.each():
                self.assertExit(self.run_script(name), 1)

    def test_future_date_is_an_error_in_every_mode(self) -> None:
        self.ref("a.md", meta("2026-12-10"))  # one day after AS_OF
        for name in self.each():
            self.assertExit(self.run_script(name), 1)
            self.assertExit(self.run_script(name, "--strict"), 1)

    def test_errors_win_over_stale_warnings(self) -> None:
        self.ref("a.md", meta(STALE))
        self.ref("b.md", "no metadata\n")
        for name in self.each():
            self.assertExit(self.run_script(name), 1)

    # --- scope ---------------------------------------------------------------

    def test_readme_scope_is_a_domain_decision(self) -> None:
        self.ref("a.md", meta(FRESH))
        self.ref("README.md", "# Index without metadata\n")
        self.ref("languages/README.md", "# Index without metadata\n")
        for name in self.each():
            self.assertExit(self.run_script(name), 1 if README_IN_SCOPE[name] else 0)

    def test_nested_references_are_checked(self) -> None:
        self.ref("languages/python.md", meta(STALE))
        for name in self.each():
            self.assertExit(self.run_script(name, "--strict"), 1)

    def test_non_markdown_files_are_ignored(self) -> None:
        self.ref("a.md", meta(FRESH))
        self.ref("notes.txt", "no metadata\n")
        for name in self.each():
            self.assertExit(self.run_script(name), 0)

    def test_missing_references_directory_is_a_runtime_error(self) -> None:
        for name in self.each():
            self.assertExit(self.run_script(name), 2)

    def test_empty_scope_is_a_runtime_error(self) -> None:
        (self.root / "references").mkdir()
        for name in self.each():
            self.assertExit(self.run_script(name), 2)
        self.ref("README.md", "# Index only\n")
        for name in self.each():
            if not README_IN_SCOPE[name]:
                self.assertExit(self.run_script(name), 2)

    # --- arguments -----------------------------------------------------------

    def test_invalid_arguments_exit_2(self) -> None:
        self.ref("a.md", meta(FRESH))
        for name in self.each():
            for args in (("--threshold-days", "-1"), ("--threshold-days", "many"),
                         ("--max-age-days", "-5"), ("--bogus",)):
                self.assertExit(self.run_script(name, *args), 2)
            for bad_date in ("2026-13-01", "yesterday", "2026-12-9x"):
                self.assertExit(self.run_script(name, as_of=bad_date), 2)

    def test_script_defaults_to_the_skill_it_lives_in(self) -> None:
        # A copied skill must work alone: no --root, script located by its own path.
        for name, script in SCRIPTS.items():
            with self.subTest(skill=name):
                skill = self.root / f"copy-{name}"
                (skill / "hooks").mkdir(parents=True)
                (skill / "references").mkdir()
                (skill / "references/a.md").write_text(meta(FRESH), encoding="utf-8")
                shutil.copy(script, skill / "hooks/reference-freshness.py")
                result = subprocess.run(
                    [sys.executable, str(skill / "hooks/reference-freshness.py"), "--as-of", AS_OF,
                     "--strict"], capture_output=True, text=True, timeout=30, env=ENV)
                self.assertExit(result, 0)

    def test_scripts_do_not_modify_references(self) -> None:
        self.ref("a.md", meta(STALE))
        before = (self.root / "references/a.md").read_bytes()
        for name in self.each():
            self.run_script(name, "--strict")
            self.assertEqual((self.root / "references/a.md").read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.root.rglob("*")), ["a.md", "references"])


if __name__ == "__main__":
    unittest.main()
