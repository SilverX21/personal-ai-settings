"""`manage.py validate --standalone`: each skill checked as a lone copy.

Fixtures cover each finding kind, plus the three known architectural exceptions
(ADR 0002 and the roadmap): they must be reported as known, and a *new* problem in the
same skill must still fail.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from aisettings import standalone as checks
from tests.support import REPO_ROOT, TempTreeCase

MANAGE = REPO_ROOT / "tools" / "manage.py"


class StandaloneTest(TempTreeCase):
    def standalone(self, *args: str, repo: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(MANAGE), "validate", "--standalone", "--repo",
                               str(repo or self.repo), *args],
                              capture_output=True, text=True, timeout=120)

    def lines(self, result: subprocess.CompletedProcess, skill: str) -> list[str]:
        return [ln for ln in result.stdout.splitlines() if skill in ln and "standalone" in ln]

    def assertFlagged(self, result: subprocess.CompletedProcess, needle: str) -> None:
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("FAIL", result.stdout)
        self.assertIn(needle, result.stdout)

    def test_clean_skill_passes(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "ref.md", "# Ref\n\nSee [home](SKILL.md), [web](https://example.com), "
                   "[anchor](#top).\n")
        result = self.standalone()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(any("PASS" in ln for ln in self.lines(result, "alpha")), result.stdout)

    def test_missing_skill_md_and_name_mismatch(self) -> None:
        (self.repo / "skills" / "alpha").mkdir(parents=True)
        self.write(self.repo / "skills" / "alpha" / "note.md", "x\n")
        self.assertFlagged(self.standalone(), "SKILL.md")
        self.write(self.repo / "skills" / "alpha" / "SKILL.md", "---\nname: other\ndescription: d\n---\n")
        self.assertFlagged(self.standalone(), "name")

    def test_missing_description_is_flagged(self) -> None:
        self.write(self.repo / "skills" / "alpha" / "SKILL.md", "---\nname: alpha\n---\nbody\n")
        self.assertFlagged(self.standalone(), "description")

    def test_link_leaving_the_skill_is_flagged(self) -> None:
        skill = self.make_skill("alpha")
        self.write(self.repo / "docs.md", "x\n")
        self.write(skill / "ref.md", "[outside](../../docs.md)\n")
        self.assertFlagged(self.standalone(), "../../docs.md")

    def test_broken_internal_link_is_flagged(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "ref.md", "[gone](missing.md#section)\n")
        self.assertFlagged(self.standalone(), "missing.md")

    def test_links_inside_code_fences_are_ignored(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "ref.md", "```md\n[example](nowhere.md)\n```\n")
        self.assertEqual(self.standalone().returncode, 0)

    def test_machine_specific_paths_are_flagged(self) -> None:
        skill = self.make_skill("alpha")
        for text in ("/Users/someone/project/x", "/home/someone/project/x", "C:\\Users\\someone\\x"):
            with self.subTest(text=text):
                self.write(skill / "ref.md", f"see {text}\n")
                self.assertFlagged(self.standalone(), "machine-specific")

    def test_escaping_and_dangling_symlinks_are_flagged(self) -> None:
        self.require_symlinks()
        skill = self.make_skill("alpha")
        outside = self.write(self.repo / "shared.md", "x\n")
        os.symlink(outside, skill / "linked.md")
        self.assertFlagged(self.standalone(), "linked.md")
        (skill / "linked.md").unlink()
        os.symlink("nowhere.md", skill / "dangling.md")
        self.assertFlagged(self.standalone(), "dangling.md")

    def test_internal_symlink_is_accepted(self) -> None:
        self.require_symlinks()
        skill = self.make_skill("alpha")
        self.write(skill / "real.md", "x\n")
        os.symlink("real.md", skill / "alias.md")
        self.assertEqual(self.standalone().returncode, 0)

    def test_dependency_on_a_root_agent_is_flagged_unless_bundled(self) -> None:
        self.make_agent("helper-agent")
        skill = self.make_skill("alpha", body="Launch the `helper-agent` subagent.\n")
        self.assertFlagged(self.standalone(), "helper-agent")
        self.write(skill / "agents" / "helper-agent.md", "---\nname: helper-agent\n---\nbody\n")
        self.assertEqual(self.standalone().returncode, 0)

    def test_validator_that_needs_the_repository_is_flagged(self) -> None:
        skill = self.make_skill("alpha")
        self.write(self.repo / "marker", "x\n")
        self.write(skill / "scripts" / "validate_skill.py",
                   "import sys\nfrom pathlib import Path\n"
                   "sys.exit(0 if (Path(__file__).resolve().parents[3] / 'marker').exists() else 1)\n")
        result = self.standalone()
        self.assertFlagged(result, "validator")
        normal = subprocess.run([sys.executable, str(MANAGE), "validate", "--repo", str(self.repo)],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(normal.returncode, 0, normal.stdout)  # it only breaks once copied alone

    def test_skill_without_validator_has_its_validator_rerun_skipped(self) -> None:
        self.make_skill("alpha")
        result = self.standalone()
        self.assertEqual(result.returncode, 0)
        self.assertIn("SKIP", result.stdout)

    def test_unquoted_root_agent_names_are_flagged_unless_bundled(self) -> None:
        self.make_agent("helper-agent")
        skill = self.make_skill("alpha", body="Launch helper-agent, then helper-agent again.\n")
        result = self.standalone()
        self.assertFlagged(result, "helper-agent")
        self.assertEqual(result.stdout.count("uses `helper-agent`"), 1, result.stdout)  # one finding per name
        self.write(skill / "agents" / "helper-agent.md", "---\nname: helper-agent\n---\nbody\n")
        self.assertEqual(self.standalone().returncode, 0)

    def test_root_agent_detection_matches_whole_names_only(self) -> None:
        self.make_agent("helper")
        self.make_skill("alpha", body="Use helper-agent, my-helper and helper_agent, but not the word helpers.\n")
        self.assertEqual(self.standalone().returncode, 0)

    def test_root_agent_names_next_to_punctuation_and_paths_are_found(self) -> None:
        self.make_agent("helper")
        skill = self.make_skill("alpha")
        for text in ("(helper)", "helper.", "see agents/helper.md", "**helper**", "helper:"):
            with self.subTest(text=text):
                self.write(skill / "ref.md", f"{text}\n")
                self.assertFlagged(self.standalone(), "helper")

    # --- Python package dependencies (ADR 0002: required dependencies are explicit)

    def test_undeclared_third_party_import_is_flagged(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "scripts" / "tool.py", "import requests\nfrom yaml import safe_load\n")
        result = self.standalone()
        self.assertFlagged(result, "`requests`")
        self.assertIn("`yaml`", result.stdout)
        self.assertIn("scripts/tool.py:1", result.stdout)

    def test_import_declared_under_requirements_is_accepted(self) -> None:
        skill = self.make_skill("alpha", body="# Alpha\n\n## Requirements\n\n"
                                              "- `requests` (HTTP client)\n- `yaml`, from PyYAML\n\n## Usage\n\nRun it.\n")
        self.write(skill / "scripts" / "tool.py", "import requests\nimport yaml.constructor\n")
        result = self.standalone()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_name_outside_the_requirements_section_does_not_declare_it(self) -> None:
        skill = self.make_skill("alpha", body="## Usage\n\nCalls `requests`.\n\n## Requirements\n\nNone.\n")
        self.write(skill / "scripts" / "tool.py", "import requests\n")
        self.assertFlagged(self.standalone(), "`requests`")

    def test_stdlib_relative_and_bundled_imports_are_accepted(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "scripts" / "tool.py",
                   "from __future__ import annotations\nimport os, json\nfrom . import sibling\n"
                   "import helpers\nimport pkg.sub\n")
        self.write(skill / "scripts" / "helpers.py", "X = 1\n")
        self.write(skill / "scripts" / "pkg" / "__init__.py", "")
        result = self.standalone()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_unparseable_python_is_skipped_without_crashing(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "broken.py", "def (:\n")
        self.write(skill / "nul.py", "import os\x00\n")  # ValueError, not SyntaxError, before Python 3.12
        self.assertEqual(self.findings(skill), [])

    def test_undeclared_import_has_its_own_kind(self) -> None:
        skill = self.make_skill("alpha")
        self.write(skill / "tool.py", "import requests\nimport requests\n")
        found = self.findings(skill)
        self.assertEqual([(f.kind, f.subject) for f in found],
                         [(checks.Kind.UNDECLARED_DEPENDENCY, "requests")])  # one finding per module

    # --- finding kinds (typed, so a typo cannot silently bypass a known exception)

    def findings(self, skill: Path):
        return checks.check_skill(skill, self.repo)

    def test_skill_md_problems_have_their_own_kind(self) -> None:
        skill = self.repo / "skills" / "alpha"
        skill.mkdir(parents=True)
        self.assertEqual({f.kind for f in self.findings(skill)}, {checks.Kind.MISSING_FILE})
        self.write(skill / "SKILL.md", "no frontmatter\n")
        self.assertEqual({f.kind for f in self.findings(skill)}, {checks.Kind.SKILL_MD})
        self.write(skill / "SKILL.md", "---\nname: other\n---\n")
        found = self.findings(skill)
        self.assertEqual({f.kind for f in found}, {checks.Kind.SKILL_MD})
        self.assertEqual(len(found), 2, found)  # name mismatch and missing description

    def test_every_finding_kind_is_a_declared_kind(self) -> None:
        self.make_agent("helper-agent")
        skill = self.make_skill("alpha", body="Launch helper-agent. [x](missing.md) [y](../../out.md)\n/Users/bob/x\n")
        found = self.findings(skill)
        self.assertEqual({f.kind for f in found},
                         {checks.Kind.ROOT_AGENT, checks.Kind.BROKEN_LINK,
                          checks.Kind.EXTERNAL_REFERENCE, checks.Kind.MACHINE_PATH})
        for finding in found:
            self.assertIsInstance(finding.kind, checks.Kind)

    def test_declared_kinds_are_the_documented_set(self) -> None:
        self.assertEqual({k.value for k in checks.Kind},
                         {"missing-file", "skill-md", "symlink", "broken-link", "external-reference",
                          "machine-path", "root-agent", "undeclared-dependency"})

    def test_known_exceptions_use_declared_kinds(self) -> None:
        for _skill, kind, _subject in checks.KNOWN_EXCEPTIONS:
            self.assertIsInstance(kind, checks.Kind)

    # --- known exceptions -------------------------------------------------------

    def test_known_exceptions_live_in_a_data_file_not_in_code(self) -> None:
        self.assertTrue(checks.EXCEPTIONS_FILE.is_file())
        self.assertTrue(checks.KNOWN_EXCEPTIONS)
        source = Path(checks.__file__).read_text(encoding="utf-8")
        for skill in {skill for skill, _kind, _subject in checks.KNOWN_EXCEPTIONS}:
            self.assertNotIn(skill, source)

    def test_exceptions_file_with_an_unknown_kind_fails_fast(self) -> None:
        path = self.write(self.repo / "exceptions.json", json.dumps(
            [{"skill": "a", "kind": "no-such-kind", "subject": "s", "reason": "r"}]))
        with self.assertRaises(ValueError):
            checks.load_exceptions(path)

    def test_exceptions_file_entry_without_a_reason_fails_fast(self) -> None:
        path = self.write(self.repo / "exceptions.json", json.dumps(
            [{"skill": "a", "kind": "root-agent", "subject": "s"}]))
        with self.assertRaises(ValueError):
            checks.load_exceptions(path)

    def test_exceptions_file_loads_typed_keys(self) -> None:
        path = self.write(self.repo / "exceptions.json", json.dumps(
            [{"skill": "a", "kind": "root-agent", "subject": "s", "reason": "r"}]))
        self.assertEqual(checks.load_exceptions(path), {("a", checks.Kind.ROOT_AGENT, "s"): "r"})


    def test_known_exceptions_are_reported_as_known_warnings(self) -> None:
        self.make_agent("plan-explorer")
        self.make_skill("plan-master", body="Launch the `plan-explorer` subagent.\n")
        travel = self.make_skill("travel-partner")
        self.write(travel / "SKILL.md",
                   "---\nname: travel-partner\ndescription: d\n---\nSee /Users/nunoaraujo/iCliGo/CLAUDE.md\n")
        dotnet = self.make_skill("dotnet-master")
        self.write(dotnet / "README.md", "[policy](../../claude/model-policy.md)\n")
        self.write(self.repo / "claude" / "model-policy.md", "x\n")
        result = self.standalone()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for skill in ("plan-master", "travel-partner", "dotnet-master"):
            with self.subTest(skill=skill):
                self.assertTrue(any("WARN" in ln and "known exception" in ln
                                    for ln in self.lines(result, skill)), result.stdout)

    def test_a_new_problem_in_an_exception_skill_still_fails(self) -> None:
        travel = self.make_skill("travel-partner")
        self.write(travel / "SKILL.md",
                   "---\nname: travel-partner\ndescription: d\n---\nSee /Users/nunoaraujo/iCliGo/CLAUDE.md\n")
        self.write(travel / "extra.md", "also /Users/someone/else/file\n")
        self.assertFlagged(self.standalone(), "extra.md")

    def test_a_second_machine_path_in_the_exception_file_still_fails(self) -> None:
        travel = self.make_skill("travel-partner")
        self.write(travel / "SKILL.md",
                   "---\nname: travel-partner\ndescription: d\n---\n"
                   "See /Users/nunoaraujo/iCliGo/CLAUDE.md\nand also /Users/someone/else/file\n")
        result = self.standalone()
        self.assertFlagged(result, "/Users/someone/else/file")
        self.assertTrue(any("known exception" in ln and "iCliGo" in ln for ln in self.lines(result, "travel-partner")),
                        result.stdout)

    def test_the_same_known_path_repeated_stays_a_single_known_exception(self) -> None:
        travel = self.make_skill("travel-partner")
        self.write(travel / "SKILL.md",
                   "---\nname: travel-partner\ndescription: d\n---\n"
                   "See /Users/nunoaraujo/iCliGo/CLAUDE.md and `/Users/nunoaraujo/iCliGo/CLAUDE.md`.\n")
        result = self.standalone()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_real_repository_has_only_known_exceptions(self) -> None:
        result = self.standalone(repo=REPO_ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse([ln for ln in result.stdout.splitlines() if ln.startswith("FAIL")], result.stdout)
        for skill in ("plan-master", "travel-partner", "dotnet-master"):
            with self.subTest(skill=skill):
                self.assertTrue(any("known exception" in ln for ln in self.lines(result, skill)),
                                result.stdout)
        for skill in ("aws-master", "azure-master", "terraform-master"):
            with self.subTest(skill=skill):
                self.assertFalse(any("known exception" in ln for ln in self.lines(result, skill)),
                                 result.stdout)


if __name__ == "__main__":
    unittest.main()
