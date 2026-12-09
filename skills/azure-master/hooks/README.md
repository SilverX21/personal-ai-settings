# Hooks

`hooks/` is an extension to the portable Agent Skills package. The Agent Skills standard does not define a universal hook schema, so these files are intentionally client-neutral.

## Intended lifecycle

### Pre-task

Before Azure operational or architecture work, apply `hooks/pre-task.md`.

Purpose:

- classify the task;
- identify production/destructive risk;
- select the right specialist role and references;
- avoid acting on guessed subscription/tenant/resource context.

### Post-task

Before finalizing Azure operational or architecture work, apply `hooks/post-task.md`.

Purpose:

- verify the solution;
- check security/cost regressions;
- include rollback/recovery guidance where needed;
- verify date-sensitive facts.

### Reference freshness

Run:

```bash
python3 hooks/reference-freshness.py
```

By default it warns about reference files whose `last_reviewed` date is older than 45 days. `README.md` index files are not checked.

Options: `--threshold-days N` (default 45; `--max-age-days` is the legacy name), `--as-of YYYY-MM-DD`, `--strict`, `--root DIR`. Stale references warn and exit 0; with `--strict` they exit 1. Missing, invalid or future `last_reviewed` dates always exit 1; bad arguments or an unreadable or empty reference directory exit 2. Quoted dates are accepted. The script never edits a review date.

## Integration

If your client supports prompt or lifecycle hooks, map its pre-task/pre-tool phase to `pre-task.md` and its post-task/finalization phase to `post-task.md`.

If your client only supports executable hooks, create a thin client-specific wrapper around these files and `reference-freshness.py` rather than embedding client-specific syntax into the portable skill.

See `hooks/manifest.example.yaml` for the intended semantics. It is documentation, not a portable standard configuration file.
