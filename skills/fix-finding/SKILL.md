---
name: fix-finding
description: Fix code-review findings test-first, one id at a time, and update their Status. Use when asked to fix findings from a review table or review file.
argument-hint: "[finding ids] [review file]"
disable-model-invocation: true
effort: high
metadata:
  requires: test-affected
---

Fix review findings, test-first. Never commit.

<input>
$ARGUMENTS
</input>

Input is finding ids (`1 3`, `#2`) and, optionally, a review file path.

## 1. Find the findings

`<skill>` is this skill's folder: `${CLAUDE_SKILL_DIR}`. If you still see a variable name there, use the folder that holds this SKILL.md.

- **File given:** use it. Read it with `python3 -I "<skill>/scripts/findings.py" list-open '<file>'`. It prints the open findings as JSON and fails on duplicate ids or a missing Status column.
- **No file:** use the findings table in this conversation. If there is none, ask for the review file path and stop.
- **No ids** (with or without a file): list the open findings, propose the Critical and High ones, and ask once which to fix.
- **Ids given but not open or not found:** say which and skip them. Do not guess.

The table format and Status values are defined in [`core/code-review.md`](../../core/code-review.md).

## 2. Fix each id, one at a time

1. Read the finding and the code at its `File:line`. Find the root cause, not the symptom. Check every caller before editing.
2. Write a failing test that shows the problem. Run it with the `test-affected` skill, passing the finding's source file and the test file you wrote as explicit paths (never `--from-git`: other dirty files would widen the run). Show the red result.
3. Fix the root cause. Keep the change inside the finding's scope. Anything else you notice goes in your report as a proposal.
4. Run `test-affected` again with the same paths and show the green result. If it stays red after two honest attempts, stop on this id, leave its Status alone and report why.
5. Set the Status when the file is the source:

   ```bash
   python3 -I "<skill>/scripts/findings.py" set-status '<file>' '<id>' 'fixed'
   ```

   Put every value in single quotes (a `'` inside is written `'\''`), never double quotes: the Status text can hold `$` or backticks.

   If there is nothing testable (a config value, a comment, a rename the compiler already checks), skip steps 2 and 4 and use `fixed (no test: <reason>)`. With a table in the conversation and no file, report the new Status per id instead.

## 3. Close out

- Report per id: Status, the test added, files changed.
- If `findings.py all-resolved '<file>'` exits 0, ask before deleting the review file. Do not delete it unasked.
- Do not commit, push or open a PR. Suggest a Conventional Commits message and stop.

## Why this design

- Test-first and root-cause fixes follow [`core/engineering-principles.md`](../../core/engineering-principles.md) and the "fix in the same session" rule in [`code-review.md`](../../core/code-review.md).
- `findings.py` only edits one Status cell, so a review file is never reformatted. Code edits and test runs stay in these steps, where they are visible.
- Never commits: the kernel says commit only when asked ([`AGENTS.md`](../../AGENTS.md)).
- Needs `test-affected` so the red and green runs stay file-level.
