"""CLI tests using isolated settings, project and Claude roots."""

from hashlib import sha256
import concurrent.futures
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1] / "tools"
DOTNET = "guidance/dotnet-master/references/error-handling.md"
AZURE = "guidance/azure-master/references/networking.md"


class GuidanceFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.settings = self.root / "settings repo"
        self.project = self.root / "sample project"
        self.project.mkdir()
        self.profile = self.root / "profile"
        (self.profile / "skills").mkdir(parents=True)
        shutil.copytree(TOOLS, self.settings / "tools")
        for path in (DOTNET, AZURE):
            skill = path.split("/")[1]
            folder = self.settings / "skills" / skill
            (folder / "references").mkdir(parents=True)
            (folder / "SKILL.md").write_text(skill)
            (self.profile / "skills" / skill).symlink_to(folder)
            (folder / "references" / Path(path).name).write_text(skill)
            (self.project / path).parent.mkdir(parents=True)
            (self.project / path).write_text(skill)

    def check(self, code, *args):
        return self.run_cli("check", code, *args)

    def plan(self, code, *args):
        return self.run_cli("plan", code, *args)

    def run_cli(self, command, code, *args):
        before = self.inventory()
        result = subprocess.run(
            [sys.executable, "-IB", self.settings / "tools/project_guidance.py",
             command, self.project, *args],
            env=dict(os.environ, CLAUDE_CONFIG_DIR=str(self.profile)),
            cwd=self.root, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(self.inventory(), before)
        self.assertEqual(result.returncode, code, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def inventory(self):
        return {p: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.lstat().st_size)
                for p in self.root.rglob("*")}

    def setup_instructions(self):
        for name in ("AGENTS.md", "CLAUDE.md"):
            template = (self.settings / "tools/guidance" / (name + ".in")).read_text()
            (self.project / name).write_text(template.format(
                skill=self.settings / "skills/dotnet-master/SKILL.md"))

    def baseline(self):
        expected = {name: sha256((self.project / name).read_bytes()).hexdigest()
                    for name in ("AGENTS.md", "CLAUDE.md", DOTNET, AZURE)}
        path = self.root / "trial.json"
        path.write_text(json.dumps({"expected": expected}))
        return ["--baseline", path, "--sha256", sha256(path.read_bytes()).hexdigest()]


class GuidanceTests(GuidanceFixture):
    def test_missing_instructions_are_reported_without_creating_them(self):
        output = self.check(1)
        self.assertIn("missing  AGENTS.md", output)
        self.assertIn("missing  CLAUDE.md", output)
        self.assertIn("current  " + AZURE, output)

    def test_move_and_source_update_are_stale_but_local_edits_are_conflicts(self):
        self.setup_instructions()
        args = self.baseline()
        self.assertIn("current  AGENTS.md", self.check(0, *args))
        self.settings = self.settings.rename(self.root / "moved checkout")
        for link in (self.profile / "skills").iterdir():
            link.unlink()
            link.symlink_to(self.settings / "skills" / link.name)
        (self.settings / "skills/dotnet-master/references/error-handling.md").write_text("new")
        output = self.check(1, *args)
        self.assertIn("stale  AGENTS.md", output)
        self.assertIn("stale  " + DOTNET, output)
        (self.project / DOTNET).write_text("private change")
        output = self.check(2, *args)
        self.assertIn("locally changed  " + DOTNET, output)
        self.assertNotIn("private change", output)
        self.assertIn("unknown  " + DOTNET, self.check(2))

    def test_untrusted_or_incomplete_baseline_fails_closed(self):
        self.setup_instructions()
        args = self.baseline()
        args[1].write_text('{"expected": {}}')
        self.assertIn("baseline", self.check(2, *args))
        args[-1] = sha256(args[1].read_bytes()).hexdigest()
        self.assertIn("baseline", self.check(2, *args))
        args[1].unlink()
        self.assertIn("baseline", self.check(2, *args))

    def test_project_symlinks_and_special_files_are_blocked(self):
        self.setup_instructions()
        outside = self.root / "elsewhere"
        (self.project / "guidance").rename(outside)
        (self.project / "guidance").symlink_to(outside)
        file = self.project / "AGENTS.md"
        file.rename(self.root / "original")
        file.symlink_to(self.root / "original")
        output = self.check(2)
        for name in (DOTNET, AZURE, "AGENTS.md"):
            self.assertIn("unsafe  " + name, output)
        file.unlink()
        file.mkdir()
        self.assertIn("unsafe  AGENTS.md", self.check(2))

    def test_broken_and_wrong_claude_links(self):
        self.setup_instructions()
        for skill in ("dotnet-master", "azure-master"):
            link = self.profile / "skills" / skill
            link.unlink()
            link.symlink_to(self.root / "missing" if skill == "dotnet-master" else self.project)
        output = self.check(2)
        for skill in ("dotnet-master", "azure-master"):
            self.assertIn("invalid link  " + skill, output)

    def test_incomplete_or_linked_source_is_not_project_drift(self):
        self.setup_instructions()
        source = self.settings / "skills/dotnet-master/SKILL.md"
        source.unlink()
        self.assertIn("source", self.check(2))
        source.symlink_to(self.project / "CLAUDE.md")
        self.assertIn("source", self.check(2))

    def test_missing_or_symlinked_project_is_not_an_empty_project(self):
        original = self.project
        self.project = self.root / "alias"
        self.assertIn("project root", self.check(2))
        self.project.symlink_to(original)
        self.assertIn("project root", self.check(2))

    def test_duplicate_baseline_entries_are_ambiguous(self):
        self.setup_instructions()
        args = self.baseline()
        data = args[1].read_text()
        args[1].write_text('{"expected": {}, ' + data[1:])
        args[-1] = sha256(args[1].read_bytes()).hexdigest()
        self.assertIn("invalid baseline", self.check(2, *args))

    def test_hardlinked_file_and_fifo_are_unsafe(self):
        self.setup_instructions()
        os.link(self.project / "CLAUDE.md", self.root / "other")
        (self.project / AZURE).unlink()
        os.mkfifo(self.project / AZURE)
        output = self.check(2)
        self.assertIn("unsafe  CLAUDE.md", output)
        self.assertIn("unsafe  " + AZURE, output)

    def test_plan_previews_only_the_stale_reference(self):
        self.setup_instructions()
        args = self.baseline()
        source = self.settings / "skills/dotnet-master/references/error-handling.md"
        source.write_text("updated guidance")
        output = self.plan(1, *args)
        self.assertEqual(output, self.plan(1, *args))
        self.assertIn(str(self.project), output)
        self.assertIn(args[-1], output)
        self.assertIn("unbound", output)
        self.assertIn("update  " + DOTNET, output)
        self.assertIn(sha256((self.project / DOTNET).read_bytes()).hexdigest(), output)
        self.assertIn(sha256(source.read_bytes()).hexdigest(), output)
        self.assertNotIn("updated guidance", output)
        self.assertEqual(output.count("keep  "), 3)
        self.assertIn("1 proposed", output)

    def test_plan_rejects_another_project_even_with_identical_files(self):
        self.setup_instructions()
        args = self.baseline()
        snapshot = json.loads(args[1].read_bytes())
        for project in (str(self.project), str(self.root / "other"), None):
            with self.subTest(project=project):
                snapshot["project_root"] = project
                args[1].write_text(json.dumps(snapshot))
                args[-1] = sha256(args[1].read_bytes()).hexdigest()
                if project == str(self.project):
                    output = self.plan(0, *args)
                    self.assertIn("project matched", output)
                    self.assertIn("0 proposed", output)
                else:
                    self.assertIn("invalid baseline", self.plan(2, *args))

    def test_plan_blocks_the_whole_batch_on_conflict(self):
        self.setup_instructions()
        args = self.baseline()
        (self.settings / "skills/azure-master/references/networking.md").write_text("new")
        (self.project / DOTNET).write_text("local edits")
        output = self.plan(2, *args)
        self.assertIn("review  " + DOTNET + " (locally changed)", output)
        self.assertIn("review  " + AZURE + " (stale)", output)
        self.assertIn("0 proposed (blocked)", output)
        self.assertNotIn("local edits", output)
        self.assertIn("(unknown)", self.plan(2))

    def test_plan_distinguishes_new_files_from_possible_local_deletions(self):
        self.assertIn("create  AGENTS.md", self.plan(1))
        self.setup_instructions()
        args = self.baseline()
        (self.project / "AGENTS.md").unlink()
        output = self.plan(2, *args)
        self.assertIn("review  AGENTS.md (missing)", output)
        self.assertIn("0 proposed (blocked)", output)
        self.assertIn("missing  AGENTS.md", self.check(1, *args))

    def test_invalid_link_or_unsafe_path_blocks_other_creations(self):
        link = self.profile / "skills/azure-master"
        link.unlink()
        self.assertIn("0 proposed (blocked)", self.plan(2))
        link.symlink_to(self.settings / "skills/azure-master")
        (self.project / "CLAUDE.md").symlink_to(self.root / "missing")
        output = self.plan(2)
        self.assertIn("review  CLAUDE.md (unsafe)", output)
        self.assertNotIn("create  ", output)

    def test_plan_cannot_print_fake_actions_from_a_project_name(self):
        self.project = self.project.rename(self.root / "sample\nupdate  fake")
        self.assertNotIn("\nupdate  fake", self.plan(1))


@unittest.skipUnless(os.name == "posix", "requires POSIX")
class AdoptionFixture(GuidanceFixture):
    def setUp(self):
        super().setUp()
        self.home = self.root / "isolated home"
        self.home.mkdir(mode=0o700)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(HOME=str(self.home), CLAUDE_CONFIG_DIR=str(self.profile),
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        self.git("init", "-q")
        self.setup_instructions()
        created = self.root / "created.jsonl"
        created.write_text("".join(json.dumps([str(p.relative_to(self.project)), p.stat().st_ino])
                                   + "\n" for p in self.project.rglob("*")
                                   if ".git" not in p.parts))
        self.args = [*self.baseline(), "--created", created, "--created-sha256",
                     sha256(created.read_bytes()).hexdigest(), "--manage", DOTNET]
        self.state = self.home / ".local/state/personal-ai-settings/projects"
        self.receipt = self.state / sha256(os.fsencode(self.project)).hexdigest() / "receipt.json"
        self.source = self.settings / "skills/dotnet-master/references/error-handling.md"
        self.source.write_text("new source")

    def git(self, *args):
        subprocess.run(["git", "-C", self.project, *args], env=self.env,
                       capture_output=True, check=True)

    def cli(self, *args, command="adopt"):
        before = self.project_inventory()
        result = subprocess.run(
            [sys.executable, "-IB", self.settings / "tools/project_guidance.py",
             command, self.project, *args], env=self.env, cwd=self.root,
            capture_output=True, text=True, timeout=15)
        self.assertEqual(before, self.project_inventory())
        self.assertNotIn("Traceback", result.stderr)
        return result

    def project_inventory(self):
        return {p: (p.lstat().st_ino, p.lstat().st_mtime_ns, p.lstat().st_mode,
                    sha256(p.read_bytes()).digest() if p.is_file() and not p.is_symlink() else None)
                for p in self.project.rglob("*")}

    def preview(self):
        result = self.cli(*self.args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("unbound", result.stdout)
        self.assertIn(DOTNET, result.stdout)
        self.assertNotIn("new source", result.stdout)
        self.assertFalse(self.state.exists())
        return result.stdout.split("--confirm ")[1].strip()

    def confirm(self):
        token = self.preview()
        result = self.cli(*self.args, "--confirm", token)
        self.assertEqual(result.returncode, 0, result.stderr)
        return token


class FreshFixture(AdoptionFixture):
    def setUp(self):
        super().setUp()
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "--allow-empty", "-qm", "fixture")
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=self.project,
                                       env=self.env, text=True).strip()
        self.pin = self.args[1]
        paths = [json.loads(line)[0] for line in self.args[5].read_text().splitlines()]

        def identity(path):
            info = path.lstat()
            return [info.st_dev, info.st_ino]

        self.record = dict(json.loads(self.pin.read_bytes()), project_root=str(self.project),
                           root_id=identity(self.project), git_dir=str(self.project / ".git"),
                           git_id=identity(self.project / ".git"), head=head, settings_head="a" * 40,
                           identities={n: identity(self.project / n) for n in paths},
                           modes={n: oct((self.project / n).stat().st_mode & 0o7777) for n in paths})
        self.args = ["--baseline", self.pin, "--sha256", "", "--fresh-review", "--manage", DOTNET]
        self.repin(self.record)

    def repin(self, record):
        self.pin.write_text(json.dumps(record) + "\n")
        self.args[3] = sha256(self.pin.read_bytes()).hexdigest()

    def preview(self):
        result = self.cli(*self.args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fresh-review", result.stdout)
        self.assertIn(self.args[3], result.stdout)
        self.assertNotIn("Creation SHA", result.stdout)
        self.assertFalse(self.state.exists())
        return result.stdout.split("--confirm ")[1].strip()


class FreshTests(FreshFixture):
    def test_review_followup_historical_route_rejects_fresh_inventory(self):
        created = self.root / "created.jsonl"
        args = [*self.args[:4], "--created", created, "--created-sha256",
                sha256(created.read_bytes()).hexdigest(), "--manage", DOTNET]
        self.assertEqual(self.cli(*args).returncode, 2)

    def test_review_followup_settings_diagnostic(self):
        result = self.cli(*self.args)
        self.assertIn("Reviewed settings HEAD " + "a" * 40 + " (current unavailable)", result.stdout)

    def test_fresh_receipt_and_existing_state(self):
        token = self.confirm()
        receipt = self.receipt.read_bytes()
        record = json.loads(receipt)
        self.assertEqual(record["schema"], 2)
        self.assertEqual(record["provenance"], "fresh-review")
        self.assertEqual(record["baseline_sha256"], self.args[3])
        self.assertNotIn("created_sha256", record)
        self.assertEqual(record["expected"], self.record["expected"])
        self.assertEqual(list(record["managed"]), [DOTNET])
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
        self.assertEqual(self.receipt.read_bytes(), receipt)
        for changes in ({"schema": 1}, {"created_sha256": "a" * 64}, {"provenance": "old"}):
            self.receipt.write_text(revised(dict(record, **changes)))
            self.assertEqual(self.cli("--receipt", command="check").returncode, 2)

    def test_fresh_requires_explicit_exclusive_evidence(self):
        self.preview()
        for args in (self.args[4:], self.args[:2] + self.args[4:], self.args[:4] + self.args[5:],
                     self.args + ["--created", self.pin], self.args + ["--created-sha256", "a" * 64],
                     self.args + ["--receipt"], self.args[:-1] + [AZURE]):
            self.assertEqual(self.cli(*args).returncode, 2)
        for command in ("check", "plan", "apply", "rollback"):
            self.assertEqual(self.cli("--fresh-review", command=command).returncode, 2)

    def test_fresh_rejects_re_pinned_invalid_records(self):
        self.preview()
        r = self.record
        for changes in ({"root_id": r["git_id"]}, {"git_id": r["root_id"]},
                        {"git_dir": str(self.project)}, {"project_root": str(self.root)},
                        {"extra": 0}, {"head": None}, {"settings_head": "bad"},
                        {"identities": dict(r["identities"], guidance=[True, 1])},
                        {"identities": dict(r["identities"], guidance=r["root_id"])},
                        {"modes": dict(r["modes"], guidance="0o700")},
                        {"modes": {}}, {"expected": dict(r["expected"], **{AZURE: "0" * 64})},
                        {"identities": dict(r["identities"], **{"../escape": [1, 2]})}):
            with self.subTest(changes=list(changes)):
                self.repin(dict(r, **changes))
                self.assertEqual(self.cli(*self.args).returncode, 2)
        self.pin.write_text('{"head":"bad",' + json.dumps(r)[1:])
        self.args[3] = sha256(self.pin.read_bytes()).hexdigest()
        self.assertEqual(self.cli(*self.args).returncode, 2)

    def test_fresh_rechecks_pin_source_and_observed_bytes(self):
        token = self.preview()
        def refused():
            self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
            self.assertFalse(self.receipt.exists())
        self.pin.write_bytes(self.pin.read_bytes() + b" ")
        refused()
        self.repin(dict(self.record, settings_head="b" * 40))
        refused()
        self.repin(self.record)
        for path in (self.source, self.project / AZURE, self.project / DOTNET):
            data = path.read_bytes()
            path.write_bytes(data + b"!")
            refused()
            path.write_bytes(data)
        self.git("add", "CLAUDE.md")
        refused()

    def test_fresh_rechecks_modes_identities_and_links(self):
        token = self.preview()
        path = self.project / AZURE
        for item in (path, path.parent):
            mode = item.stat().st_mode
            item.chmod(mode ^ 0o020)
            self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
            item.chmod(mode)
        saved = path.rename(self.root / "saved")
        path.symlink_to(saved)
        self.assertEqual(self.cli(*self.args).returncode, 2)
        path.unlink()
        shutil.copy2(saved, path)
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)

    def test_fresh_requires_literal_flag_and_physical_evidence_path(self):
        self.preview()
        for index, value in ((4, "--fresh"), (1, self.home / ".." / self.pin.name)):
            with self.subTest(index=index):
                args = self.args.copy()
                args[index] = value
                self.assertEqual(self.cli(*args).returncode, 2)

    def test_fresh_wrong_worktree_and_unsafe_evidence(self):
        self.preview()
        other = self.root / "other"
        self.git("worktree", "add", "--detach", str(other))
        for name in self.record["expected"]:
            (other / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.project / name, other / name)
        original = self.project
        self.project = other
        self.assertEqual(self.cli(*self.args).returncode, 2)
        self.project = original
        self.pin.symlink_to(self.pin.rename(self.root / "moved"))
        self.assertEqual(self.cli(*self.args).returncode, 2)


def revised(record):
    record.pop("revision")
    record["revision"] = sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return json.dumps(record)


class AdoptionTests(AdoptionFixture):
    def test_adoption_records_only_explicit_file_at_deployed_hash(self):
        token = self.preview()
        result = self.cli(*self.args, "--confirm", token)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = json.loads(self.receipt.read_bytes())
        self.assertEqual(self.receipt.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.receipt.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(data["project_root"], str(self.project))
        self.assertEqual(list(data["managed"]), [DOTNET])
        self.assertEqual(data["expected"], json.loads(self.args[1].read_bytes())["expected"])
        self.assertEqual(data["managed"][DOTNET]["sha256"], sha256(b"dotnet-master").hexdigest())
        self.assertNotIn("protected", data)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 1)
        plan = self.cli("--receipt", command="plan")
        self.assertEqual(plan.returncode, 1, plan.stderr)
        self.assertIn("update  " + DOTNET, plan.stdout)

    def test_receipt_rejects_replaced_root_and_copied_receipt(self):
        self.confirm()
        old = self.project.rename(self.root / "old")
        self.project.mkdir()
        for item in old.iterdir():
            item.rename(self.project / item.name)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 2)

    def test_clone_and_linked_worktree_cannot_use_another_receipt(self):
        self.confirm()
        original = self.project
        clone = self.root / "clone"
        other = self.root / "linked"
        self.git("clone", "--no-local", str(original), str(clone))
        self.git("worktree", "add", "--orphan", "-b", "isolated", str(other))
        for path in (clone, other):
            self.project = path
            for name in (DOTNET, AZURE, "AGENTS.md", "CLAUDE.md"):
                (path / name).parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(original / name, path / name)
            copied = self.state / sha256(os.fsencode(path)).hexdigest() / "receipt.json"
            copied.parent.mkdir(mode=0o700)
            shutil.copy(self.receipt, copied)
            self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)
            self.assertEqual(self.cli(*self.args).returncode, 2)

    def test_confirmation_rechecks_source_inventory_and_git_index(self):
        token = self.preview()
        confirm = [*self.args, "--confirm", token]
        self.source.write_text("changed")
        self.assertEqual(self.cli(*confirm).returncode, 2)
        self.source.write_text("new source")
        self.git("add", "AGENTS.md")
        self.assertEqual(self.cli(*confirm).returncode, 2)
        self.assertFalse(self.receipt.exists())

    def test_missing_tampered_duplicate_and_wrong_evidence(self):
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.cli(*self.args[:-1], AZURE).returncode, 2)
        created = self.args[5]
        created.write_bytes(created.read_bytes() * 2)
        self.assertEqual(self.cli(*self.args).returncode, 2)
        self.args[7] = sha256(created.read_bytes()).hexdigest()
        self.assertEqual(self.cli(*self.args).returncode, 2)
        created.unlink()
        self.assertEqual(self.cli(*self.args).returncode, 2)
        self.assertFalse(self.state.exists())

    def test_only_one_concurrent_attempt_can_publish(self):
        token = self.preview()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(self.cli, *self.args, "--confirm", token) for _ in range(2)]
        self.assertEqual(sorted(job.result().returncode for job in jobs), [0, 2])
        original = self.receipt.read_bytes()
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
        self.assertEqual(self.receipt.read_bytes(), original)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 1)

    def test_receipt_rejects_duplicate_keys_insecure_mode_and_unknown_schema(self):
        self.confirm()
        text = self.receipt.read_text()
        self.receipt.write_text('{"schema": 1,' + text[1:])
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)
        self.receipt.write_text(text)
        self.receipt.chmod(0o644)
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)
        self.receipt.chmod(0o600)
        self.receipt.write_text(text.replace('"schema": 1', '"schema": 9'))
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)

    def test_state_symlink_and_insecure_directory_block_writes(self):
        token = self.preview()
        link = self.home / ".local"
        link.symlink_to(self.project)
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
        link.unlink()
        self.state.mkdir(parents=True)
        self.state.chmod(0o777)
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
        self.assertFalse(self.receipt.exists())

    def test_receipt_does_not_authorize_unmanaged_updates(self):
        self.confirm()
        (self.settings / "skills/azure-master/references/networking.md").write_text("new")
        output = self.cli("--receipt", command="plan")
        self.assertNotIn("update  " + AZURE, output.stdout)
        self.assertIn("observe  " + AZURE, output.stdout)

    def test_receipt_requires_complete_evidence_even_with_recomputed_revision(self):
        self.confirm()
        record = json.loads(self.receipt.read_bytes())
        del record["created_sha256"]
        del record["revision"]
        digest = sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode())
        record["revision"] = digest.hexdigest()
        self.receipt.write_text(json.dumps(record))
        self.assertEqual(self.cli("--receipt", command="check").returncode, 2)

    def test_receipt_rechecks_index_before_proposing_updates(self):
        self.confirm()
        self.git("add", DOTNET)
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)

    def test_receipt_blocks_replaced_file_and_link(self):
        self.confirm()
        target = self.project / DOTNET
        original = self.root / "original"
        target.rename(original)
        shutil.copy(original, target)
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)
        target.unlink()
        target.symlink_to(original)
        self.assertEqual(self.cli("--receipt", command="plan").returncode, 2)

    def test_external_baseline_cannot_be_combined_with_receipt(self):
        self.confirm()
        self.assertEqual(self.cli("--receipt", *self.args[:4], command="check").returncode, 2)

    def test_changed_evidence_after_preview_cannot_create_a_receipt(self):
        token = self.preview()
        (self.project / AZURE).write_text("local change")
        result = self.cli(*self.args, "--confirm", token)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(self.state.exists())

    def test_interrupted_publication_preserves_state_and_explains_blocker(self):
        token = self.preview()
        for directory in (self.state.parent, self.state, self.receipt.parent):
            directory.mkdir(mode=0o700, parents=True)
        pending = self.receipt.with_name("receipt.pending")
        pending.write_text("partial")
        result = self.cli(*self.args, "--confirm", token)
        self.assertEqual(result.returncode, 2)
        self.assertIn("existing state requires review", result.stderr)
        self.assertFalse(self.receipt.exists())
        self.assertEqual(pending.read_text(), "partial")
        self.assertEqual(self.cli("--receipt", command="check").returncode, 2)

    def test_confirmation_rejects_nonphysical_project_path(self):
        token = self.preview()
        original = self.project
        alias = self.root / "alias"
        folder = self.root / "projects"
        folder.mkdir()
        original.rename(folder / original.name)
        alias.symlink_to(folder)
        self.project = alias / original.name
        self.assertEqual(self.cli(*self.args, "--confirm", token).returncode, 2)
        self.assertEqual(self.cli(*self.args).returncode, 2)
        self.assertFalse(self.state.exists())

@unittest.skipUnless(os.name == "posix", "requires POSIX")
class TransactionFixture(AdoptionFixture):
    def setUp(self):
        super().setUp()
        self.target = self.project / DOTNET
        self.original = self.target.read_bytes()
        self.confirm()

    def token(self, action):
        result = self.cli(command=action)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(DOTNET, result.stdout)
        return result.stdout.split("--confirm ")[1].strip()

    def execute(self, action, token, code=0):
        before = self.project_inventory()
        result = subprocess.run(
            [sys.executable, "-IB", self.settings / "tools/project_guidance.py",
             action, self.project, "--confirm", token],
            env=self.env, cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, code, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        after = self.project_inventory()
        for path in (self.target, self.target.parent):
            before.pop(path, None)
            after.pop(path, None)
        self.assertEqual(before, after)
        return result

    def interrupt(self, action, point, extra=""):
        token = self.token(action)
        script = self.settings / "tools/project_guidance.py"
        original = script.read_text()
        anchor = "        " + point + "\n"
        self.assertEqual(original.count(anchor), 1)
        script.write_text(original.replace(anchor, anchor + extra + "        os._exit(73)\n"))
        try:
            self.execute(action, token, 73)
        finally:
            script.write_text(original)


class FreshTransactionTests(TransactionFixture, FreshFixture):
    def test_fresh_recovery_and_round_trip_without_evidence_file(self):
        self.pin.unlink()
        self.interrupt("apply", 'publish(tx, "stage", parent)')
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        for action in ("apply", "rollback"):
            self.execute(action, self.token(action))
            record = json.loads(self.receipt.read_bytes())
            self.assertEqual(record["provenance"], "fresh-review")
            self.assertEqual(record["baseline_sha256"], self.args[3])
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_review_followup_malformed_backup_receipt(self):
        self.execute("apply", self.token("apply"))
        tx = json.loads(self.receipt.read_bytes())["transaction"]["id"]
        (self.receipt.parent / tx / "before.json").write_text("[]")
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_fresh_recovery_rejects_changed_provenance(self):
        self.interrupt("apply", 'publish(tx, "stage", parent)')
        pending = self.receipt.with_name("pending.json")
        record = json.loads(pending.read_bytes())
        record["baseline_sha256"] = "0" * 64
        pending.write_text(revised(record))
        self.assertEqual(self.cli(command="rollback").returncode, 2)
        self.assertTrue(pending.exists())


class TransactionTests(TransactionFixture):
    def test_nested_repository_blocks_apply(self):
        token = self.token("apply")
        self.git("-C", "guidance", "init", "-q")
        self.git("-C", "guidance", "add", str(self.target))
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_case_alias_in_index_blocks_apply(self):
        alias = self.target.with_name("Error-Handling.md")
        self.target.rename(alias)
        self.git("add", str(alias))
        alias.rename(self.root / "moving")
        (self.root / "moving").rename(self.target)
        self.assertEqual(self.cli(command="apply").returncode, 2)
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "case alias")
        self.git("rm", "--cached", "--", str(alias))
        self.assertEqual(self.cli(command="apply").returncode, 2)

    def test_case_only_rename_blocks_receipt(self):
        self.target.rename(self.target.with_name("Error-Handling.md"))
        self.assertEqual(self.cli("--receipt", command="check").returncode, 2)

    def test_damaged_stage_blocks_gap_repair(self):
        self.interrupt("apply", 'os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)')
        stage, = self.receipt.parent.glob("tx-*/stage")
        stage.write_bytes(b"damaged")
        self.assertEqual(self.cli(command="rollback").returncode, 2)
        self.assertFalse(self.target.exists())
        self.assertTrue(self.receipt.with_name("pending.json").exists())

    def test_late_backup_damage_preserves_journal(self):
        token = self.token("apply")
        script = self.settings / "tools/project_guidance.py"
        anchor = '        os.replace("next.json", "receipt.json", src_dir_fd=tx, dst_dir_fd=directory)'
        original = script.read_text()
        self.assertEqual(original.count(anchor), 1)
        script.write_text(original.replace(anchor, anchor +
                          '\n        os.close(os.open("backup", os.O_WRONLY | os.O_TRUNC, dir_fd=tx))'))
        self.execute("apply", token, 2)
        self.assertTrue(self.receipt.with_name("pending.json").exists())
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_deleted_publication_requires_manual_review(self):
        self.interrupt("apply", 'publish(tx, "stage", parent)')
        self.target.unlink()
        self.assertEqual(self.cli(command="rollback").returncode, 2)
        self.assertTrue(self.receipt.with_name("pending.json").exists())

    def test_interrupted_withdrawal_checks_saved_copy(self):
        self.interrupt("apply", 'publish(tx, "stage", parent)')
        self.interrupt("rollback",
                       '    os.rename(TARGET, "withdrawn", src_dir_fd=parent, dst_dir_fd=tx)',
                       "    ")
        withdrawn, = self.receipt.parent.glob("tx-*/withdrawn")
        token = self.token("rollback")
        withdrawn.write_bytes(b"editor")
        self.execute("rollback", token, 2)
        self.assertTrue(self.receipt.with_name("pending.json").exists())
        self.assertFalse(self.target.exists())
        withdrawn.write_bytes(self.source.read_bytes())
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_late_save_preserves_journal(self):
        token = self.token("apply")
        script = self.settings / "tools/project_guidance.py"
        anchor = '        os.replace("next.json"'
        original = script.read_text()
        self.assertEqual(original.count(anchor), 1)
        script.write_text(original.replace(anchor,
                          '        (project / MANAGED).write_bytes(b"editor")\n' + anchor))
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), b"editor")
        self.assertTrue(self.receipt.with_name("pending.json").exists())
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_receipt_detects_manual_sync(self):
        self.target.write_bytes(self.source.read_bytes())
        for command in ("check", "plan"):
            with self.subTest(command=command):
                result = self.cli("--receipt", command=command)
                self.assertEqual(result.returncode, 2)
                self.assertIn("locally changed", result.stdout)
                self.assertEqual(self.cli(*self.args[:4], command=command).returncode, 0)

    def test_round_trip_restores_mode_and_content_and_repeated_runs_do_nothing(self):
        mode = self.target.stat().st_mode
        self.execute("apply", self.token("apply"))
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.target.stat().st_mode, mode)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 0)
        self.assertIn("no change", self.cli(command="apply").stdout)
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.target.stat().st_mode, mode)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 1)
        self.assertIn("no change", self.cli(command="rollback").stdout)

    def test_interruption_after_capture_restores_absent_destination(self):
        self.interrupt("apply", 'os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)')
        self.assertFalse(self.target.exists())
        self.assertEqual(self.cli(command="apply").returncode, 2)
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.cli("--receipt", command="check").returncode, 1)

    def test_interrupted_publication_restores_prior_generation(self):
        self.interrupt("apply", 'publish(tx, "stage", parent)')
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertIn("no change", self.cli(command="rollback").stdout)

    def test_receipt_committed_before_interruption_only_needs_finalization(self):
        self.interrupt("apply", 'os.replace("next.json", "receipt.json", src_dir_fd=tx, dst_dir_fd=directory)')
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())
        self.assertEqual(self.cli("--receipt", command="check").returncode, 0)
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_interruption_before_capture_aborts_without_changing_original(self):
        self.interrupt("apply", 'os.rename("marker", "pending.json", src_dir_fd=tx, dst_dir_fd=directory)')
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertIn("no change", self.cli(command="rollback").stdout)

    def test_edit_after_preview_invalidates_token_and_preserves_receipt(self):
        token = self.token("apply")
        receipt = self.receipt.read_bytes()
        self.source.write_text("changed source")
        self.execute("apply", token, 2)
        self.source.write_text("new source")
        self.target.write_text("my edits")
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_text(), "my edits")
        self.assertEqual(self.receipt.read_bytes(), receipt)

    def test_save_while_target_is_missing_blocks_recovery(self):
        self.interrupt("apply", 'os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)')
        self.target.write_text("concurrent save")
        self.assertEqual(self.cli(command="rollback").returncode, 2)
        self.assertEqual(self.target.read_text(), "concurrent save")
        captured, = self.receipt.parent.glob("tx-*/captured")
        self.assertEqual(captured.read_bytes(), self.original)

    def test_rollback_rejects_modified_backup(self):
        self.execute("apply", self.token("apply"))
        token = self.token("rollback")
        backup, = self.receipt.parent.glob("tx-*/backup")
        backup.write_bytes(b"corrupt")
        self.execute("rollback", token, 2)
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())

    def test_latest_transaction_only_and_recovery_of_interrupted_rollback(self):
        self.execute("apply", self.token("apply"))
        self.source.write_text("generation three")
        self.execute("apply", self.token("apply"))
        self.interrupt("rollback", 'publish(tx, "stage", parent)')
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_text(), "generation three")
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_text(), "new source")
        self.assertIn("no change", self.cli(command="rollback").stdout)

    def test_locked_state_blocks_mutation(self):
        import fcntl
        token = self.token("apply")
        lock = os.open(self.receipt.parent, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.execute("apply", token, 2)
        finally:
            os.close(lock)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_extended_attributes_block_replacement(self):
        token = self.token("apply")
        if sys.platform == "darwin":
            subprocess.run(["/usr/bin/xattr", "-w", "com.example.test", "ok", self.target], check=True)
        else:
            os.setxattr(self.target, "user.test", b"ok")
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_publication_error_restores_captured_original_when_absent(self):
        token = self.token("apply")
        script = self.settings / "tools/project_guidance.py"
        script.write_text(script.read_text().replace('publish(tx, "stage", parent)',
                                                     'raise OSError("publication failed")'))
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_partial_backup_does_not_change_project(self):
        token = self.token("apply")
        script = self.settings / "tools/project_guidance.py"
        script.write_text(script.read_text().replace('write_new(tx, "backup", original)',
                                                     'write_new(tx, "backup", original[:1])'))
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertFalse((self.receipt.parent / "pending.json").exists())

    def test_rollback_remains_available_when_source_or_profile_is_missing(self):
        self.execute("apply", self.token("apply"))
        self.source.unlink()
        (self.profile / "skills/dotnet-master").unlink()
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)

    def test_rollback_refuses_in_place_edits_and_replacements(self):
        self.execute("apply", self.token("apply"))
        token = self.token("rollback")
        self.target.write_text("changed after review")
        self.execute("rollback", token, 2)
        self.assertEqual(self.target.read_text(), "changed after review")
        self.target.rename(self.root / "saved")
        self.target.write_bytes(self.source.read_bytes())
        self.execute("rollback", token, 2)
        self.assertEqual(self.target.read_bytes(), self.source.read_bytes())

    def interrupt_link(self, action):
        token = self.token(action)
        script = self.settings / "tools/project_guidance.py"
        original = script.read_text()
        script.write_text(original.replace("    os.unlink(name, dir_fd=directory)",
                                           "    os._exit(73)"))
        self.execute(action, token, 73)
        script.write_text(original)
        self.assertEqual(self.target.stat().st_nlink, 2)

    def test_deleted_partial_publication_is_ambiguous(self):
        self.interrupt_link("apply")
        self.target.unlink()
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_deleted_partial_restore_is_ambiguous(self):
        self.interrupt("apply", 'os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)')
        self.interrupt_link("rollback")
        self.target.unlink()
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_partial_restore_requires_valid_stage(self):
        self.interrupt("apply", 'os.rename(TARGET, "captured", src_dir_fd=parent, dst_dir_fd=tx)')
        self.interrupt_link("rollback")
        stage, = self.receipt.parent.glob("tx-*/stage")
        stage.write_bytes(b"damaged")
        self.assertEqual(self.cli(command="rollback").returncode, 2)
        self.assertEqual(self.target.stat().st_nlink, 2)
        stage.write_bytes(self.source.read_bytes())
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.stat().st_nlink, 1)

    def test_crash_between_link_and_unlink(self):
        self.interrupt_link("apply")
        self.execute("rollback", self.token("rollback"))
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(self.target.stat().st_nlink, 1)

    def test_writes_require_receipt_and_reject_external_baselines(self):
        self.assertEqual(self.cli(*self.args[:4], command="apply").returncode, 2)
        self.receipt.unlink()
        self.assertEqual(self.cli(command="apply").returncode, 2)
        self.assertEqual(self.cli(command="rollback").returncode, 2)

    def test_unrelated_state_blocks_writes(self):
        token = self.token("apply")
        (self.receipt.parent / "receipt.pending").write_text("unfinished")
        self.execute("apply", token, 2)
        self.assertEqual(self.target.read_bytes(), self.original)
