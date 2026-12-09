"""Each skill's own validator, run against a temporary copy of the skill.

Domain rules stay in the skills (ADR 0002). These tests pin the requirements the owner
cares about, so a validator that silently stops enforcing one is caught. Copies live in
a temporary directory; the repository is never modified.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import REPO_ROOT


class SkillValidatorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="validator ç ")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)

    def copy(self, skill: str) -> Path:
        dest = self.base / skill
        shutil.copytree(REPO_ROOT / "skills" / skill, dest, symlinks=True)
        return dest

    def validate(self, skill_dir: Path) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(skill_dir / "scripts/validate_skill.py")],
                              capture_output=True, text=True, timeout=60)

    def assertFails(self, skill_dir: Path, needle: str) -> None:
        result = self.validate(skill_dir)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(needle, result.stdout)

    def test_shipped_skills_pass_from_a_copy(self) -> None:
        for skill in ("aws-master", "azure-master", "terraform-master"):
            with self.subTest(skill=skill):
                result = self.validate(self.copy(skill))
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_agent_coverage_is_enforced_for_aws_and_azure(self) -> None:
        for skill, agent in (("aws-master", "aws-architect"), ("azure-master", "azure-architect")):
            with self.subTest(skill=skill):
                root = self.copy(skill)
                (root / "agents" / f"{agent}.md").unlink()
                self.assertFails(root, f"agents/{agent}.md")

    def test_nestjs_coverage_is_enforced_for_aws_and_azure(self) -> None:
        for skill in ("aws-master", "azure-master"):
            with self.subTest(skill=skill):
                root = self.copy(skill)
                ts = root / "references/languages/javascript-typescript.md"
                ts.write_text(re.sub("NestJS", "framework", ts.read_text(encoding="utf-8")),
                              encoding="utf-8")
                self.assertFails(root, "NestJS")

    def test_terraform_stays_provider_neutral(self) -> None:
        root = self.copy("terraform-master")
        skill_md = root / "SKILL.md"
        skill_md.write_text(skill_md.read_text(encoding="utf-8") + "\nUse `aws_s3_bucket`.\n",
                            encoding="utf-8")
        self.assertFails(root, "not provider agnostic")

    def test_terraform_reports_a_broken_internal_link(self) -> None:
        root = self.copy("terraform-master")
        (root / "references/modules.md").write_text(
            (root / "references/modules.md").read_text(encoding="utf-8") + "\n[x](missing.md)\n",
            encoding="utf-8")
        self.assertFails(root, "broken internal link")

    def test_terraform_accepts_quoted_review_dates(self) -> None:
        root = self.copy("terraform-master")
        ref = root / "references/modules.md"
        ref.write_text(re.sub(r"(?m)^last_reviewed: (\S+)$", r'last_reviewed: "\1"',
                              ref.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        result = self.validate(root)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_terraform_rejects_missing_review_date(self) -> None:
        root = self.copy("terraform-master")
        ref = root / "references/modules.md"
        ref.write_text(re.sub(r"(?m)^last_reviewed:.*\n", "", ref.read_text(encoding="utf-8")),
                       encoding="utf-8")
        self.assertFails(root, "last_reviewed")

    def test_terraform_ignores_review_date_inside_a_code_fence(self) -> None:
        root = self.copy("terraform-master")
        ref = root / "references/modules.md"
        ref.write_text(re.sub(r"(?m)^(last_reviewed:.*)$", "```\n\\1\n```",
                              ref.read_text(encoding="utf-8"), count=1), encoding="utf-8")
        self.assertFails(root, "last_reviewed")


if __name__ == "__main__":
    unittest.main()
