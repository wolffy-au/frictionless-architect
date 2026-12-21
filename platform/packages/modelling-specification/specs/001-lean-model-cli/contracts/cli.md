# CLI Contract: `modelling-specification`

The console-script entry point (research.md) and `python -m modelling_specification.cli`
accept the same arguments. Entity shapes are defined once in
[data-model.md](../data-model.md); this contract gives the command surface and the two
sequences that are new or changed in this feature.

## Global options (apply to every subcommand)

| Option | Meaning |
|---|---|
| `--model-dir PATH` | Overrides the model directory for this invocation only (FR-007/FR-008) |
| `--model-name NAME` | Overrides the model name for this invocation only |
| `--c4-system NAME` | Overrides the C4 system in focus for this invocation only |
| `--config PATH` | Read this TOML file's `[tool.modelling_specification]` table instead of discovering one |

## Subcommands

| Subcommand | Change in this feature |
|---|---|
| `build` | Unchanged (FR-012) |
| `render [--check] [--no-svg]` | Unchanged (FR-012) |
| `validate MODEL [--json]` | Unchanged (FR-012) |
| `pipeline [--check] [--no-svg]` | **New** (FR-011): build, then validate, then render, stopping at the first failure; `--check`/`--no-svg` pass through to the render step |
| `viewpoint-list` | **New** (FR-013): same as `viewpoints.py list` |
| `viewpoint-show SLUG` | **New** (FR-013): same as `viewpoints.py show` |
| `viewpoint-check MODEL --view NAME --viewpoint SLUG` | **New** (FR-013): same as `viewpoints.py check` |
| `check-derived MODEL [--json] [--strict]` | **New** (FR-014/FR-016): same as the skill's `check_derived.py` |

Exit codes are unchanged from the scripts/subcommands each new one is equivalent to: `0`
clean, `1` findings/violations, `2` input/config error.

## Config-resolution sequence (every subcommand)

```plantuml
@startuml
title Resolving model_dir / model_name / c4_system before dispatch
actor Engineer
participant "cli.py main()" as Cli
participant "pyproject.toml\n[tool.modelling_specification]" as Config
participant "os.environ" as Env
participant "model_io.py\n(import-time constants)" as ModelIo

Engineer -> Cli : modelling-specification <global opts> <subcommand> ...
Cli -> Config : discover nearest pyproject.toml (or --config PATH)
Config --> Cli : table (or none)
loop for each of model_dir, model_name, c4_system
  Cli -> Cli : resolve = CLI flag, else env var, else config value, else "no action"
  alt resolve came from CLI flag or config file
    Cli -> Env : os.environ[FRICTIONLESS_*] = resolve
  end
end
Cli -> ModelIo : import modelling_specification.model_io (deferred until here)
ModelIo -> Env : read FRICTIONLESS_* (env_dir / _model_name, unchanged)
alt an env var is invalid
  ModelIo --> Cli : ValueError naming the setting
  Cli --> Engineer : actionable error naming the setting and its source (FR-010)
else valid
  Cli -> Cli : dispatch to the requested subcommand's handler
end
@enduml
```

## Pipeline subcommand sequence

```plantuml
@startuml
title pipeline [--check]
actor Engineer
participant "cli.py pipeline handler" as Pipeline
participant "model_io.py" as ModelIo
participant "rendering.py" as Rendering

Engineer -> Pipeline : pipeline [--check] [--no-svg]
Pipeline -> ModelIo : write_and_validate()
alt build/validate errors
  ModelIo --> Pipeline : errors
  Pipeline --> Engineer : report errors, exit 1 or 2, stop (FR-011)
else clean
  ModelIo --> Pipeline : result (clean)
  Pipeline -> Rendering : render_diagrams(check=<--check>, svg=<not --no-svg>)
  alt --check and diagrams stale/orphaned
    Rendering --> Pipeline : stale/orphan lists
    Pipeline --> Engineer : report stale/orphan files, exit 1
  else up to date / regenerated
    Rendering --> Pipeline : regenerated/removed lists (or "up to date")
    Pipeline --> Engineer : report success, exit 0
  end
end
@enduml
```
