#!/usr/bin/env python3
"""Branch tracker: watch git refs across the ThinkingCanvas repos and build
the rows for the "Branch tracker" Google Sheet.

Commands:
  scan [--hook claude|session|git]   Diff every tracked repo's refs against the
                                     last scan and queue what changed.
  plan [--full]                      Print the cell writes that bring the sheet
                                     up to date (a diff against the last sync).
  ack --upto N                       After a sync is written: keep its result as
                                     the new baseline, drop the first N events.
  pending                            Print queued events.

State lives in ~/.claude/branch-tracker/ (config.json, state.json,
queue.jsonl, bases.json, sheet.json), outside every repo.
"""
import argparse
import datetime as dt
import fcntl
import json
import os
import re
import subprocess
import sys

HOME_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
STATE_DIR = os.path.expanduser("~/.claude/branch-tracker")
CONFIG = os.path.join(STATE_DIR, "config.json")
STATE = os.path.join(STATE_DIR, "state.json")
QUEUE = os.path.join(STATE_DIR, "queue.jsonl")
BASES = os.path.join(STATE_DIR, "bases.json")
MIRROR = os.path.join(STATE_DIR, "sheet.json")  # what the last sync wrote to the Branches tab

COLS = "ABCDEFGH"
HEADER = ["Repo", "Branch", "Base branch", "Issue / PR", "Work", "Status",
          "Last commit", "Last updated"]
BRANCHES_SHEET_ID = 0
STATUSES = ["in progress", "in review", "merged", "abandoned"]
WORK_MAX = 90
COMMIT_MAX = 90


# ---------- small helpers ----------

def git(repo, *args, check=True):
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if check and out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return out.stdout.strip() if out.returncode == 0 else ""


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, data):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


def config():
    cfg = load_json(CONFIG, {})
    parent = os.path.dirname(HOME_REPO)
    cfg.setdefault("repos", [os.path.join(parent, n) for n in
                             ("thinking-canvas-be", "thinking-canvas-frontend",
                              "thinking-canvas-home")])
    return cfg


def now_local():
    return dt.datetime.now().astimezone()


def fmt_time(t):
    return t.astimezone().strftime("%Y-%m-%d %H:%M")


def parse_time(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def clip(s, n):
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 1] + "…"


# ---------- reading a repo ----------

def repo_refs(repo):
    """Local branch tips, upstream tips, current branch and worktrees."""
    heads = {}
    for line in git(repo, "for-each-ref", "--format=%(refname:short)|%(objectname)|%(upstream:short)",
                    "refs/heads").splitlines():
        name, sha, upstream = line.split("|")
        up_sha = git(repo, "rev-parse", "--verify", "-q", upstream, check=False) if upstream else ""
        heads[name] = {"sha": sha, "upstream": upstream, "upstream_sha": up_sha}
    worktrees = []
    cur = {}
    for line in git(repo, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if cur:
                worktrees.append(cur)
            cur = {}
        elif line.startswith("worktree "):
            cur["path"] = line[9:]
        elif line.startswith("HEAD "):
            cur["sha"] = line[5:]
        elif line.startswith("branch "):
            cur["branch"] = line[7:].removeprefix("refs/heads/")
        elif line == "detached":
            cur["detached"] = True
    return {"heads": heads, "current": git(repo, "branch", "--show-current", check=False),
            "worktrees": worktrees}


def default_branch(repo):
    ref = git(repo, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", check=False)
    if ref:
        return ref.rsplit("/", 1)[-1]
    out = git(repo, "remote", "show", "origin", check=False)
    m = re.search(r"HEAD branch: (\S+)", out)
    return m.group(1) if m else "main"


def gh_slug(repo):
    url = git(repo, "remote", "get-url", "origin", check=False)
    m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", url)
    return m.group(1) if m else ""


def pull_requests(repo):
    slug = gh_slug(repo)
    if not slug:
        return {}
    out = subprocess.run(
        ["gh", "pr", "list", "--repo", slug, "--state", "all", "--limit", "300", "--json",
         "number,state,headRefName,baseRefName,url,title,updatedAt"],
        capture_output=True, text=True)
    prs = {}
    if out.returncode != 0:
        return prs
    for pr in json.loads(out.stdout):
        best = prs.get(pr["headRefName"])
        if best is None or pr["number"] > best["number"]:
            prs[pr["headRefName"]] = pr
    return prs


def worktree_label(repo, wt):
    rel = os.path.relpath(wt["path"], repo)
    return os.path.basename(wt["path"]) if rel.startswith(".claude/worktrees") else None


# ---------- scan: diff refs, queue events ----------

def scan(hook, only=None):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, "lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # git hooks and Claude hooks can scan at the same time
        _scan(hook, only)


def _scan(hook, only):
    cfg = config()
    state = load_json(STATE, {})
    bases = load_json(BASES, {})
    events = []
    t = now_local().isoformat(timespec="seconds")
    for repo in cfg["repos"]:
        if only and os.path.realpath(repo) != os.path.realpath(only):
            continue
        if not os.path.isdir(os.path.join(repo, ".git")) and not os.path.isfile(os.path.join(repo, ".git")):
            continue
        name = os.path.basename(repo)
        refs = repo_refs(repo)
        old = state.get(name)
        if old is not None:
            old_heads = old["heads"]
            for b, info in refs["heads"].items():
                prev = old_heads.get(b)
                if prev is None:
                    base = old.get("current") or ""
                    if base and base in old_heads and not is_ancestor(repo, old_heads[base]["sha"], info["sha"]):
                        base = ""
                    if base and base != b:
                        bases[f"{name}:{b}"] = base
                    events.append({"repo": name, "branch": b, "event": "created", "base": base, "at": t})
                elif prev["sha"] != info["sha"]:
                    events.append({"repo": name, "branch": b, "event": "commit", "at": t})
                elif prev.get("upstream_sha") != info["upstream_sha"] and info["upstream_sha"]:
                    events.append({"repo": name, "branch": b, "event": "push", "at": t})
            for b in old_heads:
                if b not in refs["heads"]:
                    events.append({"repo": name, "branch": b, "event": "deleted", "at": t})
            old_wts = {w["path"] for w in old.get("worktrees", [])}
            for w in refs["worktrees"]:
                label = worktree_label(repo, w)
                if label and w["path"] not in old_wts:
                    events.append({"repo": name, "branch": w.get("branch") or label,
                                   "event": "worktree", "at": t})
        state[name] = refs
    save_json(STATE, state)
    save_json(BASES, bases)
    if events:
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(QUEUE, "a") as f:
            for e in events:
                f.write(json.dumps(e) + "\n")
    pending = read_queue()
    if hook in ("claude", "session") and pending:
        summary = ", ".join(sorted({f"{e['repo']} {e['branch']} ({e['event']})" for e in pending}))
        event_name = "PostToolUse" if hook == "claude" else "SessionStart"
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": event_name,
            "additionalContext": f"branch-tracker: {len(pending)} pending branch event(s): {summary}. "
                                 "Run the branch-tracker skill to sync the Branch tracker sheet."}}))


def is_ancestor(repo, a, b):
    return subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", a, b],
                          capture_output=True).returncode == 0


def read_queue():
    try:
        with open(QUEUE) as f:
            return [json.loads(l) for l in f if l.strip()]
    except OSError:
        return []


def ack(upto):
    if os.path.exists(MIRROR + ".next"):
        os.replace(MIRROR + ".next", MIRROR)
    q = read_queue()
    with open(QUEUE, "w") as f:
        for e in q[upto:]:
            f.write(json.dumps(e) + "\n")


# ---------- plan: build the sheet tables ----------

def base_branch(repo, name, branch, sha, heads, default, pr, bases, detached=False):
    if pr:
        return pr["baseRefName"]
    created = git(repo, "reflog", "show", "--format=%gs", f"refs/heads/{branch}", check=False).splitlines()
    m = re.match(r"branch: Created from (?:refs/remotes/)?(?:origin/)?(\S+)", created[-1]) if created else None
    if m and m.group(1) not in (branch, "HEAD") and m.group(1) in heads:
        return m.group(1)
    if f"{name}:{branch}" in bases:  # what was checked out when the hook saw the branch appear
        return bases[f"{name}:{branch}"]
    # Nearest local branch whose tip is an ancestor of this one.
    best, best_dist = default, None
    for other, info in heads.items():
        if other == branch or (info["sha"] == sha and other != default and not detached):
            continue
        if not is_ancestor(repo, info["sha"], sha):
            continue
        dist = int(git(repo, "rev-list", "--count", f"{info['sha']}..{sha}") or 0)
        if best_dist is None or dist < best_dist or (dist == best_dist and other == default):
            best, best_dist = other, dist
    return best


def linked_issue(repo, base_ref, sha, slug):
    log = git(repo, "log", "--format=%s%n%b", f"{base_ref}..{sha}", check=False) if base_ref else ""
    m = re.search(r"(?i)\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?|part of)\s+#(\d+)", log)
    if m and slug:
        return f'=HYPERLINK("https://github.com/{slug}/issues/{m.group(1)}","Issue #{m.group(1)}")'
    return ""


def squash(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def humanize(branch):
    slug = branch.split("/", 1)[-1]
    slug = re.sub(r"-\d{4}-\d{2}-\d{2}T\d{4}$", "", slug)
    slug = re.sub(r"-[a-z0-9]{6}$", "", slug) if branch.startswith("claude/") else slug
    return slug.replace("-", " ").capitalize()


def build_rows(repo, pending_times):
    name = os.path.basename(repo)
    refs = repo_refs(repo)
    heads = refs["heads"]
    default = default_branch(repo)
    prs = pull_requests(repo)
    slug = gh_slug(repo)
    bases = load_json(BASES, {})
    origin_default = git(repo, "rev-parse", "--verify", "-q", f"origin/{default}", check=False) or heads.get(default, {}).get("sha", "")
    wt_by_branch = {w["branch"]: worktree_label(repo, w) for w in refs["worktrees"] if w.get("branch")}

    items = [(b, info["sha"], None) for b, info in heads.items() if b != default]
    for w in refs["worktrees"]:
        label = worktree_label(repo, w)
        if label and w.get("detached"):
            items.append((f"{label} (detached worktree)", w["sha"], label))

    rows = []
    for branch, sha, detached_label in items:
        pr = prs.get(branch) if not detached_label else None
        base = base_branch(repo, name, branch, sha, heads, default, pr, bases, bool(detached_label))
        base_sha = heads.get(base, {}).get("sha", "")
        if pr:
            link = f'=HYPERLINK("{pr["url"]}","PR #{pr["number"]}")'
            status = {"MERGED": "merged", "OPEN": "in review", "CLOSED": "abandoned"}[pr["state"]]
            # GitHub's default PR title is the branch name; fall back to a readable slug.
            work = humanize(branch) if squash(pr["title"]) == squash(branch) else pr["title"]
        else:
            link = linked_issue(repo, base_sha, sha, slug)
            work = humanize(branch) if not detached_label else f"Worktree {detached_label}"
            merged = origin_default and sha != origin_default and is_ancestor(repo, sha, origin_default) \
                and sha != base_sha
            status = "merged" if merged else "in progress"
        label = detached_label or wt_by_branch.get(branch)
        if label and not detached_label:
            work += f" (worktree {label})"
        subject = git(repo, "log", "-1", "--format=%h %s", sha)
        times = [parse_time(git(repo, "log", "-1", "--format=%cI", sha))]
        if pr:
            times.append(parse_time(pr["updatedAt"]))
        if (name, branch) in pending_times:
            times.append(pending_times[(name, branch)])
        rows.append({"repo": name, "branch": branch, "base": base, "link": link,
                     "work": clip(work, WORK_MAX), "status": status,
                     "commit": clip(subject, COMMIT_MAX), "updated": max(times)})
    rows.sort(key=lambda r: r["updated"], reverse=True)
    summary = {"repo": name, "default": default, "current": refs["current"] or "(detached)",
               "worktrees": ", ".join(filter(None, (worktree_label(repo, w) for w in refs["worktrees"]))) or "none"}
    return rows, summary


def plan(full=False):
    """Diff fresh rows against MIRROR, the copy of what the last sync wrote.

    Only cells whose computed value changed are written, so text a person
    typed into the sheet (Work, Issue / PR, a manual status) survives until
    the fact behind that cell changes.
    """
    cfg = config()
    mirror = load_json(MIRROR, [])
    pending = read_queue()
    pending_times = {}
    for e in pending:
        key = (e["repo"], e["branch"])
        t = parse_time(e["at"])
        pending_times[key] = max(t, pending_times.get(key, t))
    old_rows = {(r[0], r[1]): (i, r) for i, r in enumerate(mirror[1:], start=2)} if mirror else {}

    fresh, summaries = [], []
    for repo in cfg["repos"]:
        if not os.path.exists(os.path.join(repo, ".git")):
            continue
        rows, summary = build_rows(repo, pending_times)
        summaries.append(summary)
        for r in rows:
            row = [r["repo"], r["branch"], r["base"], r["link"], r["work"], r["status"],
                   r["commit"], fmt_time(r["updated"])]
            old = old_rows.get((r["repo"], r["branch"]))
            if old and "/pull/" not in r["link"]:
                # Without a PR, Work and Issue / PR are set once, when the row is added.
                row[3], row[4] = old[1][3], old[1][4]
            if old and old[1][7] > row[7]:
                row[7] = old[1][7]  # Last updated never moves back
            fresh.append(row)

    summary_table = [["Repo", "Main branch", "Current branch", "Worktrees",
                      "In progress", "In review", "Merged", "Abandoned", "Total"]]
    for i, s in enumerate(summaries, start=2):
        counts = [f'=COUNTIFS(Branches!$A:$A,$A{i},Branches!$F:$F,"{st}")' for st in STATUSES]
        summary_table.append([s["repo"], s["default"], s["current"], s["worktrees"], *counts,
                              f"=COUNTIF(Branches!$A:$A,$A{i})"])
    summary_table.append([f"Synced {fmt_time(now_local())}", "", "", "", "", "", "", "", ""])
    summary_out = {"range": f"Summary!A1:I{len(summary_table)}", "formulas": summary_table}

    if full or not mirror:
        table = [HEADER] + fresh
        save_json(MIRROR + ".next", table)
        print(json.dumps({
            "mode": "full",
            "branches": {"range": f"Branches!A1:H{len(table)}", "formulas": table},
            "clear_ranges": [f"Branches!A{len(table) + 1}:H"],
            "summary": summary_out,
            "events": len(pending),
        }, indent=1))
        return

    next_mirror = [list(r) for r in mirror]
    updates, appends, checks = [], [], []
    wanted = set()
    for row in fresh:
        key = (row[0], row[1])
        wanted.add(key)
        if key not in old_rows:
            appends.append(row)
            continue
        n, old = old_rows[key]
        changed = [c for c in range(len(HEADER)) if row[c] != old[c]]
        if not changed:
            continue
        checks.append({"range": f"Branches!A{n}:B{n}", "expect": [row[0], row[1]]})
        for start, stop in runs(changed):
            updates.append({"range": f"Branches!{COLS[start]}{n}:{COLS[stop]}{n}",
                            "formulas": [row[start:stop + 1]]})
        next_mirror[n - 1] = row
    last = len(mirror)
    next_mirror += appends
    gone = sorted((n for k, (n, _) in old_rows.items() if k not in wanted), reverse=True)
    for n in gone:
        checks.append({"range": f"Branches!A{n}:B{n}", "expect": mirror[n - 1][:2]})
        del next_mirror[n - 1]
    save_json(MIRROR + ".next", next_mirror)
    print(json.dumps({
        "mode": "diff",
        "check": checks,
        "updates": updates,
        "append": {"range": f"Branches!A{last + 1}:H{last + len(appends)}", "formulas": appends} if appends else None,
        # Run after the updates and the append: deleting rows shifts everything below.
        "delete_requests": [{"deleteDimension": {"range": {"sheetId": BRANCHES_SHEET_ID, "dimension": "ROWS",
                                                          "startIndex": n - 1, "endIndex": n}}} for n in gone],
        "deleted": [" ".join(mirror[n - 1][:2]) for n in gone],
        # Only the current branch, worktrees and sync time change; the counts are formulas.
        "summary": {"range": f"Summary!C2:D{len(summary_table) - 1}",
                    "formulas": [r[2:4] for r in summary_table[1:-1]]},
        "synced": {"range": f"Summary!A{len(summary_table)}", "formulas": [[summary_table[-1][0]]]},
        "events": len(pending),
    }, indent=1))


def runs(cols):
    """[1, 2, 3, 6] -> [(1, 3), (6, 6)]"""
    out = []
    for c in cols:
        if out and c == out[-1][1] + 1:
            out[-1] = (out[-1][0], c)
        else:
            out.append((c, c))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("--hook", choices=["claude", "session", "git"], default="git")
    s.add_argument("--only", help="scan just this repo (its main checkout path)")
    pl = sub.add_parser("plan")
    pl.add_argument("--full", action="store_true", help="rewrite the whole table, sorted")
    a = sub.add_parser("ack")
    a.add_argument("--upto", type=int, required=True)
    sub.add_parser("pending")
    args = p.parse_args()

    if args.cmd == "scan":
        if args.hook == "claude":
            try:
                payload = json.load(sys.stdin)
            except ValueError:
                payload = {}
            cmd = payload.get("tool_input", {}).get("command", "")
            if not re.search(r"\bgit\b|\bgh\s+pr\b", cmd):
                return
            if re.search(r"\bgh\s+pr\s+(create|merge|close|reopen|ready)\b", cmd):
                os.makedirs(STATE_DIR, exist_ok=True)
                with open(QUEUE, "a") as fh:
                    fh.write(json.dumps({"repo": "*", "branch": "*", "event": "pr",
                                         "at": now_local().isoformat(timespec="seconds")}) + "\n")
        scan(args.hook, args.only)
    elif args.cmd == "plan":
        plan(args.full)
    elif args.cmd == "ack":
        ack(args.upto)
    elif args.cmd == "pending":
        print(json.dumps(read_queue(), indent=1))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # a hook must never break the git command or the session
        print(f"branch-tracker: {exc}", file=sys.stderr)
        sys.exit(0)
