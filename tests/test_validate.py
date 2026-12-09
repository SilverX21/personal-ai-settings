"""`manage.py validate`: discovery, result states, exit codes and read-only behavior.

Fixture repositories hold tiny fake validators, so the orchestrator is tested without
domain logic. Every test runs the command as a subprocess, like a user would.
"""

from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.support import REPO_ROOT, TempTreeCase, inventory
from tools.aisettings import validate as validate_module

MANAGE = REPO_ROOT / "tools" / "manage.py"

PASS = "import sys\nsys.exit(0)\n"
FAIL = "print('rule X is broken: fix it')\nraise SystemExit(1)\n"
CRASH = "print('boom')\nraise SystemExit(2)\n"
HANG = "import time\ntime.sleep(60)\n"
# Passes normally; stale (exit 1) only under --strict: the freshness contract.
STALE = "import sys\nsys.exit(1 if '--strict' in sys.argv else 0)\n"
# Passes inside skills/<name>/, fails once the skill is copied somewhere else.
REPO_BOUND = ("import sys\n"
              "from pathlib import Path\n"
              "sys.exit(0 if Path(__file__).resolve().parents[2].name == 'skills' else 1)\n")
NEEDS_DATE = ("import sys\n"
              "a = sys.argv\n"
              "ok = '--as-of' in a and a[a.index('--as-of') + 1] == '2026-12-09'\n"
              "sys.exit(0 if ok else 1)\n")


class ValidateTest(TempTreeCase):
    def skill(self, name: str, validator: str | None = PASS, freshness: str | None = PASS) -> Path:
        skill = self.make_skill(name)
        if validator is not None:
            self.write(skill / "scripts" / "validate_skill.py", validator)
        if freshness is not None:
            self.write(skill / "hooks" / "reference-freshness.py", freshness)
        return skill

    def validate(self, *args: str, repo: Path | None = None) -> subprocess.CompletedProcess:
        env = {k: v for k, v in os.environ.items() if k != "PYTHONDONTWRITEBYTECODE"}
        return subprocess.run([sys.executable, str(MANAGE), "validate", "--repo", str(repo or self.repo), *args],
                              capture_output=True, text=True, timeout=120, env=env)

    def assertExit(self, result: subprocess.CompletedProcess, code: int) -> None:
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    # --- options (one value instead of loose flags) ------------------------------

    def test_options_are_one_frozen_value_with_cli_defaults(self) -> None:
        options = validate_module.Options()
        self.assertEqual((options.strict, options.standalone, options.as_of, options.timeout,
                          options.require_complete),
                         (False, False, None, validate_module.DEFAULT_TIMEOUT, False))
        with self.assertRaises(dataclasses.FrozenInstanceError):
            options.strict = True  # type: ignore[misc]

    def test_run_validation_takes_options(self) -> None:
        self.skill("alpha")
        kinds = {c.kind for c in validate_module.run_validation(
            self.repo, ["alpha"], validate_module.Options(standalone=True)).checks}
        self.assertIn("standalone", kinds)
        kinds = {c.kind for c in validate_module.run_validation(self.repo, ["alpha"]).checks}
        self.assertNotIn("standalone", kinds)

    # --- result states --------------------------------------------------------

    def test_all_checks_passing_exits_0(self) -> None:
        self.skill("alpha")
        self.skill("beta")
        result = self.validate()
        self.assertExit(result, 0)
        self.assertIn("alpha", result.stdout)
        self.assertIn("beta", result.stdout)
        self.assertNotIn("FAIL", result.stdout)

    def test_missing_validator_is_unavailable_not_passed(self) -> None:
        self.skill("alpha", validator=None, freshness=None)
        result = self.validate()
        self.assertExit(result, 0)
        lines = [ln for ln in result.stdout.splitlines() if "alpha" in ln]
        self.assertTrue(lines, result.stdout)
        for line in lines:
            self.assertIn("UNAVAILABLE", line)
            self.assertNotIn("PASS", line)
        self.assertIn("incomplete", result.stdout.lower())

    def test_require_validators_fails_when_a_check_is_unavailable(self) -> None:
        self.skill("alpha", validator=None, freshness=PASS)
        result = self.validate("--require-validators")
        self.assertExit(result, 1)
        lines = result.stdout.splitlines()
        self.assertIn("Result: FAILED", lines)
        self.assertTrue(any("Failed: --require-validators" in ln for ln in lines), result.stdout)

    def test_require_validators_names_the_skipped_standalone_check(self) -> None:
        self.skill("alpha", validator=None, freshness=PASS)
        result = self.validate("--require-validators", "--standalone")
        self.assertExit(result, 1)
        self.assertTrue(any(ln.startswith("SKIP") and "standalone-validator" in ln
                            for ln in result.stdout.splitlines()), result.stdout)

    def test_a_skipped_check_alone_fails_a_report_that_requires_completeness(self) -> None:
        # Through the CLI a SKIP always comes with an UNAVAILABLE or FAILED check, so the
        # skipped half of the gate is only isolable on the report itself.
        checks = [validate_module.Check("alpha", "standalone-validator", validate_module.SKIPPED, "x")]
        self.assertTrue(validate_module.Report(checks, require_complete=True).failed)
        self.assertFalse(validate_module.Report(checks).failed)

    def test_require_validators_with_strict_still_fails_on_stale_references(self) -> None:
        self.skill("alpha", freshness=STALE)
        self.assertExit(self.validate("--require-validators", "--strict"), 1)
        self.assertExit(self.validate("--require-validators"), 0)

    def test_standalone_validator_failure_says_it_depends_on_the_repository(self) -> None:
        self.skill("alpha", validator=REPO_BOUND)
        result = self.validate("--standalone")
        self.assertExit(result, 1)
        self.assertIn("validator depends on the repository: exit 1 on a lone copy", result.stdout)

    def test_require_validators_passes_when_everything_ran(self) -> None:
        self.skill("alpha")
        self.assertExit(self.validate("--require-validators", "--standalone"), 0)

    def test_require_validators_does_not_turn_a_stale_warning_into_a_failure(self) -> None:
        self.skill("alpha", freshness=STALE)
        self.assertExit(self.validate("--require-validators"), 0)

    def test_incomplete_still_exits_0_without_the_flag(self) -> None:
        self.skill("alpha", validator=None, freshness=PASS)
        self.assertExit(self.validate(), 0)

    def test_failed_validator_exits_1_and_shows_its_output(self) -> None:
        self.skill("alpha", validator=FAIL)
        result = self.validate()
        self.assertExit(result, 1)
        self.assertIn("FAIL", result.stdout)
        self.assertIn("rule X is broken", result.stdout)

    def test_runtime_error_exit_is_a_failure_not_a_pass(self) -> None:
        self.skill("alpha", validator=CRASH)
        result = self.validate()
        self.assertExit(result, 1)
        self.assertIn("FAIL", result.stdout)
        self.assertIn("boom", result.stdout)

    def test_timeout_fails_the_check(self) -> None:
        self.skill("alpha", validator=HANG)
        result = self.validate("--timeout", "1")
        self.assertExit(result, 1)
        self.assertIn("timed out", result.stdout)

    def test_stale_is_a_warning_by_default_and_a_failure_when_strict(self) -> None:
        self.skill("alpha", freshness=STALE)
        warn = self.validate()
        self.assertExit(warn, 0)
        self.assertIn("WARN", warn.stdout)
        strict = self.validate("--strict")
        self.assertExit(strict, 1)
        self.assertIn("FAIL", strict.stdout)

    def test_freshness_errors_fail_even_without_strict(self) -> None:
        self.skill("alpha", freshness=FAIL)
        self.assertExit(self.validate(), 1)

    def test_one_failure_does_not_hide_other_skills(self) -> None:
        self.skill("alpha", validator=FAIL)
        self.skill("beta")
        result = self.validate()
        self.assertExit(result, 1)
        self.assertIn("beta", result.stdout)

    def test_as_of_reaches_the_freshness_script(self) -> None:
        self.skill("alpha", freshness=NEEDS_DATE)
        self.assertExit(self.validate("--as-of", "2026-12-09"), 0)
        self.assertExit(self.validate(), 1)

    def test_summary_counts_every_state(self) -> None:
        self.skill("alpha")
        self.skill("beta", validator=FAIL)
        self.skill("gamma", validator=None, freshness=STALE)
        out = self.validate().stdout
        for word in ("passed", "warning", "failed", "unavailable"):
            self.assertIn(word, out.lower())

    # --- selection and usage errors ------------------------------------------

    def test_single_skill_runs_only_that_skill(self) -> None:
        self.skill("alpha", validator=FAIL)
        self.skill("beta")
        result = self.validate("beta")
        self.assertExit(result, 0)
        self.assertNotIn("alpha", result.stdout)

    def test_unknown_skill_is_a_usage_error(self) -> None:
        self.skill("alpha")
        for name in ("nope", "../alpha", "alpha/scripts", ".", ""):
            with self.subTest(name=name):
                self.assertExit(self.validate(name), 2)

    def test_not_a_repository_root_is_a_usage_error(self) -> None:
        self.assertExit(self.validate(), 2)

    def test_invalid_options_are_usage_errors(self) -> None:
        self.skill("alpha")
        for args in (("--as-of", "yesterday"), ("--as-of", "2026-13-01"), ("--timeout", "0"),
                     ("--timeout", "abc"), ("--bogus",)):
            with self.subTest(args=args):
                self.assertExit(self.validate(*args), 2)

    def test_repository_without_skills_reports_nothing_validated(self) -> None:
        (self.repo / "skills").mkdir()
        result = self.validate()
        self.assertExit(result, 2)
        self.assertIn("no skills", result.stderr.lower())

    # --- trust and safety -----------------------------------------------------

    def test_only_conventional_script_paths_run(self) -> None:
        skill = self.skill("alpha", validator=None, freshness=None)
        self.write(skill / "scripts" / "other_validator.py", FAIL)
        self.write(skill / "hooks" / "freshness.py", FAIL)
        result = self.validate()
        self.assertExit(result, 0)
        self.assertIn("UNAVAILABLE", result.stdout)

    def test_script_symlinked_outside_the_skill_is_not_executed(self) -> None:
        self.require_symlinks()
        outside = self.write(self.base / "outside.py", FAIL)
        skill = self.skill("alpha", validator=None, freshness=None)
        (skill / "scripts").mkdir()
        os.symlink(outside, skill / "scripts" / "validate_skill.py")
        result = self.validate()
        self.assertExit(result, 0)
        self.assertNotIn("rule X is broken", result.stdout)
        self.assertIn("UNAVAILABLE", result.stdout)

    def test_skill_directory_symlinked_outside_skills_is_not_executed(self) -> None:
        self.require_symlinks()
        outside = self.base / "elsewhere" / "alpha"
        self.write(outside / "SKILL.md", "---\nname: alpha\ndescription: d\n---\n")
        self.write(outside / "scripts" / "validate_skill.py", FAIL)
        self.write(outside / "hooks" / "reference-freshness.py", FAIL)
        (self.repo / "skills").mkdir()
        self.dir_link(outside, self.repo / "skills" / "alpha")
        self.skill("beta")
        result = self.validate()
        self.assertExit(result, 0)
        self.assertNotIn("rule X is broken", result.stdout)
        self.assertTrue(all("UNAVAILABLE" in ln for ln in result.stdout.splitlines() if "alpha" in ln),
                        result.stdout)
        self.assertIn("outside", result.stdout)

    def test_skill_directory_symlinked_outside_skills_fails_standalone(self) -> None:
        self.require_symlinks()
        outside = self.base / "elsewhere" / "alpha"
        self.write(outside / "SKILL.md", "---\nname: alpha\ndescription: d\n---\n")
        (self.repo / "skills").mkdir()
        self.dir_link(outside, self.repo / "skills" / "alpha")
        result = self.validate("--standalone")
        self.assertExit(result, 1)
        self.assertTrue(any(ln.startswith("FAIL") and "alpha" in ln for ln in result.stdout.splitlines()),
                        result.stdout)

    def test_skill_directory_symlinked_inside_skills_still_runs(self) -> None:
        self.require_symlinks()
        self.skill("real")
        self.dir_link(self.repo / "skills" / "real", self.repo / "skills" / "alias")
        result = self.validate("alias")
        self.assertExit(result, 0)
        self.assertIn("PASS", result.stdout)

    def test_scripts_receive_no_bytecode_and_nothing_is_written(self) -> None:
        # Sibling imports would leave __pycache__ unless bytecode writing is off.
        skill = self.skill("alpha", validator="import helper\nhelper.run()\n")
        self.write(skill / "scripts" / "helper.py", "def run():\n    return None\n")
        before = {"repo": inventory(self.repo), "home": inventory(self.home)}
        self.assertExit(self.validate(), 0)
        self.assertExit(self.validate("--standalone"), 0)
        self.assertEqual(before, {"repo": inventory(self.repo), "home": inventory(self.home)})
        self.assertFalse(os.path.lexists(self.state))

    def test_installed_components_are_never_scanned_or_run(self) -> None:
        self.skill("alpha")
        installed = self.claude / "skills" / "installed"
        self.write(installed / "scripts" / "validate_skill.py", FAIL)
        result = self.validate()
        self.assertExit(result, 0)
        self.assertNotIn("installed", result.stdout)

    def test_spaces_and_non_ascii_in_paths(self) -> None:
        # TempTreeCase already uses a directory with a space and a non-ASCII character.
        self.skill("alpha")
        self.assertExit(self.validate(), 0)


if __name__ == "__main__":
    unittest.main()
