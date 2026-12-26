---
name: verify
description: Check a change by building the project, running the real app and trying to break it. Use before shipping, committing or calling done any change to what an app does, or when asked to verify a change or check that it really works. Not for changes to docs or tests alone.
argument-hint: "[what to verify; default is the current git changes]"
---

Prove the change works in the running app. Passing tests or reading the code is not proof.

What to verify: $ARGUMENTS

1. **Scope.** With nothing named above, use the git diff, including staged and untracked files. If there are no changes, use the latest commit that changes behavior, skipping docs-only and test-only ones. Judge a commit by the files it changes, not its message: a "docs" commit can carry code. State in one line what should behave differently.
2. **Build.** Take the command from the project's instructions, README or CI, then from its manifest (`package.json` scripts plus lockfile, `.sln`/`.csproj`, `Makefile`, and so on). In a monorepo, build only the affected app. If nothing needs building, say so. If you can't tell, ask.
3. **Run.** Start the real app on a free port and wait until it responds. Use it as its user would: browser for a UI, HTTP requests for an API, shell for a CLI, a small calling script for a library.
4. **Break it.** Confirm the normal case first. Then pick the attacks that fit this change:
   - empty, odd or huge input
   - cancel, reload or go back halfway
   - the same action twice, or two at once
   - a dependency that is slow, failing or returns nothing
   - signed out, or the wrong user
   - feature flag off, old data, small screen
   - whatever sits next to the change and shares its code
5. **Clean up.** Stop only what you started and remove the test data you created.
6. **Report.** Start with the verdict: works, broken or not verified. Then one row per check: what you ran, what you expected, what it showed. For a failure, give the exact error and how to reproduce it. List what you could not check and why.

## Limits

- Check where the app's environment points before writing anything. If its database, CMS, email or payments are remote or shared, only read, and ask before any write.
- Don't fix what you find unless asked: report it first.
- If it did not build or start, the verdict is "not verified", with the error. Never fall back to "the code looks right".
