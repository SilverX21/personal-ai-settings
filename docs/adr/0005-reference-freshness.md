# 0005 — Reference freshness

**Status:** Accepted (contract details proposed, not yet implemented)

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

## Consequences

- The exact contract and the script changes are scheduled work (see
  [`../roadmap.md`](../roadmap.md)). Until then the three scripts keep their current
  behavior.
