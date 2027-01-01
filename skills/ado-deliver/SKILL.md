---
name: ado-deliver
description: Commit staged changes to an Azure DevOps repo with a linked work item, push, and open a pull request. Use only when the user types /ado-deliver.
argument-hint: "[work-item id | new] [--type <work item type>]"
disable-model-invocation: true
allowed-tools: Bash(az account show*) Bash(az extension show *) Bash(az repos show *) Bash(az boards work-item show *) Bash(git checkout -b *)
---

Deliver the staged changes: work item, branch, commit, push, pull request. Typing `/ado-deliver` is the request. One confirmation comes before anything is created, committed or pushed.

<input>
$ARGUMENTS
</input>

`<skill>` is this skill's folder: `${CLAUDE_SKILL_DIR}`. If you still see a variable name there, use the folder that holds this SKILL.md.

`<helper>` below means `python3 -I "<skill>/scripts/ado_remote.py"`. It only parses, validates and formats text.

**Quoting.** Every value you put in a shell command goes in single quotes, with each `'` inside written as `'\''`. Never use double quotes: `$(...)` and backticks would run. This covers the org, project and repo (they come from a remote URL), the work item id and type, the branch, the title and the message.

## Steps

1. **Preflight.** Run `az account show -o none` and `az extension show --name azure-devops -o none`. If either fails, tell the user to run `az login` or `az extension add --name azure-devops` and stop. Never install or log in for them.
2. **Repo root.** Run `cd "$(git rev-parse --show-toplevel)"`, so every path below (including the `prepare-pr` check) is relative to the repository root.
3. **Remote.** `git remote get-url origin` gives the fetch URL. Pass it to `<helper> parse '<url>'`. Use the `org_url`, `project` and `repo` it returns as `--org` and `--project` on **every** `az` call, and `--repository` on `az repos` calls. If it exits 2 (not Azure DevOps, or unsafe characters in a name), say so and stop. Never run `az devops configure --defaults`.
4. **Default branch.** `git symbolic-ref --short refs/remotes/origin/HEAD`, dropping the `origin/` prefix. If that fails, run `az repos show --repository '<repo>' --org '<org_url>' --project '<project>' --query defaultBranch -o tsv` and drop `refs/heads/`. If that fails too, ask.
5. **Staged changes.** `git diff --cached --stat`. If nothing is staged, say so and stop. Never stage anything: not `git add -A`, not a named file. Tell the user to stage what they want in the commit.
6. **Work item (decide only; create nothing yet).** Read the input first: an id (digits, optionally `#`), `new`, or nothing; `--type <type>` is optional.
   - **An id:** check it with `<helper> wi-id '<id>'`, which fails on anything but 1-7 digits. Then `az boards work-item show --id '<id>' --org '<org_url>' --project '<project>' --query '{id:id, type:fields."System.WorkItemType", title:fields."System.Title", state:fields."System.State"}'`.
   - **Nothing:** look for an id in this order and use the first hit. (a) `<helper> wi-from-branch '<current branch>'`, which reads only `#N` or `wi-N` in the branch name. (b) `git log 'origin/<default>..HEAD' --format=%B | <helper> wi-from-commits`. Tell the user which source gave it. If neither does, go to "new".
   - **`new`, or no id found:** propose a title from the diff and confirm it with the user. Check the type with `<helper> wi-type '<type>'` (default `Task`). The work item is created in step 10, after the confirmation.
7. **Commit message.** Propose `type`, `scope` and a one-line message. Once the user confirms the text, keep it for step 11.
8. **Check for a PR hand-off.** If `.claude/skills/prepare-pr` or `.github/skills/prepare-pr` exists, the PR step becomes a hand-off to `/prepare-pr` (step 14).
9. **Confirm once.** This is the single yes before anything leaves the machine. Name the work item (the existing id, or the new title and type that will be created), the branch, the target branch, the push URL (`git remote get-url --push origin`, which can differ from the fetch URL), and, unless step 8 found `prepare-pr`, the PR repo (`<org_url>`, `<project>`, `<repo>`); with a hand-off, say the PR is left to `/prepare-pr`. If the user says no, stop: nothing was created, committed or pushed.
10. **Create the work item** if it is new: `az boards work-item create --type '<type>' --title '<title>' --org '<org_url>' --project '<project>' --query id -o tsv`. The output is the new id.
11. **Commit.** Build the message with `<helper> commit-msg '<type>' '<scope>' '<wi>' '<message>'`. Its output, like `feat(api): #42 add thing`, is the `<subject>`: the commit's first line and the PR title. If the current branch is the default branch, first create a branch with `git checkout -b '<branch>'`, where `<branch>` is the output of `<helper> slug '<type>' '<message>'`. Never commit on the default branch. Send the message on stdin, so the shell never parses it. No AI attribution trailer.

    ```bash
    git commit -F - <<'ADO_DELIVER_MSG'
    <message>
    ADO_DELIVER_MSG
    ```

12. **Push.** `git push -u origin HEAD`.
13. **PR.** Unless step 8 found `prepare-pr`: `az repos pr create --source-branch '<branch>' --target-branch '<default>' --title '<subject>' --work-items '<wi>' --repository '<repo>' --org '<org_url>' --project '<project>' --query '[pullRequestId, repository.webUrl]' -o tsv`. The PR URL is `<webUrl>/pullrequest/<pullRequestId>`; if `webUrl` comes back empty, report the PR id instead.
14. **Hand-off or report.** With `prepare-pr`, stop after the push and tell the user to run `/prepare-pr`. Otherwise report the commit, the branch, the work item and the PR URL.

## Why this design

- Org, project and repo come from the `origin` URL, so the skill holds no organization defaults and stays generic. A hardcoded recipe (a fixed org and project in the prose, a token fetched with `az account get-access-token`) was rejected for that reason: it works for one org only and keeps a token in the flow.
- The `az` CLI after `az login` replaces tokens in files or prompts.
- Every `az` call asks for only what the next step needs (`--query` with `-o tsv`, or `-o none` when only success matters), because a full work item or PR is thousands of characters of JSON in the conversation (audit 4.6). This uses `az`'s own `--query` and not `| jq`: a pipe reports jq's exit code, so a failed `az` call would look like a success, and `jq` is not in `allowed-tools`, so every call would prompt.
- `allowed-tools` pre-approves read-only `az` commands and `git checkout -b`. It pre-approves neither `git add` (nothing is staged for the user) nor `git commit`: a glob like `<<*` would also approve flags after the heredoc, such as `--no-verify`, so the commit prompts. Creating a work item, pushing and opening a PR always prompt, because they leave the machine, and they all come after the one confirmation.
- Values reach the shell only inside single quotes, or on stdin for the commit message. `parse` rejects names with shell characters, and `wi-id` and `wi-type` accept only digits and the types `Task`, `Bug` and `User Story`.
- One yes covers the work item, the commit, the push and the PR, and it comes before any of them, so a "no" leaves nothing behind. Typing the command is the request to commit (see [`collaboration.md`](../../core/collaboration.md)).
- Default work item type is `Task`; override with `--type` (`Task`, `Bug` or `User Story`; add others to `WI_TYPES` in `ado_remote.py` for a Scrum or CMMI project).
- A project `prepare-pr` skill owns the PR text, so this skill stops after the push when one exists.
