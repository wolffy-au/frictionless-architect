# Quickstart: Lean Model Tooling Dependency & End-to-End CLI

Command surface is in [contracts/cli.md](contracts/cli.md); config fields are in
[data-model.md](data-model.md). This guide is the downstream-consumer walkthrough FR-005
requires, plus the in-repo automated checks.

## Downstream consumer: install and run the model-tooling capability (User Story 1)

In a new project's `pyproject.toml`:

```toml
[tool.poetry.dependencies]
modelling-specification = { git = "<this repo>", subdirectory = "platform/packages/modelling-specification" }
```

```bash
poetry install
poetry run modelling-specification build
poetry run modelling-specification validate architecture/model/<name>.xml
poetry run modelling-specification render
poetry run pip list | grep -Ei "fastapi|litellm|uvicorn"   # Expected: no output
```

**Expected**: all three commands complete against the project's own `architecture/model/`
(no `FRICTIONLESS_MODEL_DIR` needed from a project root laid out that way); the `pip list`
check shows none of the authoring-only packages installed (SC-001, SC-002).

## Downstream consumer: configure once, run the full pipeline (User Stories 2 + 3)

Add to the same `pyproject.toml`:

```toml
[tool.modelling_specification]
model_dir = "architecture/model"
model_name = "my-org"
```

```bash
poetry run modelling-specification pipeline
poetry run modelling-specification pipeline --check   # fails if committed diagrams are stale
poetry run modelling-specification viewpoint-list
poetry run modelling-specification check-derived architecture/model/my-org.xml
```

**Expected**: no `FRICTIONLESS_*` environment variable is exported anywhere in this session;
`pipeline` alone replaces the previous `build` → `validate` → `render` sequence (SC-004);
`viewpoint-list`/`check-derived` behave exactly as their standalone-script equivalents did
(SC-005). A CLI flag (`--model-dir .`) or an exported `FRICTIONLESS_MODEL_DIR` overrides the
file per the precedence in `data-model.md`.

## In-repo automated validation

```bash
cd platform
poetry run pytest packages/modelling-specification/tests/unit/test_cli.py
poetry run pytest packages/modelling-specification/tests/unit/test_modelling_specification_package.py
poetry run pytest packages/modelling-specification/tests/unit/test_config.py      # new, this feature
poetry run pytest packages/modelling-specification/tests/unit/test_packaging.py   # new, this feature
poetry run pytest packages/modelling-specification/tests/unit/test_derived.py     # new, this feature
```

These cover: the dependency-boundary assertion (FR-006), config discovery/precedence/invalid-
file handling (FR-015), and the `pipeline` subcommand's success/failure paths (FR-015). A
checkout of this repository with no config file, env var, or flag set continues to build its
own `architecture/model/` unchanged (FR-009) — covered by the existing `test_cli.py`/
`test_model_io.py` suites, which this feature does not modify.
