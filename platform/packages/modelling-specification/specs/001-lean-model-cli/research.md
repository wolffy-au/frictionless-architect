# Research: Lean Model Tooling Dependency & End-to-End CLI

## Decision: Split the dependency surface with PEP 621 `[project.optional-dependencies]`

**Decision**: `pyarchimate`, `pyyaml`, `defusedxml`, `rapidfuzz` and `filelock` (what
build/validate/render/viewpoints/C4/derived-relationship checking actually import) stay
required (`[project.dependencies]`). `fastapi`, `uvicorn`, `litellm`, `markdown`, `nh3`,
`llm-provider-config`, `digital-twin-knowledge-graph` and `pii-gateway` move to a new
`authoring` extra. A clean `pip install modelling-specification` (or the equivalent Poetry
git dependency with no `extras=`) installs only the model-tooling capability; `pip install
"modelling-specification[authoring]"` additionally installs the conversational-authoring
stack. `platform/pyproject.toml`'s own path dependency on the package gains `extras =
["authoring"]`, since this repo's own install still runs the authoring service and its tests.

**Rationale**: Confirmed by import inspection (`model_io.py`, `rendering.py`,
`viewpoints.py`, `puml.py`, `c4.py` import only `pyyaml`/`pyArchimate`/`defusedxml`/stdlib);
only `app.py`/`router.py`/`ui.py` import the authoring-only packages. PEP 621 extras plus
Poetry's `optional = true` on the three path dependencies (`llm-provider-config`,
`digital-twin-knowledge-graph`, `pii-gateway`) is the standard mechanism for exactly this
split and needs no new tooling; `poetry-core>=2.0.0` (already the build backend here)
supports it.

**Alternatives considered**:

- Split into two packages (`modelling-specification` and a new
  `modelling-specification-authoring`) — rejected: duplicates ADR-0034's granularity test
  (a shared package needs a real second consumer) in reverse, and forces every downstream
  consumer of either half to track two package versions moving together for no benefit; one
  package with an opt-in extra is the standard Python idiom for "same package, optional
  capability."
- Keep one dependency list but tell consumers to `pip uninstall` what they do not need —
  rejected: fragile, undocumented, and the exact problem #237 reports.

## Decision: A documented console-script entry point, not a bare `python -m`

**Decision**: `[project.scripts]` adds `modelling-specification = "modelling_specification.cli:main"`.
The existing `python -m modelling_specification.cli ...` form keeps working unchanged (it is
how this repo's own thin wrappers already invoke it); the console script is what a downstream
consumer's shell, cron job or CI step calls after installing.

**Rationale**: FR-004 requires the entry point be usable "without needing to know or invoke an
internal module path." A `[project.scripts]` entry is the first one in this monorepo
(`platform/packages/*/pyproject.toml` has none yet) — first use of a standard, unremarkable
mechanism, not a new pattern requiring an ADR amendment on its own.

**Alternatives considered**: A wrapper shell script in the downstream example — rejected:
exactly the shell-wrapper friction #238 explicitly wants removed.

## Decision: Project-local config lives in `[tool.modelling_specification]` in `pyproject.toml`

**Decision**: The config file is not a new standalone file; it is a `[tool.modelling_specification]`
table in the nearest `pyproject.toml` found by walking up from the current working directory
(the same discovery pattern `ruff`/`mypy`/`pyright`'s own `[tool.*]` tables already use in
this repo). Three keys only, matching Clarifications Q1: `model_dir`, `model_name`,
`c4_system`. Read with the standard-library `tomllib` (Python 3.11+, matching this package's
floor) — no new dependency. An explicit `--config PATH` CLI option reads that TOML file's
`[tool.modelling_specification]` table instead of discovering one.

**Rationale**: ADR-0045's framing already assumes a downstream consumer is a Poetry project
(it is declared as a Poetry git dependency); such a project already has a `pyproject.toml`.
Reusing it avoids asking every consumer to add and remember a second config file, matches a
pattern already established in this exact repository, and costs zero new dependencies (unlike
a YAML or dedicated-format file, both of which would need a parser this package does not
already require for this purpose). `tomllib` is read-only, which is fine since nothing in this
feature writes the config file.

**Alternatives considered**:

- A standalone `modelling-specification.toml` / `.modelling-specification.yaml` file —
  rejected: one more file for a consumer to create and remember, for no capability the
  `pyproject.toml` table lacks.
- YAML (consistent with the model's own `elements.yaml` etc.) — rejected: would add a runtime
  dependency on `pyyaml`'s *parsing of arbitrary consumer TOML/YAML* for no reason, since
  `pyyaml` is already a dependency for the model files themselves, but `tomllib` costs nothing
  additional and matches the ecosystem convention for tool configuration specifically (as
  opposed to data files, which is what `elements.yaml` etc. are).

## Decision: Resolve config precedence in `cli.py`, before `model_io` is imported

**Decision**: `model_io.py`'s `HERE`/`OUT`/`THIRD_PARTY`/`MODEL_NAME` are module-level
constants computed once at import time, from `os.environ` only (ADR-0045) — every existing
caller (the chat router, this repo's own thin wrappers) depends on that import-time
resolution and is unaffected by this feature. `cli.py` currently imports `model_io` at module
scope, before `main()` runs, so a command-line flag or config-file value parsed inside
`main()` is already too late to influence `model_io`'s constants as they exist today.
`cli.py` changes to: (1) move its `from modelling_specification import model_io, rendering`
import out of module scope and into each subcommand handler (a lazy import, after step 2);
(2) add top-level `--model-dir` / `--model-name` / `--c4-system` / `--config` options, parsed
before any subcommand dispatch; (3) resolve each of the three config-file-backed settings in
that precedence order — CLI flag, then `os.environ` (left untouched if already set), then the
discovered/given config file, then no action (default) — and for a flag or config-file value
that wins, set the corresponding `FRICTIONLESS_*` environment variable before the deferred
import runs. `model_io.py` itself needs no change for this; `env_dir`/`_model_name` keep being
the single place that turns an env var into a path/name.

**Rationale**: This keeps the precedence logic in exactly one place (`cli.py`, FR-008's single
documented order) without touching `model_io.py`'s existing contract or its other caller
(`router.py`), and without introducing a second configuration-resolution code path that could
drift from ADR-0045's env-var semantics (`env_dir`'s existing validation — no NUL bytes,
must exist, etc. — still runs exactly once, on whichever value won).

**Alternatives considered**:

- Refactor `model_io.py`'s module-level constants into a function called lazily by every
  caller — rejected: touches `router.py` and every test that currently imports `model_io.HERE`
  etc. directly, for a capability only the CLI needs; far larger blast radius than this
  feature's stated scope.
- Have the CLI pass `model_dir`/`model_name`/`c4_system` as explicit function arguments through
  every subcommand handler into `model_io`/`rendering` — rejected: those modules' public
  functions (`write_and_validate`, `render_diagrams`, `validate_model`) take no such
  parameters today and are shared with `router.py`; threading new parameters through them
  everywhere is a much larger, riskier change than setting the three environment variables
  `model_io.py` already reads.

## Decision: The pipeline subcommand accepts the same staleness-check option as `render`

**Decision**: Per Clarifications Q2, `cli.py` gains a `pipeline` subcommand (`build`, then
`validate`, then `render`, stopping at the first failure) that takes the same `--check` /
`--no-svg` options `render` already has, passed through to its own render step.

**Rationale**: Already resolved in spec.md Clarifications; recorded here only so `tasks.md`
has one place that states the resulting CLI shape: `pipeline [--check] [--no-svg]`.

**Alternatives considered**: None re-litigated — see Clarifications Q2 for the alternative
considered and rejected (keeping staleness-checking render-only).

## Decision: Move `check_derived.py`'s logic into a new `modelling_specification.derived` module

**Decision**: A new module, `modelling_specification/derived.py`, gets the ported
`check()` function, `SERVING_EXCEPTIONS`, `IT4IT_FLOW_EXCEPTION_REASON` and
`_accepted_reason()` verbatim from `.claude/skills/model-archimate/scripts/check_derived.py`,
plus its own `main()`/argparse so it stays runnable standalone
(`python -m modelling_specification.derived MODEL [--json] [--strict]`), matching the
pattern ADR-0045 already used for `viewpoints.py`/`puml.py`/`c4.py`. `cli.py` gains a
`check-derived` subcommand that calls `derived.check()` directly (mirroring how `validate`
already calls `model_io.validate_model()` directly, rather than shelling out). The skill
script becomes a thin wrapper shelling into `python -m modelling_specification.cli
check-derived`, matching `validate.py`'s existing wrapper pattern.

**Rationale**: FR-014/FR-016 require this check to exist in the installable package, not only
reachable from this repository's own `.claude/skills/` tree, so a downstream consumer that
installs the model-tooling capability gets it too — this is exactly the gap ADR-0045 Consequences
flagged (`check_derived.py` "deliberately not moved" because, at the time, it had no
automated pipeline caller) and is why this is filed as an amendment to ADR-0045 rather than a
new ADR: it is the same boundary decision, extended to cover a script ADR-0045 explicitly
chose to leave behind.

**Alternatives considered**: Fold `derived.py`'s logic directly into `model_io.py` next to
`_check_derived_goal_edges` — rejected: `model_io.py`'s docstring already documents that the
two deliberately overlap but serve different purposes (build-time blocking check vs. advisory
sweep); merging the modules would blur that documented boundary for no benefit.

## Decision: Test the dependency-boundary claim by parsing `pyproject.toml`, not a second venv

**Decision**: FR-006's test reads `platform/packages/modelling-specification/pyproject.toml`
(via `tomllib`, already a project dependency of the test environment through Python's
standard library) and asserts that none of the known authoring-only package names appear in
`[project.dependencies]` — only in `[project.optional-dependencies].authoring`. This runs in
the existing `pytest` suite; it does not spin up a second virtual environment.

**Rationale**: The platform's own dev environment installs every package including the
`authoring` extra (`platform/pyproject.toml`), so there is no venv inside the normal test run
that actually lacks `fastapi` et al. to assert against; the question FR-006 asks — "is the
boundary declared correctly" — is fully answerable by inspecting the declaration itself.
Actually installing the model-tooling capability alone (no `authoring` extra) and confirming
it imports and runs is exactly what
User Story 1's quickstart (`quickstart.md`) demonstrates by hand/in CI for a downstream
project; duplicating that as a second in-repo venv per pytest run would be slow and is not
needed to catch the regression this requirement guards against (a dependency moved to the
wrong table).

**Alternatives considered**: A CI job that `pip install`s only the base package into a throwaway
venv and asserts `fastapi` is absent — valuable as an integration-level check, noted as a
`tasks.md` candidate, but not a substitute for the fast, deterministic unit test above.

## Non-goals carried over from spec.md Assumptions

- The model-tooling capability's exact distribution/publishing mechanism beyond "a Poetry git
  dependency with `subdirectory=`" (already how ADR-0045 describes installing this package
  elsewhere) — no new publishing pipeline (e.g. to PyPI) is in scope.
- A version-compatibility guarantee specific to this dependency — deferred to the repository's
  existing release process per Clarifications Q3.
- Issue #192 (web UI for loading/saving an arbitrary model directory) — out of scope, different
  layer, per spec.md Assumptions.
