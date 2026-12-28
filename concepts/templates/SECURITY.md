# Security principles and threat model

> Last checked against the code: <date>. Current behaviour is described in the linked documents; this page says what matters and why.

## What we protect

Most important first.

1. **<asset>**: <what happens if it leaks, changes or stops working>

## Who we defend against

| Actor | Can already do | Must never be able to |
|---|---|---|
| Anonymous visitor | | |
| Signed-in user | | |
| Administrator | | |
| External system or integration | | |

## Boundaries

| Boundary | Enforced by | If it fails | Details |
|---|---|---|---|
| | <database, code, network> | | <link> |

Say which boundaries depend on code alone: a mistake there has no second barrier.

## Rules for changes

- <A rule a reviewer can check with yes or no.>

## Accepted risks

Only the owner adds a row. Reviews do not report these again unless the "revisit when" is met.

| Risk | Why we accept it | Limits | Accepted by, date | Revisit when |
|---|---|---|---|---|

## Out of scope

- <A threat someone else handles, and who.>

## Open

- <Known gap or unanswered question, with a link to where it is tracked. In a public repo, track unfixed weaknesses privately.>
