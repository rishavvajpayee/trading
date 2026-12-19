#!/usr/bin/env bash
# Purge binance/.env from git history and scan for leaked secrets.
#
# Usage:
#   purge_env_history.sh rewrite <repo-url> [workdir]
#   OWNER_APPROVAL_REF=<ref> purge_env_history.sh push <workdir> <repo-url>
#
# Ordered checklist:
#   1. Run `rewrite` (mirror clone, scan, filter-repo, verify, rescan).
#   2. Review the report (post it only in a private channel).
#   3. Owner approves; note the approval reference.
#   4. Run `push` with OWNER_APPROVAL_REF set.
#   5. Confirm on GitHub that binance/.env is absent on all 5 branches.
#   6. Commit the .gitignore change (binance/.env) on rewritten master.
#   7. Rotate the Binance API key and secret; revoke any Gmail app password.
# Collaborators must re-clone or hard-reset, because SHAs change.
set -euo pipefail

TARGET="binance/.env"

checklist() {
  cat <<'EOF'
Checklist: review report -> owner approval -> push -> confirm binance/.env
absent on all 5 branches on GitHub -> commit .gitignore on master ->
rotate Binance key/secret and revoke any Gmail app password.
Collaborators must re-clone or hard-reset (SHAs change).
EOF
}

# scan <repo-dir> <label>: prints "commit path pattern" lines and counts only.
scan() {
  local dir="$1" label="$2" out
  out="$(mktemp)"
  echo "== Secret scan: ${label} =="
  (
    cd "$dir"
    local names=(binance_assignment token64 gmail_app_password)
    local pats=(
      'BINANCE_(API_)?(KEY|SECRET)[[:space:]]*[=:]'
      '(^|[^A-Za-z0-9])[A-Za-z0-9]{64}([^A-Za-z0-9]|$)'
      '(gmail|smtp|password)[^[:cntrl:]]{0,40}[A-Za-z]{4} ?[A-Za-z]{4} ?[A-Za-z]{4} ?[A-Za-z]{4}([^A-Za-z]|$)'
    )
    local i c
    git rev-list --all | while read -r c; do
      for i in 0 1 2; do
        git grep -I -l -i -E -e "${pats[$i]}" "$c" -- 2>/dev/null |
          sed -e "s/^[^:]*:\(.*\)$/${c} \1 ${names[$i]}/" || true
      done
    done
  ) >"$out" || true
  cat "$out"
  echo "-- counts per pattern --"
  if [ -s "$out" ]; then
    awk '{c[$3]++} END {for (k in c) print k, c[k]}' "$out"
  else
    echo "none found"
  fi
  rm -f "$out"
}

cmd_rewrite() {
  local url="${1:?repo-url required}" work="${2:-}"
  if ! git filter-repo --version >/dev/null 2>&1; then
    pip install git-filter-repo
  fi
  if [ -z "$work" ]; then
    work="$(mktemp -d)"
  else
    mkdir -p "$work"
  fi
  git clone --mirror "$url" "$work/mirror.git"
  cd "$work/mirror.git"
  scan . "before"
  git filter-repo --invert-paths --path "$TARGET" --force
  local left
  left="$(git log --all --oneline -- "$TARGET")"
  if [ -n "$left" ]; then
    echo "ERROR: $TARGET still present in history" >&2
    exit 1
  fi
  scan . "after"
  echo "Branches that would be pushed:"
  git for-each-ref --format='%(refname:short)' refs/heads
  echo "WAITING FOR OWNER APPROVAL"
  echo "Workdir: $work/mirror.git"
  checklist
}

cmd_push() {
  local work="${1:?workdir required}" url="${2:?repo-url required}"
  if [ -z "${OWNER_APPROVAL_REF:-}" ]; then
    echo "Refusing to push: OWNER_APPROVAL_REF is not set" >&2
    exit 2
  fi
  echo "Owner approval ref: ${OWNER_APPROVAL_REF} at $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  cd "$work"
  git remote add origin "$url"
  git push --force origin 'refs/heads/*:refs/heads/*'
  checklist
}

case "${1:-}" in
  rewrite) shift; cmd_rewrite "$@" ;;
  push) shift; cmd_push "$@" ;;
  *) echo "usage: $0 rewrite <repo-url> [workdir] | push <workdir> <repo-url>" >&2; exit 64 ;;
esac
