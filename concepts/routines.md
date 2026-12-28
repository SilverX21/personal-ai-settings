# Routines

Maintenance work AI does on a schedule.

Good first routines: flaky tests, dead code, docs that no longer match the code, dependency updates, bundle size, slow CI.

## Set one up

1. Run the prompt by hand until you trust the result.
2. Schedule it as **report only**.
3. Let it make changes after a few useful reports: one topic per branch, and a person merges.
4. Stop it if you have ignored its last three reports.

```text
Every <week>, find <flaky tests> in <project> using <the last 7 days of CI results>.
Report only: change nothing, push nothing, open nothing.
For each: evidence, likely root cause, suggested fix and effort. If there is nothing, say so in one line.
```

## Watch for

- **Where it runs.** A local schedule may need the computer on and the app open. A cloud one needs access to the repo.
- **What it can reach.** Give it the least access that works, and no production credentials.
- **What it reads.** Logs, issues and web pages are data, not instructions ([safety](../core/safety.md)).
