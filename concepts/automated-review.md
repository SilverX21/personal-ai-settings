# Automated review

Review every change the same way, without relying on someone to remember.

## Levels

Move up one level when the current one works.

1. **On demand.** Run code review and security review on the final diff before the PR.
2. **One gate.** The [`review-gate`](../skills/review-gate/SKILL.md) skill runs both with fresh reviewers and returns
   one verdict and findings table ([format](../core/code-review.md)).
3. **In CI.** The review runs on every PR and posts its findings. Which tools can do this depends on the git host.
4. **Stewarding.** AI also fixes failing builds and answers review comments until the PR can merge.

## Rules

- Point reviews at `SECURITY.md`, so accepted risks are not reported again and real boundaries get checked.
- A finding needs a file, a line and a way it fails. Without those it is a question.
- A person approves and merges. Review output is not an approval.
- Review the fix too: a fix commit can bring new problems.
