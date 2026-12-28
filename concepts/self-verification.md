# Self-verification

AI does better work when it can check the result in the running app. Tests and reading code are not enough.

## Set it up

1. Start with the generic [`verify`](../skills/verify/SKILL.md) skill. Many projects need nothing more.
2. Add a project skill (`<project>-verify`) when starting the app or signing in takes project knowledge. Include:
   - the exact start and stop commands, and how to know it is ready
   - test users and what each one may do
   - which services must be local or disposable, and how to prove they are
   - checks worth repeating: the main flow, a forbidden role, another tenant's data
   - clean-up of everything it started
3. Run every command in the skill once, copied from the file, in a fresh shell.
4. Add it to the project's instructions with a trigger: which changes need it and which don't.

## Watch for

- **A pass that proves nothing.** Pair each "is refused" check with an allowed request that differs in one thing only.
- **Shared environments.** Local config can point at a remote database or broker. Check before any write.
- **Worktrees.** Files ignored by git, and symlinks, may not be copied into a new worktree. Check the skill loads there.
