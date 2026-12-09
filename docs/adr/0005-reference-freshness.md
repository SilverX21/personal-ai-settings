# 0005 — Reference freshness

**Status:** Accepted (contract implemented in Phase 2)

## Context

`aws-master`, `azure-master` and `terraform-master` each ship a
`hooks/reference-freshness.py` that reads `last_reviewed:` dates from their references.
The three scripts disagree on exit codes (aws and azure fail on stale references,
terraform only warns), command-line flags, quoted dates, future dates and whether
`README.md` is checked.

## Decision

1. Freshness checks **warn by default** and **fail in strict mode**.
2. Invalid freshness metadata is always an error.
3. The default threshold is 45 days unless a domain-specific requirement justifies
   another value.
4. A consistent contract will cover date formats, quoted dates, future dates, missing or
   invalid metadata, thresholds, CLI arguments, exit codes and reporting.
5. Each domain keeps its own script ([0002](0002-component-independence-and-domain-ownership.md));
   implementations do not have to be identical.
6. A stale reference is not automatically wrong. Dates are never updated without
   reviewing the underlying content.

## Alternatives considered

- **Fail on stale by default.** Rejected: staleness is a review signal, not a defect.
- **One shared freshness script.** Rejected by 0002.

## Rationale

Warnings keep day-to-day work unblocked; strict mode gives a gate when one is wanted.

## Contract (implemented)

| Topic | Rule |
|---|---|
| Metadata | `last_reviewed: YYYY-MM-DD`, optionally in single or double quotes. A `last_reviewed:` line with any other value is invalid. Lines inside fenced code blocks (```` ``` ```` or `~~~`) are examples, not metadata. |
| Errors (exit 1, always) | missing metadata, invalid date (including `2023-02-29`), date after the evaluation date |
| Stale | age greater than the threshold; exactly the threshold is fresh. Warning by default (exit 0), error with `--strict` (exit 1) |
| Arguments | `--threshold-days N` (default 45; `--max-age-days` kept as an alias), `--as-of YYYY-MM-DD`, `--strict`, `--root DIR` |
| Exit 2 | invalid arguments (negative threshold, bad date), missing or empty reference directory, unreadable file |
| Scope (domain decision) | aws and azure skip `README.md` index files; terraform checks every Markdown file under `references/` |

Each skill's script implements this on its own. `tests/test_freshness_contract.py` runs
the same cases against all three, so they cannot drift apart without a failing test.

## Consequences

- The scripts' stale exit code changed from 1 to 0 for aws and azure (warning by
  default). No caller in this repository depends on it; the hook manifests only show the
  command. External callers that relied on exit 1 for stale must add `--strict`.
- `manage.py validate` runs the scripts with and without `--strict` to tell a warning
  from a pass, using only the exit code.
