#!/bin/bash

# Fan-out gate for the platform/ Poetry monorepo (ADR-0002, ARCHITECTURE.md §8
# step 3): one shared lock and virtualenv for platform/, then every package
# under platform/packages/ type-checked and tested on its own. ruff is not run
# here — the repo-root `ruff check .` already covers platform/.
#
# Called by pre_commit_checks.sh, pre_merge_checks.sh, the pre-push hook and CI.
# Pass --update to refresh platform/poetry.lock first (pre-merge only).
# Pass --package <name> to scope every check (pyright, mypy, pytest, behave)
# to exactly that one packages/<name> -- CI's platform-test job is a matrix
# over packages (one job, one runner, per package) and passes this instead of
# relying on diff-scoping, so each matrix job's worker-count math below (which
# divides by how many packages are running at once) sees pkg_count=1 and gives
# that single package the runner's full worker budget, instead of the 1
# worker/package it got when every package shared one job.
#
# Diff-scoping: when run as the git pre-push hook, pre-commit sets
# PRE_COMMIT_FROM_REF/PRE_COMMIT_TO_REF to the range being pushed. A manual
# run (e.g. `bash scripts/platform_checks.sh` or `pre_commit_checks.sh` from
# AGENTS.md's documented dev loop) gets none of those, so it falls back to
# diffing the working tree against the develop merge-base instead -- without
# this, every manual run pays the full fan-out even for a one-package change,
# and on this devcontainer's core/memory-based worker cap (see below) that
# means modelling-specification's ~580-test suite running on a single pytest
# worker, several minutes by itself. CI gets no default (CI is usually a
# shallow clone with no local develop ref, and a PR should see every package
# it could affect) -- only pre-push and manual local runs are ever scoped.
# If that range/diff touches no platform/ file, the whole script is a no-op
# instead of paying the full install+pyright+per-package fan-out. If it
# touches only specific packages/<name>/ paths, the fan-out below (pyright,
# mypy, pytest, behave) is scoped to just those packages -- the packages are
# deliberately isolated (own lock/venv per ADR-0002), so a change in one has
# no bearing on another's tests. A change to a shared file (platform/
# pyproject.toml, poetry.lock) falls back to checking every package, since
# that can affect all of them. --update (pre-merge only) always runs full.

set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"
# A caller's active virtualenv (e.g. the repo root's, under `poetry run` or an
# activated shell) would otherwise capture every poetry command below.
unset VIRTUAL_ENV

root="$(git rev-parse --show-toplevel)"

UPDATE_LOCK=0
PACKAGE_FILTER=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --update)
      UPDATE_LOCK=1
      shift
      ;;
    --package)
      PACKAGE_FILTER="${2:?--package requires a packages/<name> value}"
      shift 2
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 1
      ;;
  esac
done

DIFF_FROM_REF="${PRE_COMMIT_FROM_REF:-}"
DIFF_TO_REF="${PRE_COMMIT_TO_REF:-}"
diff_label="between $DIFF_FROM_REF and $DIFF_TO_REF"
if [[ "$UPDATE_LOCK" -eq 0 && -z "$PACKAGE_FILTER" && -z "$DIFF_FROM_REF" && -z "$DIFF_TO_REF" && -z "${CI:-}" ]]; then
  merge_base="$(git -C "$root" merge-base HEAD origin/develop 2>/dev/null || git -C "$root" merge-base HEAD develop 2>/dev/null || true)"
  if [[ -n "$merge_base" ]]; then
    DIFF_FROM_REF="$merge_base"
    # No second ref: `git diff <ref>` compares it to the working tree, so
    # uncommitted and staged changes are included too.
    DIFF_TO_REF=""
    diff_label="against the local develop merge-base (uncommitted changes included)"
  fi
fi

SCOPE_PACKAGES=""
if [[ -n "$PACKAGE_FILTER" ]]; then
  SCOPE_PACKAGES="$PACKAGE_FILTER"
  echo "Scoping platform/ checks to package: $PACKAGE_FILTER (explicit --package)"
elif [[ -n "$DIFF_FROM_REF" ]]; then
  changed="$(git -C "$root" diff --name-only "$DIFF_FROM_REF" ${DIFF_TO_REF:+"$DIFF_TO_REF"} -- platform/ || true)"
  if [[ -z "$changed" ]]; then
    echo "No platform/ changes $diff_label — skipping platform/ package checks."
    exit 0
  fi
  shared_changed=0
  touched_pkgs=""
  while IFS= read -r f; do
    [[ -z "$f" ]] && continue
    if [[ "$f" =~ ^platform/packages/([^/]+)/ ]]; then
      touched_pkgs+="${BASH_REMATCH[1]}"$'\n'
    else
      shared_changed=1
    fi
  done <<< "$changed"
  if [[ "$shared_changed" -eq 0 && -n "$touched_pkgs" ]]; then
    SCOPE_PACKAGES="$(printf '%s' "$touched_pkgs" | sort -u)"
    echo "Scoping platform/ checks to the packages changed $diff_label: $(tr '\n' ' ' <<< "$SCOPE_PACKAGES")"
  else
    echo "Changes $diff_label touch a shared platform/ file (pyproject.toml/poetry.lock) — running checks for every package."
  fi
fi

cd "$root/platform"

if [[ "$UPDATE_LOCK" -eq 1 ]]; then
  echo "Updating platform/poetry.lock to the latest compatible versions..."
  poetry update --no-interaction
  if ! git diff --quiet -- poetry.lock; then
    echo "platform/poetry.lock changed — review and commit it before pushing:" >&2
    git --no-pager diff --stat -- poetry.lock >&2
    exit 1
  fi
fi

echo "Checking platform/poetry.lock matches platform/pyproject.toml..."
poetry check --lock

echo "Installing the platform/ workspace..."
poetry install --no-interaction --quiet

need_playwright=0
if [[ -n "$SCOPE_PACKAGES" ]]; then
  while IFS= read -r p; do
    [[ -d "packages/$p/tests/features" ]] && need_playwright=1
  done <<< "$SCOPE_PACKAGES"
elif compgen -G "packages/*/tests/features" > /dev/null; then
  need_playwright=1
fi
if [[ "$need_playwright" -eq 1 ]]; then
  echo "Installing Playwright's Chromium browser (for behave UI scenarios)..."
  poetry run playwright install --with-deps chromium
fi

echo "Running pyright on platform/packages..."
if [[ -n "$SCOPE_PACKAGES" ]]; then
  pyright_targets=()
  while IFS= read -r p; do pyright_targets+=("packages/$p"); done <<< "$SCOPE_PACKAGES"
  poetry run pyright "${pyright_targets[@]}"
else
  poetry run pyright packages
fi

mkdir -p "$root/build"

# Each package's mypy/pytest/behave sequence is independent of every other
# package's, so they fan out as background jobs instead of a serial for-loop.
# Each gets its own mypy/pytest cache dir (both default to one shared path
# under this cwd) so concurrent runs can't race writing the same cache file.
# `set -e` only aborts the parent shell on a *foreground* failure, so each
# job's exit status is collected explicitly via `wait` below.
#
# pytest's own -n auto would pick a full core count *inside each* already-
# concurrent package job; two packages doing that at once oversubscribes the
# machine and, on this workspace's 9p/drvfs mount, reliably corrupted
# pytest-cov's per-worker SQLite file (coverage.exceptions.DataError /
# xdist "KeyError: WorkerController"). Split the core count across the
# packages running instead, so the two layers of parallelism don't compound.
if [[ -n "$SCOPE_PACKAGES" ]]; then
  pkg_count=$(printf '%s\n' "$SCOPE_PACKAGES" | sed '/^$/d' | wc -l)
else
  pkg_count=$(find packages -maxdepth 1 -mindepth 1 -type d | wc -l)
fi
pytest_workers=$(( $(nproc) / pkg_count ))
# A modelling-specification worker reaches about 950 MB. On this 8-core, 7.7 GB
# devcontainer a single-package run started 8 of them, and the OOM killer ended
# workers until xdist itself failed. Cap the count by memory as well as by core.
mem_available_mb=$(awk '/^MemAvailable:/ { print int($2 / 1024) }' /proc/meminfo 2>/dev/null || true)
if [[ -n "$mem_available_mb" ]]; then
  mem_workers=$(( mem_available_mb / 1200 / pkg_count ))
  if [[ $mem_workers -lt $pytest_workers ]]; then
    pytest_workers=$mem_workers
  fi
fi
[[ $pytest_workers -lt 1 ]] && pytest_workers=1
# Hard cap regardless of core/memory headroom: each worker's file I/O crosses
# the workspace's 9p/drvfs bridge (AGENTS.md "Known environment quirks"), and
# a scoped run (few packages, so a high core/pkg_count quotient) was pushing
# the host-side disk queue hard enough to worsen the modelling-specification
# xdist test-isolation races seen under scripts/platform_checks.sh's real
# fan-out. The budget is a TOTAL of 4 pytest workers running at once across
# every concurrently-fanned-out package job, not 4 per package job -- divide
# it by pkg_count instead of just capping each job's own worker count at 4,
# or pkg_count jobs each capped at 4 still oversubscribes up to 4*pkg_count.
total_worker_cap=$(( 4 / pkg_count ))
[[ $total_worker_cap -lt 1 ]] && total_worker_cap=1
[[ $pytest_workers -gt $total_worker_cap ]] && pytest_workers=$total_worker_cap

# Comfortably inside CI's 20-minute job timeout (platform-test in
# .github/workflows/ci.yml) so a hung behave run fails on its own terms --
# see the comment at its call site below.
BEHAVE_TIMEOUT_SECONDS="${BEHAVE_TIMEOUT_SECONDS:-600}"

run_package_checks() {
  local pkg="$1" name="$2"
  echo "── $name: mypy"
  poetry run mypy --cache-dir="$root/build/.mypy_cache_$name" "$pkg/src" "$pkg/tests"
  echo "── $name: pytest (coverage gate 90%)"
  # pytest-cov's workers each write their own SQLite coverage DB (named by
  # host+pid+random, so filenames never collide); on this workspace's
  # 9p/drvfs mount, two packages' processes doing that concurrently in the
  # *same directory* still hit sqlite3 "disk I/O error" / xdist worker
  # KeyErrors. Giving each package its own coverage data directory (not
  # just its own filename) avoids the shared-directory contention.
  local cov_dir="$root/build/.coverage_data_$name"
  mkdir -p "$cov_dir"
  COVERAGE_FILE="$cov_dir/.coverage" poetry run pytest "$pkg/tests" -n "$pytest_workers" \
    -o "cache_dir=$root/build/.pytest_cache_$name" \
    --cov="$pkg/src" --cov-fail-under=90 --cov-report=term-missing \
    --cov-report="xml:$root/build/platform-coverage-$name.xml"
  if [[ -d "$pkg/tests/features" ]]; then
    echo "── $name: behave"
    # Bounded well under CI's 20-minute job timeout (.github/workflows/ci.yml
    # platform-test): a genuine hang here (e.g. a Playwright browser/server
    # fixture that never tears down) used to run out the *job's* timeout with
    # zero console output, since this function's stdout was only ever surfaced
    # by the final `cat` below -- which a timed-out job never reaches (see the
    # `tee`-based streaming this is paired with). Failing behave itself inside
    # the gate, loudly, leaves a diagnosable failure instead of a silently
    # cancelled job.
    # Not `if ! timeout ...; then` -- `!` collapses the exit status to a
    # plain 0/1, which would have thrown away the 124 (timed out)/137 (timed
    # out, then needed SIGKILL) distinction below. `set +e` only around this
    # one command so `$?` reflects timeout's actual exit status, re-enabling
    # `set -e` immediately after (this function otherwise still relies on it
    # for mypy/pytest).
    set +e
    timeout --signal=TERM --kill-after=30s "$BEHAVE_TIMEOUT_SECONDS" poetry run behave "$pkg/tests/features"
    local behave_status=$?
    set -e
    if [[ $behave_status -ne 0 ]]; then
      if [[ $behave_status -eq 124 || $behave_status -eq 137 ]]; then
        echo "── $name: behave TIMED OUT after ${BEHAVE_TIMEOUT_SECONDS}s -- a scenario or its" \
          "teardown (browser/server fixture) never completed; this fails fast instead of" \
          "silently eating the whole CI job timeout" >&2
      fi
      return "$behave_status"
    fi
  fi
}

echo "Running per-package checks (mypy, pytest, behave) in parallel ($pytest_workers pytest worker(s) per package, $(( pytest_workers * pkg_count )) total)..."
pids=()
names=()
for pkg in packages/*/; do
  pkg="${pkg%/}"
  name="$(basename "$pkg")"
  if [[ -n "$SCOPE_PACKAGES" ]] && ! grep -qx "$name" <<< "$SCOPE_PACKAGES"; then
    echo "── $name: skipped (not touched by this push)"
    continue
  fi
  if [[ ! -d "$pkg/src" ]]; then
    # A package directory can legitimately exist with only specs/ during the
    # spec-driven workflow's pause between /speckit-plan and /speckit-tasks
    # (no src/ yet) -- not a failure, just nothing to type-check or test yet.
    echo "── $name: skipped (no $pkg/src yet)"
    continue
  fi
  # Stream each package's output live (prefixed, so concurrent packages'
  # output can be told apart) instead of buffering it all in a file to `cat`
  # only after `wait` returns below. A job that is killed by CI's job-level
  # timeout (e.g. a genuine hang the BEHAVE_TIMEOUT_SECONDS guard above
  # doesn't catch) never reaches that `wait`/`cat`, so every byte of
  # diagnostic output used to be lost with it -- this is what left the
  # investigation of a real hang with nothing but orphaned-process names to
  # go on. The subshell's own exit status (not `tee`'s) is what `wait`
  # reports, since `exec > >(...)` redirects the subshell's fd without
  # putting it last in a pipeline.
  (
    exec > >(stdbuf -oL sed "s/^/[$name] /" | tee "$root/build/platform-check-$name.log") 2>&1
    run_package_checks "$pkg" "$name"
  ) &
  pids+=("$!")
  names+=("$name")
done

status=0
for i in "${!pids[@]}"; do
  name="${names[$i]}"
  if wait "${pids[$i]}"; then
    echo "── $name: passed"
  else
    echo "── $name: FAILED"
    status=1
  fi
done

if [[ $status -ne 0 ]]; then
  exit 1
fi

echo "✅ Platform checks passed."
