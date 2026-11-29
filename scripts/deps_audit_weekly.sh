#!/bin/bash
# Weekly dependency refresh: the root poetry.lock, platform/poetry.lock, pre-commit hook versions, and the
# third_party/ submodules. Supersedes the old scripts/update-all.sh (folded into the same worktree/report-only
# pattern as the other scripts/*_weekly.sh audits — see scripts/register_audit_reminders.ps1). Mechanical, so
# unlike the other weeklies it runs no Claude agent: there is no judgement call here, just "is a newer
# compatible version available."
#
# By default: opens (or reuses) worktree ../<repo>-deps-audit on chore/deps-refresh-<date>, refreshes both
# Poetry locks, pre-commit hook pins and the submodules, commits each changed area as its own Conventional
# Commit (chore(deps): ..., chore: ...), then runs the full gate (scripts/pre_merge_checks.sh) — committing
# first so that script's own lock-drift check sees a clean, current lock rather than this refresh's diff. If
# the gate fails, the commits stay on the branch for you to fix. It never pushes, opens a PR or merges —
# review the branch and push it yourself.
# --report-only: checks for drift without changing anything (a dry-run on both locks, a pre-commit autoupdate
# dry run, and each submodule's checked-out SHA against its remote default branch); writes
# .cache/deps-audit/<date>.md and exits non-zero if anything is stale.
#
# Usage: scripts/deps_audit_weekly.sh [--report-only]

set -euo pipefail
export PATH="$HOME/.local/bin:$PATH"

REPORT_ONLY=0
[ "${1:-}" = "--report-only" ] && REPORT_ONLY=1

ROOT="$(git rev-parse --show-toplevel)"
cd "$ROOT"
OUT_NAME=deps-audit
STAMP="$(date +%F)"

if [ "$REPORT_ONLY" = 1 ]; then
  OUT_DIR="$ROOT/.cache/$OUT_NAME"
  mkdir -p "$OUT_DIR"
  OUT="$OUT_DIR/$STAMP.md"
  {
    echo "## Findings"
    echo
    echo "### Root poetry.lock"
    poetry update --dry-run 2>&1 || true
    echo
    echo "### platform/poetry.lock"
    (cd platform && poetry update --dry-run 2>&1) || true
    echo
    echo "### pre-commit hook versions"
    poetry run pre-commit autoupdate --dry-run 2>&1 || true
    echo
    echo "### third_party/ submodules"
    git submodule foreach --quiet '
      default_branch="$(git remote show origin | sed -n "s/.*HEAD branch: //p")"
      git fetch -q origin "$default_branch"
      current="$(git rev-parse --short HEAD)"
      latest="$(git rev-parse --short "origin/$default_branch")"
      if [ "$current" = "$latest" ]; then
        echo "$path: up to date ($current)"
      else
        echo "$path: $current -> $latest available on $default_branch"
      fi
    ' 2>&1 || true
  } > "$OUT"
  echo "Done: $OUT"
  grep -qE 'Updating|available on' "$OUT" && { echo "Drift found, see $OUT"; exit 1; }
  exit 0
fi

# Session mode: worktree + refresh + gate + commit.
WT="$(dirname "$ROOT")/$(basename "$ROOT")-$OUT_NAME"
BRANCH="chore/deps-refresh-$STAMP"
git worktree prune
if git worktree list --porcelain | grep -qxF "worktree $WT"; then
  echo "Reusing worktree $WT ($(git -C "$WT" rev-parse --abbrev-ref HEAD))"
else
  [ ! -e "$WT" ] || { echo "ERROR: $WT exists but is not a worktree of $ROOT; move it aside first" >&2; exit 1; }
  mkdir "$WT" 2>/dev/null || { sudo mkdir "$WT" && sudo chown "$(id -u):$(id -g)" "$WT"; }
  if git rev-parse --verify --quiet "refs/heads/$BRANCH" >/dev/null; then
    git worktree add "$WT" "$BRANCH" >/dev/null
  else
    git worktree add -b "$BRANCH" "$WT" develop >/dev/null
  fi
  echo "Created worktree $WT ($BRANCH)"
fi
# The shared .git lives on drvfs, owned by another UID (AGENTS.md "Known environment quirks").
git config --global --get-all safe.directory 2>/dev/null | grep -qxF "$WT" || git config --global --add safe.directory "$WT"
# pre_merge_checks.sh reads SNYK_TOKEN from the gitignored .env; link the main checkout's.
[ -e "$ROOT/.env" ] && [ ! -e "$WT/.env" ] && ln -s "$ROOT/.env" "$WT/.env"

cd "$WT"
echo "Updating root poetry.lock..."
poetry update
poetry install

echo "Updating platform/poetry.lock..."
(cd platform && poetry update && poetry install)

echo "Updating pre-commit hook versions..."
poetry run pre-commit autoupdate

echo "Updating third_party/ submodules..."
# Submodule clone/checkout steps chmod .git/modules/.../config.lock, which
# fails EPERM unprivileged on this workspace's drvfs mount (see AGENTS.md's
# "Known environment quirks"); sudo sidesteps the UID-mapping check that
# causes it.
sudo git submodule update --remote --merge --recursive

if [ -z "$(git status --porcelain)" ]; then
  echo "Nothing to refresh this week."
  exit 0
fi

echo "--- refreshed ---"
git status --porcelain

# Commit before gating: pre_merge_checks.sh's own lock-drift check runs
# `poetry update` and fails if poetry.lock differs from the last commit —
# which it always would here, since the refresh above is still uncommitted.
# Committing first means that check instead finds a clean, current lock.
# If the gate then fails, these commits stay on the branch for you to fix.
commit_path() {
  # `git commit -- <path>` commits only that path's changes regardless of
  # what else is staged, so a stray `git add` from an earlier interrupted
  # run can't bleed into this commit (plain `git add "$1"; git commit`
  # would commit the whole index).
  git diff --quiet -- "$1" 2>/dev/null && [ -z "$(git status --porcelain -- "$1")" ] && return 0
  git commit -m "$2" -- "$1"
}
# .pre-commit-config.yaml first: the pre-commit framework refuses to run
# hooks for any commit while its own config has unstaged changes, so the
# other commits below would otherwise fail with "pre-commit configuration
# is unstaged".
commit_path .pre-commit-config.yaml "chore: bump pre-commit hook versions"
commit_path poetry.lock "chore(deps): refresh poetry.lock"
commit_path platform/poetry.lock "chore(deps): refresh platform/poetry.lock"
git diff --quiet -- third_party 2>/dev/null && [ -z "$(git status --porcelain -- third_party)" ] || git commit -m "chore(deps): bump third_party submodules" -- third_party

bash scripts/pre_merge_checks.sh

echo "Refreshed, gated and committed on $BRANCH in $WT. Review and push yourself when ready."
