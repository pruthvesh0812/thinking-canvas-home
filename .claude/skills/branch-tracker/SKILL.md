---
name: branch-tracker
description: Sync the Branch tracker Google Sheet with the git branches of the ThinkingCanvas repos (backend, frontend, home). Run it when a hook reports "branch-tracker: N pending branch event(s)", after you create, commit to, push or delete a branch or open, merge or close a PR in any of those repos, or when asked to update or fix the branch tracker.
---

# Branch tracker

The sheet has two tabs. **Branches** holds one row per local branch (and per
detached worktree under `.claude/worktrees`), keyed by Repo + Branch, with the
columns Repo, Branch, Base branch, Issue / PR, Work, Status, Last commit, Last
updated. **Summary** holds each repo's main branch, current branch, worktrees
and status counts (COUNTIFS formulas over Branches).

`scripts/tracker.py` does all the git and `gh` work and prints exactly what to
write; you only move its output into the sheet. Sheet ID and URL:
`~/.claude/branch-tracker/config.json`. If that file is missing, ask the user
for the sheet link and write `{"spreadsheetId": ..., "url": ...}` there.

Load the `google-workspace` skill before the first Sheets call of a session.

## How events reach you

- `scripts/install-git-hooks.sh` installs git hooks (post-checkout,
  post-commit, post-merge, post-rewrite, reference-transaction) in all three
  repos. They queue events from any terminal or session into
  `~/.claude/branch-tracker/queue.jsonl`. They never touch the sheet.
- The home repo's `.claude/settings.json` runs `tracker.py scan` after every
  Bash call that mentions `git` or `gh pr`, and at session start. When the
  queue is non-empty it tells you so. That message is your cue to sync.
- Git has no post-push hook. A push shows up as the upstream ref moving, which
  the reference-transaction hook catches. PR state changes made on GitHub are
  read fresh from `gh` on every sync.

## Sync

The script keeps `~/.claude/branch-tracker/sheet.json`, a copy of what the
last sync wrote, and plans against it. A sync never reads the whole sheet and
writes only the cells whose facts changed, so text a person typed into the
sheet stays until the fact behind that cell changes.

1. **Scan.** `python3 <skill>/scripts/tracker.py scan` so the queue includes
   anything the hooks missed.
2. **Plan.** `python3 <skill>/scripts/tracker.py plan`. It prints JSON with
   `mode`:
   - `diff`: `check`, `updates`, `append` (or null), `delete_requests`,
     `deleted`, `summary`, `synced`, `events`.
   - `full` (no copy yet, or `--full`): `branches`, `clear_ranges`, `summary`,
     `events`.
3. **Check row positions.** For each entry in `check`, `get_values` on its
   `range` returns its `expect` (Repo, Branch). If any differs, someone sorted
   or moved rows: run `plan --full` and write that instead.
4. **Write**, in this order, each with `update_formulas` (formulas, so the
   `=HYPERLINK` links stay live):
   1. every entry in `updates`,
   2. `append`, if present. When you know what a new branch is for (the
      issue you are working on), put a one-line description in its Work cell
      and `=HYPERLINK("<issue url>","Issue #n")` in Issue / PR before writing,
   3. `summary`, then `synced`,
   4. `delete_requests`, all in one `update_spreadsheet` call, last, because
      deleting rows shifts the rows below.

   For `full`: `branches`, then `batch_clear_values` on `clear_ranges`, then
   `summary`.
5. **Verify.** `get_values` on each range you wrote and on `Summary!A1:I5`:
   each row reads back as written, the Summary counts are numbers, and no cell
   shows `#ERROR!` or `#REF!`.
6. **Ack.** `python3 <skill>/scripts/tracker.py ack --upto <events>`, with
   `events` from the plan. This saves the new copy and drops those events.
   Done when `tracker.py pending` lists only events that arrived after the
   plan.

Report one line per changed branch: repo, branch, what changed.

## What the script decides

- **Status**: open PR is `in review`, merged PR `merged`, closed unmerged PR
  `abandoned`. Without a PR, a branch whose commits are all in `origin/main`
  is `merged`; anything else is `in progress`.
- **Base branch**: the PR's base; else the branch the git reflog says it was
  created from; else the branch that was checked out when the hook saw the new
  branch appear; else the nearest local branch whose tip is an ancestor.
- **Issue / PR**: a link to the branch's latest PR; else an issue named by a
  commit on the branch (`Closes #48`, `Part of #48`, `Refs #48`).
- **Work**: the PR title. Without a PR, a readable form of the branch name,
  written once when the row is added.
- **Last commit**: short SHA and subject of the branch tip.
- **Last updated**: the latest of the tip commit time, the PR's update time
  and the time the hook saw the event.

`plan --full` rewrites the table sorted by repo and recency and replaces any
hand-typed Work or Issue / PR text, so use it only to rebuild the sheet.

## Deleting a branch

Delete it with git as usual. The next scan queues a `deleted` event and the
next plan puts the row in `delete_requests`.
