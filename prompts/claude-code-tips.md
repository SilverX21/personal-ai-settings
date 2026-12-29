# Claude Code tips as prompts

Ready-to-paste prompts based on [Boris Cherny's thread](https://x.com/bcherny/status/2135821781680509089)
(23 December 2026), adapted to the rules in this repo. The reasoning behind them is in [`concepts/`](../concepts/README.md).

Open the project in Claude Code, copy one block, paste. Most need no editing; replace any `<...>` first.

**Not sure where to start?** Paste [prompt 0](#0-pick-for-me).

| # | Prompt | Tip | Changes files? |
|---|---|---|---|
| 0 | [Pick for me](#0-pick-for-me) | all | No |
| 1 | [Find what to optimize](#1-find-what-to-optimize) | 10 | No |
| 2 | [Optimize to a target](#2-optimize-to-a-target) | 10 | Yes |
| 3 | [Explain a flow visually](#3-explain-a-flow-visually) | 11 | No |
| 4 | [Explain a change for review](#4-explain-a-change-for-review) | 11 | No |
| 5 | [Give Claude the right tools](#5-give-claude-the-right-tools) | 7 | No |
| 6 | [Fix a whole class of bugs](#6-fix-a-whole-class-of-bugs) | 12 | Yes |
| 7 | [Build the whole thing](#7-build-the-whole-thing) | 1, 12 | After you approve the design |
| 8 | [Loosen a prompt](#8-loosen-a-prompt) | 6 | No |
| 9 | [Let Claude check its work](#9-let-claude-check-its-work) | 4 | After you approve the draft |
| 10 | [Write the principle docs](#10-write-the-principle-docs) | 8 | After you approve each draft |
| 11 | [Review before the PR](#11-review-before-the-pr) | 9 | No |
| 12 | [Try a first routine](#12-try-a-first-routine) | 5 | No |

Tips 2 (run everything in the cloud) and 3 (auto mode) are settings, not prompts.

---

## 0. Pick for me

```text
Read ~/Docs do Nuno/personal-ai-settings/prompts/claude-code-tips.md and look at this project.
Read-only. Recommend the three prompts from that file that would help most here, best first.
For each: why, with file evidence, and the prompt filled in for this project, ready to paste.
Then stop so I can choose.
```

## 1. Find what to optimize

```text
Find what is worth optimizing in this project: page load, slow endpoints or queries, bundle size,
build and CI time. Read-only: measure where you can, and say which numbers are measured and which are guesses.
Give me the top five by benefit to users or developers. For each: current number, how you measured it,
a realistic target, likely cause and effort. Recommend one and stop.
```

## 2. Optimize to a target

```text
Make <page, endpoint or job> <load in under 500 ms>, with realistic data.
Measure first and show me the baseline. Then change one thing at a time and measure again until it gets there.
Keep only changes that move the number. Prove that nothing broke by checking it in the running app.
Work on a separate branch or worktree. Stop and ask before adding a package, changing an API contract
or a database schema, or pushing.
If the target isn't reachable, stop and show me what limits it.
```

## 3. Explain a flow visually

```text
Make an interactive page that explains how <flow, for example a login request> works in this project, from start to end.
I want to click through each step and see what happens, which file does it, and what happens when it fails.
Include the key decisions and trade-offs. Take everything from the code and link file:line; mark anything you inferred.
Don't change the project. Keep the page private and leave out secrets and customer data.
```

## 4. Explain a change for review

```text
Make a short visual explainer of this branch compared with the main branch, for someone reviewing it.
Show what changed for the user, before and after, how the parts connect, the riskiest part and why,
and what was tested. Take everything from the diff. Don't change the project.
Keep the page private; I decide who sees it.
```

## 5. Give Claude the right tools

```text
What context are you missing to work well in this project? Read-only.
Check which MCP servers, CLIs and skills are configured here and test whether each one connects, using reads only.
Look at the README, docs and CI for the tools this project uses: issues, logs, metrics, database, design, docs.
Give me a table: tool, working or not, what it would let you do, recommendation (keep, fix, add, remove).
Prefer a CLI that already works over a new MCP server. Never print credentials, and suggest the least access that works.
Don't install or change anything.
```

## 6. Fix a whole class of bugs

```text
Fix <bug> and every other place in this project with the same cause.
Find the root cause first, then search for the same pattern everywhere and show me the list.
For each real case, write a failing test and then fix it. Check the main ones in the running app.
Work on a separate branch or worktree. Stop before pushing, migrations or anything that changes an API contract.
End with what you fixed, what you left and why.
```

## 7. Build the whole thing

```text
Design and build <feature>, end to end: code, tests and docs.
It is done when <a user can do X, and Y is refused>, checked in the running app.
First show me the design with the two or three decisions that matter and your recommendation, and wait for my answer.
After that, work on your own and use subagents where parts are independent.
Only interrupt me for a decision that is hard to undo. Work on a separate branch or worktree.
Out of scope: <what not to touch>. Stop before pushing, migrations or adding packages.
```

## 8. Loosen a prompt

```text
Rewrite the prompt below the way I would brief an experienced coworker.
Keep the goal, how we will know it is done, the stop points and what is out of scope.
Remove steps you can work out yourself. Suggest a bigger version of the task if one makes sense.
Don't run it; show me both versions.

<paste the prompt>
```

## 9. Let Claude check its work

```text
Read ~/Docs do Nuno/personal-ai-settings/concepts/self-verification.md and check how well you can verify your own work here.
Can you start the app, sign in, use it like a user and clean up afterwards, without touching a shared environment?
Try it once and tell me where you got stuck. If the generic verify skill isn't enough, draft a project one.
Show me the draft and stop before saving it.
```

## 10. Write the principle docs

```text
/principle-docs
```

## 11. Review before the PR

```text
/review-gate
```

## 12. Try a first routine

```text
Read ~/Docs do Nuno/personal-ai-settings/concepts/routines.md. Find one weekly maintenance task worth automating here
(dead code, flaky tests, outdated docs, dependency updates, bundle size, slow CI).
Check that the data it needs really exists before you recommend it.
Draft the prompt, run it once by hand, read-only, and show me the draft and its report. Schedule nothing.
```

---

If a task turns out to be too hard, try the same prompt again with a newer model.
