---
name: test-affected
description: Run only the tests that belong to the files you changed, one file at a time. Use after editing code, or when asked to run the affected or relevant tests. Never runs a project-wide or workspace-wide suite.
argument-hint: [file paths; default is the files changed in git]
model: sonnet
---

Run the tests for the changed files and report pass or fail per command.

<files>
$ARGUMENTS
</files>

## Steps

`<skill>` is this skill's folder: `${CLAUDE_SKILL_DIR}`. If you still see a variable name there, use the folder that holds this SKILL.md.

1. Go to the repository root (`cd "$(git rev-parse --show-toplevel)"`), then map files to commands. With no files above, use what git reports changed:

   ```bash
   python3 -I "<skill>/scripts/map_tests.py" --from-git
   ```

   With files, pass them after `--` instead of `--from-git`, each in single quotes (a `'` inside is written `'\''`), because they come from the user: `map_tests.py -- 'src/a.ts' 'src/b.ts'`. The output is JSON: `commands` (each with `file` and `cmd`) `unmapped` (each with `file` and `reason`) and `skipped` (deleted files and files that are not code, each with `file` and `reason`).
2. Show the user the `commands` list before running anything.
3. If `unmapped` is not empty, list each file with its reason. Say plainly "no test found for <file>". **Never widen the run** to cover it: no workspace-wide, project-wide or `affected` command, no unfiltered `dotnet test`, `pytest`, `vitest run` or `jest`. Offer to write the missing test instead.
   Do not list `skipped` files: a deleted file or a `.md` has nothing to test, so they are skipped silently.
4. If `commands` is empty, stop here: nothing was run, and say so.
5. Run each command on its own, one at a time. Keep only failures and the summary line from the output.
6. A run that executed zero tests is not a pass: if the summary says no tests ran or matched, report "no test ran for <file>" and treat the file as unmapped.
7. Report one line per command: pass or fail, and the first failing assertion for each failure. Do not fix anything unless asked.

## Why this design

- File-level only, because the kernel says to run only the affected suites and never default to a full run: [`core/workflow.md`](../../core/workflow.md).
- The script only reads the file tree and prints commands. Running them stays here, so every command is visible before it runs.
- No match is reported, never widened: a wider run hides what the change actually touched.
- .NET commands end in `--logger 'console;verbosity=minimal'`. Plain `dotnet test` is already minimal, so this only matters when a repo's runsettings or `VSTestVerbosity` raise it: the output then stays at failures and the summary line (audit 4.6). It is a VSTest option: a repo that opts into Microsoft.Testing.Platform rejects it.
- Needs no setup: runners are found from marker files (Nx, vitest, jest, .NET, pytest) and the package manager from the lockfile.
