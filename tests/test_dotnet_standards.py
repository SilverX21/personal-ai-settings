"""Focused checks for the .NET standards and their Claude role cards."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1] / "skills" / "dotnet-master"


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class DotnetStandardsTests(unittest.TestCase):
    def test_logging_examples_omit_sensitive_fields(self):
        logging = read("SKILL.md").split("## Logging — Serilog", 1)[1].split("\n## ", 1)[0]
        self.assertIn("{PlayerId}", logging)
        examples = re.findall(r"```csharp\n(.*?)```", logging, re.DOTALL)
        self.assertTrue(examples)
        for example in examples:
            self.assertNotRegex(example, r"(?i)\b(email|password|token)\b")

    def test_logging_scope_carries_request_context(self):
        self.assertRegex(read("SKILL.md"), r"BeginScope\([^\n]*\{RequestId\}")

    def test_implementer_checks_project_versions(self):
        role = read("agents/dotnet-implementer.md")
        self.assertNotRegex(role, r"production-grade \.NET \d+")
        self.assertIn("TargetFramework", role)
        self.assertIn("LangVersion", role)

    def test_architect_service_uses_default_result(self):
        role = read("agents/dotnet-architect.md")
        self.assertIn("Task<ErrorOr<PlayerDto>>", role)
        self.assertIn("Task<ErrorOr<Guid>>", role)
        self.assertNotIn("Task<Result<", role)

    def test_guidance_preserves_existing_error_contracts(self):
        for path in ("SKILL.md", "references/error-handling.md"):
            with self.subTest(path=path):
                guidance = read(path)
                self.assertIn("existing error contract", guidance)
                self.assertIn("ErrorOr", guidance)
                self.assertIn("Result<T>", guidance)
                self.assertNotRegex(
                    guidance,
                    r"expected/business failures return `ErrorOr`|Use `ErrorOr<T>` end-to-end|"
                    r"delete the hand-rolled one|No custom exceptions for domain errors",
                )
        self.assertNotIn("Custom exceptions defined for domain errors", read("agents/dotnet-architect.md"))

    def test_existing_api_error_shapes_are_preserved(self):
        for path in ("SKILL.md", "agents/dotnet-implementer.md", "agents/dotnet-security.md",
                     "agents/dotnet-tester.md"):
            with self.subTest(path=path):
                self.assertNotRegex(
                    read(path),
                    r"Return `ProblemDetails` for errors|`ProblemDetails` only|"
                    r"`ProblemDetails`\s+for errors|malformed data returns `400` with `ProblemDetails`",
                )

    def test_dependency_free_result_example(self):
        examples = re.findall(r"```csharp\n(.*?)```", read("references/error-handling.md"), re.DOTALL)
        result, = [code for code in examples if "class Result<T>" in code or "struct Result<T>" in code]
        self.assertIn("sealed class Result<T>", result)
        self.assertNotIn("ErrorOr", result)
        self.assertNotIn("public Result(", result)
        for method in ("Ok", "Fail", "Match"):
            self.assertRegex(result, rf"public [^\n]+ {method}(?:<[^>]+>)?\(")

    def test_validation_does_not_require_one_library(self):
        self.assertIn("DataAnnotations", read("SKILL.md"))
        for path in ("SKILL.md", "references/antipatterns.md", "agents/dotnet-security.md"):
            with self.subTest(path=path):
                self.assertNotRegex(
                    read(path),
                    r"(?i)(use `?FluentValidation`? for input validation|"
                    r"always use FluentValidation|FluentValidation applied on every)",
                )

    def test_documented_skill_matches_agent_preloads(self):
        docs = read("README.md")
        self.assertIn("~/.claude/skills/dotnet-master", docs)
        self.assertNotIn("promoted to a plugin", docs)
        agents = list((ROOT / "agents").glob("dotnet-*.md"))
        self.assertEqual(len(agents), 5)
        for agent in agents:
            header = agent.read_text(encoding="utf-8").split("---", 2)[1]
            self.assertRegex(header, r"(?m)^skills:\n  - dotnet-master$")

    def test_reference_index_matches_files(self):
        index = read("SKILL.md").split("## References\n", 1)[1]
        indexed = set(re.findall(r"references/[\w-]+\.md", index))
        self.assertEqual(indexed, {p.relative_to(ROOT).as_posix() for p in (ROOT / "references").glob("*.md")})
