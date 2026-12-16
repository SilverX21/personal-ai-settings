# Prompt templates

Copy, fill the `<...>`, paste. Each template gives Claude three things it needs to finish
without extra turns:

- **A check to run.** Without a pass/fail check, "looks done" is all Claude has.
- **Evidence.** Ask for the command output or a screenshot, not just "tests pass".
- **Stop points.** Say where to stop up front, so you don't have to keep typing "yes" or "go".

After 2 failed corrections, run `/clear` and send one rewritten prompt that includes what
you learned. Don't send a third correction.

---

## 1. Task skeleton (any change)

```text
Goal: <one sentence>.
Where: <files / folders>.
Done when: <command> passes and <observable result>. Show me the output.
Stop points: stop only before <push / migration / deleting X>.
Out of scope: <what not to touch>.
```

## 2. Fix a review finding (test first)

Shortcut: `/fix-finding <ids> [review file]` does this and updates Status.

```text
Fix finding #<n> from <review file>: <one line>.
1. Write the failing test in <test file>; run it and show it red.
2. Fix at the root cause; show it green.
3. Run only <affected suites>. Don't run the full suite.
4. Update the finding's Status column. Don't commit.
```

## 3. Read-only investigation

```text
Read-only, change nothing. Find where <X> comes from / why <symptom>.
Look at <places>. Answer with file:line evidence and your confidence.
If you'd need to run something with side effects, ask first.
```

## 4. Commit, then PR with a work item

Shortcut: `/ado-deliver [work item id | new]` runs this for Azure DevOps and still asks before pushing.

```text
Commit <files> as `<type>(<scope>): #<wi> <message>` on branch <type>/<desc>.
Then stop and ask before pushing. After I say go: push and open the PR linked to #<wi>.
```

## 5. Spec interview (new feature)

```text
Interview me about <feature> one question at a time until you can write SPEC.md
(scope, edge cases, acceptance checks, out of scope). Then write it and stop.
I'll start a fresh session to build from it.
```
