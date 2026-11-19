#!/bin/sh
# Install the branch-tracker git hooks in every tracked repo.
# They only queue events (in ~/.claude/branch-tracker/queue.jsonl); the
# branch-tracker skill writes the queue to the sheet. Safe to re-run.
# Usage: install-git-hooks.sh [--uninstall]
set -e
TRACKER="$(cd "$(dirname "$0")" && pwd)/tracker.py"
PARENT="$(cd "$(dirname "$0")/../../../../.." && pwd)"
HOOKS="post-checkout post-commit post-merge post-rewrite reference-transaction"
MARK="# branch-tracker hook"
for repo in "$PARENT/thinking-canvas-be" "$PARENT/thinking-canvas-frontend" "$PARENT/thinking-canvas-home"; do
  [ -d "$repo/.git" ] || continue
  dir="$(git -C "$repo" rev-parse --git-path hooks)"
  case "$dir" in /*) ;; *) dir="$repo/$dir" ;; esac
  mkdir -p "$dir"
  for h in $HOOKS; do
    f="$dir/$h"
    if [ "$1" = "--uninstall" ]; then
      grep -q "$MARK" "$f" 2>/dev/null && rm "$f" && echo "removed $f"
      continue
    fi
    if [ -e "$f" ] && ! grep -q "$MARK" "$f"; then
      echo "skip $f: a hook that is not ours already exists" >&2
      continue
    fi
    if [ "$h" = "reference-transaction" ]; then
      guard='[ "$1" = committed ] || exit 0; cat >/dev/null 2>&1'
    else
      guard=':'
    fi
    cat > "$f" <<HOOK
#!/bin/sh
$MARK
$guard
( python3 "$TRACKER" scan --hook git --only "$repo" >/dev/null 2>&1 & )
exit 0
HOOK
    chmod +x "$f"
    echo "installed $f"
  done
done
