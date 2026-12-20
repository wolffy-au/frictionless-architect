# Implementation Plan: Lean Model Tooling Dependency & End-to-End CLI

**Branch**: `wip/lean-model-cli` | **Date**: 2026-12-20 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from
`platform/packages/modelling-specification/specs/001-lean-model-cli/spec.md`

## Summary

Split `modelling-specification`'s dependency surface so the build/validate/render/
viewpoints/C4/derived-relationship pipeline installs without the conversational-authoring
web/LLM stack (GH #237), via a PEP 621 `authoring` extra and a documented console-script
entry point. Add a `[tool.modelling_specification]` config table (read from the nearest
`pyproject.toml`, no new dependency) with CLI-flag > env-var > config-file > default
precedence extending ADR-0045, a `pipeline` subcommand, and `viewpoint-*`/`check-derived`
subcommands exposing capabilities that previously existed only as standalone scripts
(GH #238). Closes GH #145 as superseded by ADR-0045 for the scope it listed; moves
`check_derived.py`'s logic into the package as new work under this feature instead. See
research.md for why the config-resolution logic lives entirely in `cli.py` rather than
`model_io.py`.

## Technical Context

**Language/Version**: Python 3.12 (package floor `>=3.11,<3.14`, unchanged).

**Primary Dependencies**: No new runtime dependency for the model-tooling capability. Config parsing uses
the standard-library `tomllib` (3.11+). The `authoring` extra groups the existing `fastapi`,
`uvicorn`, `litellm`, `markdown`, `nh3`, `llm-provider-config`, `digital-twin-knowledge-graph`,
`pii-gateway` — none of them move, they are only re-labelled as optional (research.md).

**Storage**: N/A — no persisted state; config is read fresh from `pyproject.toml` each
invocation (data-model.md).

**Testing**: `pytest` (existing `tests/unit/test_cli.py` extended; new `tests/unit/
test_config.py`); the dependency-boundary check parses `pyproject.toml` directly rather than
installing a second venv (research.md).

**Target Platform**: Any Python 3.11–3.13 environment that can run the CLI — this repo's own
checkout and an arbitrary downstream repository (ADR-0045's existing target).

**Project Type**: Library + CLI, inside the existing `platform/packages/modelling-specification`
Poetry package. No new package.

**Performance Goals**: None beyond existing behaviour — config discovery is one
`pyproject.toml` read per invocation, negligible next to the model build/render work it
precedes.

**Constraints**: `model_io.py`'s existing import-time constant resolution and its other
caller (`router.py`) must be unaffected (research.md); existing `FRICTIONLESS_*` env-var
behaviour and the three currently-thin skill-script wrappers (`validate.py`, `viewpoints.py`)
must keep working unchanged (FR-009, FR-012).

**Scale/Scope**: `cli.py` (new global options, deferred import, `pipeline`/`viewpoint-*`/
`check-derived` subcommands), a new `derived.py` module, `pyproject.toml` (extras + console
script), `platform/pyproject.toml` (one `extras=` addition), the skill's `check_derived.py`
(becomes a thin wrapper), README.md, this plan's own doc set, and matching tests.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Assessment |
|---|---|
| I. Code Quality | `cli.py`'s deferred-import change and new subcommands follow the existing handler-per-subcommand shape; `derived.py` is a straight port, not a redesign. Pass. |
| II. Testing Standards | New tests for config discovery/precedence/invalid-file (FR-015), the `pipeline` subcommand's success/failure paths, and the dependency-boundary assertion (FR-006); 90% coverage gate applies as usual. Pass. |
| III. UX Consistency | New subcommands match the existing `build`/`render`/`validate` argparse conventions and exit-code meanings (0/1/2); config errors name the offending setting and its source, consistent with FR-010. Pass. |
| IV. Performance | Config discovery is a single file read well under the 200ms bar; no new I/O in the hot path beyond that. Pass. |
| V. Security Practices | Config values pass through the same `env_dir`/`_model_name` validation env vars already use (no new unvalidated input path); `tomllib` is stdlib and read-only. Pass. |
| VI. State Management | The pipeline run's Build→Validate→Render states (data-model.md) are a straightforward linear sequence with one failure exit at each step, nothing concurrent or re-entrant. Pass. |
| VII–IX | Not implicated — no architecture-model-accuracy, durability/interop-format, or cross-platform concern; this is packaging/CLI, and the model's own data is untouched (Model Impact below). N/A. |
| X. Decision Traceability | Filed as an amendment to ADR-0045 (not a new ADR) — same boundary decision (packages are consumed as dependencies, never assumed co-located), extended to cover the `authoring` extra split, the config-file source, and `check_derived.py`'s move (the one script ADR-0045 explicitly left behind). ADR-0045's index entry is already marked **A** (reflected); the amendment's own reflection in `ARCHITECTURE.md` and the index line lands in the same PR (tasks.md T006), or the entry is marked **A\*** until it does. |
| XI. Concise Spec Artefacts | research.md/data-model.md/contracts/quickstart.md each state their point once; diagrams (spec.md's use-case diagrams, data-model.md's class/state diagrams, contracts/cli.md's sequence diagrams, this plan's component and activity diagrams below) are each drawn once in the artefact owning that subject; no deployment diagram, since this feature changes no deployment topology (spec.md's UML Diagram Coverage table). |

No violations. Complexity Tracking table omitted (nothing to justify).

*Post-Phase-1 re-check*: unchanged. Phase 1 confirmed no new entity needs persistence, no new
external API surface beyond the CLI contract already described, and no dependency beyond the
standard library — nothing shifts the assessment above.

## Model Impact

**None** — this is a packaging, configuration and CLI-surface change; no element,
relationship, or view id in `architecture/model/` is added, changed, or retired.

## Project Structure

### Documentation (this feature)

```text
platform/packages/modelling-specification/specs/001-lean-model-cli/
├── spec.md               # Feature spec (done)
├── plan.md               # This file
├── research.md           # Phase 0 output
├── data-model.md         # Phase 1 output
├── contracts/
│   └── cli.md            # Phase 1 output — CLI command surface + sequence diagrams
├── quickstart.md         # Phase 1 output
└── tasks.md              # Phase 2 output (/speckit-tasks)
```

### Source Code (repository root)

```plantuml
@startuml
skinparam componentStyle rectangle
package "platform/packages/modelling-specification" {
  [pyproject.toml\n(authoring extra, console script)] as Pyproject
  [cli.py\n(global config options,\npipeline/viewpoint-*/check-derived)] as Cli
  [derived.py\n(ported check_derived logic)] as Derived
  [model_io.py\n(unchanged)] as ModelIo
  [viewpoints.py\n(unchanged)] as Viewpoints
  [rendering.py\n(unchanged)] as Rendering
  [README.md\n(downstream quickstart)] as Readme
}
package "platform" {
  [pyproject.toml\n(extras = authoring)] as PlatformPyproject
}
package ".claude/skills/model-archimate/scripts" {
  [check_derived.py\n(becomes a thin wrapper)] as SkillScript
}
Cli ..> ModelIo : deferred import, after config resolution
Cli ..> Rendering : pipeline step
Cli ..> Viewpoints : viewpoint-* subcommands
Cli ..> Derived : check-derived subcommand
SkillScript ..> Cli : shells into cli.py check-derived
PlatformPyproject ..> Pyproject : installs with authoring extra
@enduml
```

**Structure Decision**: Everything lives inside the existing `modelling-specification`
package plus its own tests, the one `platform/pyproject.toml` line, and the one skill-script
wrapper rewrite — no new package, matching the existing ADR-0045 pattern of thin wrappers
shelling into this package's CLI.

### Pipeline control flow

The `pipeline` subcommand's build→validate→render sequence (data-model.md's state diagram
gives its lifecycle; this is the same flow as a process, per Principle XI):

```plantuml
@startuml
start
:write_and_validate() (build + metamodel validation);
if (errors?) then (yes)
  :report errors;
  stop
else (no)
  if (--check given?) then (yes)
    :render_diagrams(check=true);
    if (stale or orphaned diagrams?) then (yes)
      :report stale/orphan files;
      stop
    else (no)
      :report "diagrams up to date";
      stop
    endif
  else (no)
    :render_diagrams(check=false);
    :report regenerated/removed files;
    stop
  endif
endif
@enduml
```



## Complexity Tracking

Not applicable — no Constitution Check violations.
