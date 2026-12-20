# Data Model: Lean Model Tooling Dependency & End-to-End CLI

No new persisted entities — this feature adds packaging metadata, a config-resolution rule,
and a CLI run's own transient state. See spec.md's Key Entities for the plain-language
definitions this section gives ids, fields and lifecycle for (Principle XI: this is the one
home for that detail).

## Resolved Setting

One of the three config-file-backed settings (`model_dir`, `model_name`, `c4_system`,
per Clarifications Q1), as `cli.py` resolves it from four possible sources before setting the
matching `FRICTIONLESS_*` environment variable (research.md, "Resolve config precedence in
`cli.py`").

```plantuml
@startuml
class ResolvedSetting {
  +key: "model_dir" | "model_name" | "c4_system"
  +cli_value: str | None
  +env_value: str | None
  +config_value: str | None
  +default_value: str | None
  +resolved_value: str | None
  +source: CLI | ENV | CONFIG | DEFAULT
}
class ProjectConfigTable {
  +discovered_path: Path | None
  +model_dir: str | None
  +model_name: str | None
  +c4_system: str | None
}
ResolvedSetting --> ProjectConfigTable : config_value comes from
@enduml
```

| Key | CLI flag | Environment variable | Config-file key |
|---|---|---|---|
| Model directory | `--model-dir` | `FRICTIONLESS_MODEL_DIR` | `model_dir` |
| Model name | `--model-name` | `FRICTIONLESS_MODEL_NAME` | `model_name` |
| C4 system in focus | `--c4-system` | `FRICTIONLESS_C4_SYSTEM` | `c4_system` |

**Resolution rule** (FR-008): for each key, the first present value wins, in the order CLI
flag → environment variable → config-file key → no action (existing default in
`model_io.py`/ADR-0045 applies). `source` is recorded only for diagnostics (an invalid
resolved value's error message names which source it came from, per FR-010); it is not
persisted anywhere.

**Validation rule**: whichever value wins is validated exactly once, by the existing
`env_dir`/`_model_name` functions in `model_io.py` (unchanged — research.md), after `cli.py`
sets the corresponding environment variable. An invalid config-file value is reported with
the config file's path and the offending key (FR-010); an invalid CLI-flag or env-var value
keeps its existing error text, since those paths are unchanged by this feature.

## Project-Local Configuration File

A `[tool.modelling_specification]` table, discovered by walking up from the current working
directory to the nearest `pyproject.toml`, or read directly from a path given via
`--config`. Absent entirely in a repository that has none (this repository's own
`pyproject.toml` and `platform/pyproject.toml` carry no such table, so FR-009's "unchanged
default behaviour" holds).

| Field | Type | Required | Notes |
|---|---|---|---|
| `model_dir` | string (path) | No | Resolves the same way `FRICTIONLESS_MODEL_DIR` does |
| `model_name` | string | No | Resolves the same way `FRICTIONLESS_MODEL_NAME` does |
| `c4_system` | string | No | Resolves the same way `FRICTIONLESS_C4_SYSTEM` does |

An unknown key in the table is ignored, not an error — this is a `[tool.*]` table shared with
whatever else a consumer's `pyproject.toml` carries, and other tools' tables are none of this
one's business either.

## End-to-End Pipeline Command Run

A single invocation's progress through build, validate and render, used only to decide what
to report and which exit code to return (FR-011); not persisted between runs.

```plantuml
@startuml
[*] --> Building
Building --> Validating : build succeeded
Building --> Failed : build errored
Validating --> Rendering : model is clean
Validating --> Failed : model is invalid
Rendering --> Succeeded : render (or --check) succeeded
Rendering --> Failed : stale/orphaned diagrams found with --check
Failed --> [*]
Succeeded --> [*]
@enduml
```

Each `Failed` transition's report names the step that failed (FR-011); the pipeline never
continues past it to a later step.

## Viewpoint Check / Derived-Relationship Check

Unchanged data shapes — these are the existing `viewpoints.py` conformance-check result and
the ported `derived.py` (research.md) duplicate-finding result, now reachable as `cli.py`
subcommands rather than only as standalone scripts. See `viewpoints.py`'s and the new
`derived.py`'s own result dictionaries for their fields; this feature does not change either
shape (FR-013/FR-014).
