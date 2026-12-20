---

description: "Task list for the lean model tooling dependency and end-to-end CLI (GH #237, #238, #145)"
---

# Tasks: Lean Model Tooling Dependency & End-to-End CLI

**Input**: Design documents from `platform/packages/modelling-specification/specs/001-lean-model-cli/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/cli.md, quickstart.md

**Tests**: Included — this package's existing convention (Constitution Principle II) writes
`pytest` tests alongside the change.

**Organization**: Grouped by the three user stories in spec.md (US1 = lean install, US2 =
project-local config, US3 = pipeline + exposed checks), after Setup and one Foundational
phase US2/US3 share. US1 does not depend on the Foundational phase (see Dependencies below) —
it is pure packaging/documentation and touches none of the `cli.py` config-resolution
machinery Foundational builds.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no unmet dependencies)
- **[Story]**: Maps to spec.md's US1/US2/US3
- File paths are exact and relative to the repository root

## Phase 1: Setup

- [ ] T001 [P] In `platform/packages/modelling-specification/pyproject.toml`, move `fastapi`,
  `uvicorn`, `litellm`, `markdown`, `nh3`, `llm-provider-config`, `digital-twin-knowledge-graph`,
  `pii-gateway` out of `[project.dependencies]` into a new `[project.optional-dependencies]`
  table under the key `authoring`; mark the three path dependencies `optional = true` in
  `[tool.poetry.dependencies]` (research.md, "Split the dependency surface"). `pyarchimate`,
  `pyyaml`, `defusedxml`, `rapidfuzz`, `filelock` stay in `[project.dependencies]`.
- [ ] T002 [P] In the same file, add `[project.scripts]` with
  `modelling-specification = "modelling_specification.cli:main"` (research.md, "console-script
  entry point").
- [ ] T003 In `platform/pyproject.toml`, change the `modelling-specification` path dependency
  to `{ path = "packages/modelling-specification", extras = ["authoring"], develop = true }`
  — this repo's own checkout still runs the authoring service and its tests.
- [ ] T004 Refresh both Poetry locks (`platform/poetry.lock` via `poetry lock` run from
  `platform/`, and the repo-root `poetry.lock`) to pick up T001–T003's `pyproject.toml`
  changes. Depends on T001, T002, T003.

---

## Phase 2: Foundational (Blocking Prerequisites for US2 and US3)

**Purpose**: The config-resolution machinery US2 configures and US3's new subcommands rely
on (every subcommand must respect `--model-dir`/`--model-name`/`--c4-system`/`--config` and
the config-file/env-var fallback chain per FR-008), and recording/reflecting the governing
ADR decision (Constitution Principle X).

**⚠️ CRITICAL**: US2 and US3 depend on this phase. US1 does not.

- [ ] T005 Draft an amendment to `docs/adr/0045-tool-model-separation-for-multi-tenant-use.md`
  recording three extensions to its existing decision: (1) the `authoring` extra split
  (T001–T003), (2) the `[tool.modelling_specification]` config-file source added alongside the
  existing `FRICTIONLESS_*` env vars (T007–T011 below), (3) `check_derived.py`'s logic moving
  into the package (T019 below) — the one script ADR-0045's Consequences section explicitly
  left behind, now brought in line with `validate.py`/`viewpoints.py`. Per Constitution
  Principle X, filed as an amendment, not a new ADR (plan.md Constitution Check).
- [ ] T006 Update `ARCHITECTURE.md`'s `modelling-specification` package narrative to mention
  the `authoring` extra and the `[tool.modelling_specification]` config-file source, and
  update `docs/adr/README.md`'s `0045` index line to summarize the amendment. Constitution
  Principle X requires an Accepted ADR's reflection in `ARCHITECTURE.md` in the same PR as the
  amendment — ADR-0045's index entry is already marked **A** (reflected); if this task lands
  in a separate commit from T005 within the same PR, mark the index entry **A\*** until it
  does. Depends on T005.
- [ ] T007 [P] In `platform/packages/modelling-specification/src/modelling_specification/cli.py`,
  add a `_load_config_table(explicit_path: str | None) -> dict[str, str]` function: if
  `explicit_path` is given, read that TOML file's `[tool.modelling_specification]` table via
  the standard-library `tomllib`; otherwise walk up from `Path.cwd()` to the nearest
  `pyproject.toml` and read the same table there (empty dict if none found or the table is
  absent). Only `model_dir`, `model_name`, `c4_system` keys are read; any other key in the
  table is ignored (data-model.md, "Project-Local Configuration File").
- [ ] T008 In `cli.py`, add `--model-dir`, `--model-name`, `--c4-system`, `--config` options to
  the top-level `argparse.ArgumentParser` (`ap`), before `add_subparsers()`, so they are
  parsed regardless of which subcommand is given (contracts/cli.md, "Global options").
- [ ] T009 In `cli.py`'s `main()`, after parsing args and before dispatch, resolve each of
  `model_dir`/`model_name`/`c4_system` in precedence order — the parsed CLI flag, else the
  matching `FRICTIONLESS_*` environment variable if already set, else the config table from
  T007, else no action — and for a value that came from the CLI flag or the config table
  (never for one already in the environment), set the matching `FRICTIONLESS_MODEL_DIR` /
  `FRICTIONLESS_MODEL_NAME` / `FRICTIONLESS_C4_SYSTEM` environment variable (data-model.md,
  "Resolved Setting"; FR-008). Depends on T007, T008.
- [ ] T010 In `cli.py`, move `from modelling_specification import model_io, rendering` out of
  module scope and into each subcommand handler function (`_build`, `_render`, `_validate`,
  and the new handlers added in Phase 5) immediately before first use, so the import — and
  therefore `model_io.py`'s import-time constant resolution — happens after T009's environment
  variables are set, not before (research.md, "Resolve config precedence in `cli.py`, before
  `model_io` is imported"). Depends on T009.
- [ ] T011 In `cli.py`, catch the `ValueError` `model_io.env_dir`/`_model_name` already raise
  for an invalid value, and re-raise or print it with the offending setting's name and which
  source produced it (CLI flag, environment variable, or the config file's path) so the error
  is actionable per FR-010, rather than only the existing bare message. Depends on T010.

**Checkpoint**: Every subcommand now resolves `model_dir`/`model_name`/`c4_system` through the
same CLI-flag > env-var > config-file > default chain, and the governing ADR amendment is
drafted and reflected; US2 and US3 can proceed.

---

## Phase 3: User Story 1 - Install only the model tooling, not the authoring service (Priority: P1) 🎯 MVP

**Goal**: A downstream project installs the `modelling-specification` model-tooling capability
with no `extras=` and gets a working build/validate/render pipeline with none of the
conversational-authoring-only packages present.

**Independent Test**: From a clean external project, declare the dependency with no extras,
install it, run `build`/`validate`/`render` against a minimal example model, and confirm none
of the authoring-only packages are installed (spec.md US1 Independent Test).

### Tests for User Story 1

- [ ] T012 [P] [US1] Add `platform/packages/modelling-specification/tests/unit/test_packaging.py`:
  parse `pyproject.toml` with `tomllib` and assert that none of `fastapi`, `uvicorn`,
  `litellm`, `markdown`, `nh3`, `llm-provider-config`, `digital-twin-knowledge-graph`,
  `pii-gateway` appear in `[project.dependencies]` — only under
  `[project.optional-dependencies].authoring` (FR-006; research.md, "Test the
  dependency-boundary claim by parsing `pyproject.toml`"). Depends on T001.

### Implementation for User Story 1

- [ ] T013 [US1] In `platform/packages/modelling-specification/README.md`, document the
  `authoring` extra, the console-script entry point (alongside the existing `python -m`
  form), and a minimal external-consumer `pyproject.toml` snippet with install, version-pin
  and upgrade guidance that links to the repository's existing release process rather than
  stating a new compatibility guarantee (FR-004, FR-005; Clarifications Q3). Depends on T001,
  T002.
- [ ] T014 [US1] Manually run quickstart.md's "Downstream consumer: install and run the
  model-tooling capability" section end to end (a scratch project, or a temporary venv in
  `/tmp`/the scratchpad directory) and fix any drift found between the documented commands
  and actual behaviour. Depends on T001, T002, T004, T013.

**Checkpoint**: User Story 1 is fully functional and testable independently of Phases 2, 4, 5.

---

## Phase 4: User Story 2 - Configure the model location once, in a project file (Priority: P2)

**Goal**: A project-local `[tool.modelling_specification]` table sets `model_dir`/
`model_name`/`c4_system`, with CLI-flag > env-var > config-file > default precedence.

**Independent Test**: Create a config-file-only setup (no env vars), confirm every subcommand
picks it up; confirm an env var and then a CLI flag each win over it in turn; confirm an
invalid config file produces an actionable error (spec.md US2 Independent Test).

### Tests for User Story 2

- [ ] T015 [P] [US2] Add `platform/packages/modelling-specification/tests/unit/test_config.py`
  covering: config-file-only resolution (FR-007), an environment variable overriding the
  config file (FR-008 scenario 2), a CLI flag overriding both (FR-008 scenario 3), no config
  file/env var/flag leaving this repository's own default behaviour unchanged (FR-009), and a
  malformed or nonexistent-directory config value producing an error naming the setting and
  the config file's path (FR-010). Depends on T007–T011.

### Implementation for User Story 2

- [ ] T016 [US2] In `platform/packages/modelling-specification/README.md`, document the
  `[tool.modelling_specification]` table (the three keys, data-model.md's schema) and the
  CLI-flag > env-var > config-file > default precedence order, as an amendment to the existing
  ADR-0045 environment-variable table (FR-005, FR-007, FR-008). Depends on T005, T006, T007–T011.
- [ ] T017 [US2] Manually run quickstart.md's "Downstream consumer: configure once" section
  (the `[tool.modelling_specification]` example) and fix any drift found. Depends on T007–T011,
  T016.

**Checkpoint**: User Stories 1 AND 2 both work independently.

---

## Phase 5: User Story 3 - Run the full pipeline, and every check, through one installed tool (Priority: P3)

**Goal**: One `pipeline` subcommand runs build/validate/render in sequence (with the same
staleness-check option `render` has); viewpoint and derived-relationship checks are ordinary
subcommands of the same tool.

**Independent Test**: Run `pipeline` against a valid and an invalid model; run it with the
staleness-check option against stale diagrams; run the viewpoint-listing/-check and
derived-relationship subcommands and confirm their output matches the previous standalone
scripts (spec.md US3 Independent Test).

### Tests for User Story 3

- [ ] T018 [P] [US3] Extend `platform/packages/modelling-specification/tests/unit/test_cli.py`
  with: `pipeline` on a valid model running build→validate→render and reporting success
  (FR-011 scenario 1); `pipeline` on an invalid model stopping after validation, before
  render, with a non-zero exit (FR-011 scenario 2); `pipeline --check` against stale/orphaned
  diagrams reporting them and exiting non-zero without regenerating (FR-011, Clarifications
  Q2); the existing `build`/`render`/`validate` subcommands unchanged (FR-012 regression
  check). Depends on T019.

### Implementation for User Story 3

- [ ] T019 [US3] In `cli.py`, add a `pipeline` subcommand with `--check`/`--no-svg` options:
  call `model_io.write_and_validate()`; on any error, report and return non-zero without
  calling render; on success, call `rendering.render_diagrams(check=args.check,
  svg=not args.no_svg)` and report per its `code`/`stale`/`orphan` result, matching `_render`'s
  existing reporting shape (FR-011; data-model.md, "End-to-End Pipeline Command Run";
  contracts/cli.md, "Pipeline subcommand sequence"; plan.md's new pipeline activity diagram).
  Depends on T010.
- [ ] T020 [P] [US3] Create
  `platform/packages/modelling-specification/src/modelling_specification/derived.py`: port
  `check()`, `SERVING_EXCEPTIONS`, `IT4IT_FLOW_EXCEPTION_REASON` and `_accepted_reason()`
  verbatim from `.claude/skills/model-archimate/scripts/check_derived.py`, plus a
  `main()`/argparse pair (`MODEL [--json] [--strict]`) so it stays runnable standalone via
  `python -m modelling_specification.derived`, matching `viewpoints.py`'s existing pattern
  (FR-014, FR-016; research.md, "Move `check_derived.py`'s logic into a new
  `modelling_specification.derived` module"). Depends on T005.
- [ ] T021 [US3] In `cli.py`, add `viewpoint-list`, `viewpoint-show SLUG`, and
  `viewpoint-check MODEL --view NAME --viewpoint SLUG` subcommands that call
  `modelling_specification.viewpoints`' existing `list`/`show`/`check` logic directly
  (FR-013; contracts/cli.md subcommand table). Depends on T010.
- [ ] T022 [US3] In `cli.py`, add a `check-derived MODEL [--json] [--strict]` subcommand that
  calls `derived.check()` directly and reports in the same format
  `check_derived.py`'s own `main()` does (FR-014). Depends on T020, T010.
- [ ] T023 [US3] Rewrite `.claude/skills/model-archimate/scripts/check_derived.py` as a thin
  wrapper shelling into `poetry run python -m modelling_specification.cli check-derived`,
  matching `validate.py`'s existing wrapper pattern exactly (imports, `PLATFORM` path,
  `subprocess.run`) (FR-016). Depends on T022.
- [ ] T024 [P] [US3] Add `platform/packages/modelling-specification/tests/unit/test_derived.py`
  asserting `derived.check()` produces the same findings/`unexplained_count`/`clean` shape the
  ported logic always has, including at least one accepted-exception case and the
  all-accepted / none-accepted extremes (spec.md Edge Cases; FR-014). Depends on T020.
- [ ] T025 [P] [US3] Extend `tests/unit/test_cli.py` with `viewpoint-list`/`viewpoint-show`/
  `viewpoint-check`/`check-derived` subcommand tests asserting output equivalent to the
  standalone scripts, including `--json` mode (FR-013, FR-014). Depends on T021, T022.
- [ ] T026 [US3] In `platform/packages/modelling-specification/README.md`, document `pipeline`,
  `viewpoint-list`/`viewpoint-show`/`viewpoint-check`, and `check-derived`, and note that the
  skill script at `.claude/skills/model-archimate/scripts/check_derived.py` is now a thin
  wrapper (FR-005). Depends on T019, T021, T022, T023.

**Checkpoint**: All three user stories are independently functional.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Gate compliance and closing out the superseded issue.

- [ ] T027 [P] Run `ruff check`, `pyright`, `mypy` and `pymarkdown` on every file this feature
  touched and fix any finding.
- [ ] T028 [P] Run quickstart.md's full automated-validation command block
  (`test_cli.py`, `test_modelling_specification_package.py`, `test_config.py`,
  `test_packaging.py`, `test_derived.py`) and confirm the package's coverage stays at or
  above 90% (Constitution Principle II).
- [ ] T029 Run `bash scripts/pre_commit_checks.sh` and `bash scripts/platform_checks.sh` from
  the repository root — this includes `platform/packages/modelling-specification/tests/api/*`
  and `tests/features/*`, which exercise the authoring-extra-installed path (`app.py`/
  `router.py`/`ui.py`) and must still pass unchanged after T001's dependency split (FR-003);
  fix any gate failure.
- [ ] T030 Close GitHub issue #145 as superseded by ADR-0045 (and its amendment from T005/T006),
  with a comment pointing at the ADR and at this feature's spec.md Assumptions entry
  explaining why no further code change is needed for #145's listed scope.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — can start immediately.
- **Foundational (Phase 2)**: Depends on Setup only insofar as T004's lock refresh should land
  first so `tomllib`/`pyproject.toml` edits in Phase 2 aren't fighting an unresolved lock;
  otherwise independent of Setup. **Blocks US2 (Phase 4) and US3 (Phase 5), not US1 (Phase 3).**
- **US1 (Phase 3)**: Depends only on Setup (Phase 1, specifically T001/T002/T004).
- **US2 (Phase 4)**: Depends on Foundational (Phase 2).
- **US3 (Phase 5)**: Depends on Foundational (Phase 2) for T019/T021/T022 (every new
  subcommand dispatches through the same deferred-import/config-resolution path T010
  establishes).
- **Polish (Phase 6)**: Depends on all three user stories being complete.

### User Story Dependencies

- **US1 (P1)**: No dependency on US2 or US3 — independently shippable first (MVP).
- **US2 (P2)**: No dependency on US1; depends on Foundational.
- **US3 (P3)**: No functional dependency on US1 or US2's own deliverables, but shares
  Foundational's config-resolution plumbing with US2.

### Parallel Opportunities

- T001, T002 (different sections of the same `pyproject.toml`, but both are small/isolated
  edits — treat as parallel-safe if assigning to different people; otherwise do sequentially
  in one pass).
- T007 can start in parallel with T005/T006 (different files).
- T012 (US1 test) can be written in parallel with T013 (US1 docs).
- T015 (US2 test) can be written as soon as Foundational lands, in parallel with T016 (US2
  docs).
- T020 (new `derived.py`) can be written in parallel with T018 (US3 pipeline tests), since
  they touch different files and T018 depends on T019, not T020.
- T024, T025 (new test files/additions) can run in parallel with each other once their
  respective implementation tasks (T020, T021/T022) land.
- T027, T028 in Polish can run in parallel.

---

## Parallel Example: User Story 3

```bash
# Once Foundational (Phase 2) is done, these can proceed together:
Task: "Create derived.py porting check_derived.py's logic (T020)"
Task: "Add pipeline subcommand to cli.py (T019)"

# Once T019/T020/T021/T022 land, these test additions are independent of each other:
Task: "Add test_derived.py (T024)"
Task: "Extend test_cli.py with pipeline/viewpoint-*/check-derived tests (T025)"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup.
2. Complete Phase 3: User Story 1 — skip Phase 2 (Foundational), since US1 does not need it.
3. **STOP and VALIDATE**: run quickstart.md's User Story 1 section against a clean external
   project.
4. This alone closes GH #237's acceptance criteria.

### Incremental Delivery

1. Setup → US1 → validate → that alone is a shippable increment (closes #237).
2. Foundational → US2 → validate → config-file support lands (part of #238).
3. US3 → validate → pipeline + exposed checks land (rest of #238); close #145 (T030).
4. Polish (Phase 6) gates the whole feature before merge.
