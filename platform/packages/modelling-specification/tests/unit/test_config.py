"""Unit tests for cli.py's config-resolution machinery (T015): `_load_config_table`,
`_resolve_settings` and `_describe_error`, and their CLI-flag > env-var > config-file >
default precedence (FR-010)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import modelling_specification
import pytest
from modelling_specification import cli

_ENV_VARS = ("FRICTIONLESS_MODEL_DIR", "FRICTIONLESS_MODEL_NAME", "FRICTIONLESS_C4_SYSTEM")


def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Register every `FRICTIONLESS_*` var with monkeypatch so it is restored to its
    pre-test (here: unset) state afterwards, even though `_resolve_settings` itself
    mutates `os.environ` directly rather than through monkeypatch.
    """
    for var in _ENV_VARS:
        monkeypatch.delenv(var, raising=False)


def _args(
    model_dir: str | None = None,
    model_name: str | None = None,
    c4_system: str | None = None,
    config: str | None = None,
) -> argparse.Namespace:
    return argparse.Namespace(model_dir=model_dir, model_name=model_name, c4_system=c4_system, config=config)


def _write_pyproject(path: Path, *, model_dir: str, model_name: str, c4_system: str) -> Path:
    pyproject = path / "pyproject.toml"
    pyproject.write_text(
        "[tool.modelling_specification]\n"
        f'model_dir = "{model_dir}"\n'
        f'model_name = "{model_name}"\n'
        f'c4_system = "{c4_system}"\n'
    )
    return pyproject


def test_config_file_only_resolves_all_three(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clean_env(monkeypatch)
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    config_path = _write_pyproject(tmp_path, model_dir=str(model_dir), model_name="demo", c4_system="demo-system")
    monkeypatch.chdir(tmp_path)

    sources = cli._resolve_settings(_args())

    assert os.environ["FRICTIONLESS_MODEL_DIR"] == str(model_dir)
    assert os.environ["FRICTIONLESS_MODEL_NAME"] == "demo"
    assert os.environ["FRICTIONLESS_C4_SYSTEM"] == "demo-system"
    assert sources["FRICTIONLESS_MODEL_DIR"] == f"the config file ({config_path})"
    assert sources["FRICTIONLESS_MODEL_NAME"] == f"the config file ({config_path})"
    assert sources["FRICTIONLESS_C4_SYSTEM"] == f"the config file ({config_path})"


def test_env_var_overrides_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clean_env(monkeypatch)
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    _write_pyproject(tmp_path, model_dir=str(model_dir), model_name="demo", c4_system="demo-system")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FRICTIONLESS_MODEL_DIR", "/already/set/from/env")

    sources = cli._resolve_settings(_args())

    # The pre-existing env var is left untouched, not overwritten by the config file.
    assert os.environ["FRICTIONLESS_MODEL_DIR"] == "/already/set/from/env"
    assert sources["FRICTIONLESS_MODEL_DIR"] == "the FRICTIONLESS_MODEL_DIR environment variable"
    # The other two settings, with no env var set, still fall through to the config file.
    assert os.environ["FRICTIONLESS_MODEL_NAME"] == "demo"
    assert os.environ["FRICTIONLESS_C4_SYSTEM"] == "demo-system"


def test_cli_flag_overrides_env_and_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clean_env(monkeypatch)
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    _write_pyproject(tmp_path, model_dir=str(model_dir), model_name="demo", c4_system="demo-system")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FRICTIONLESS_MODEL_DIR", "/already/set/from/env")

    sources = cli._resolve_settings(_args(model_dir="/from/the/flag"))

    assert os.environ["FRICTIONLESS_MODEL_DIR"] == "/from/the/flag"
    assert sources["FRICTIONLESS_MODEL_DIR"] == "the --model-dir flag"


def test_no_flag_no_env_no_config_sets_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clean_env(monkeypatch)
    monkeypatch.chdir(tmp_path)  # empty tmp_path: no pyproject.toml here or in any parent that matters

    sources = cli._resolve_settings(_args())

    assert sources == {}
    for var in _ENV_VARS:
        assert var not in os.environ


def test_config_file_bad_model_dir_reports_actionable_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _clean_env(monkeypatch)
    missing_dir = tmp_path / "does-not-exist"
    config_path = _write_pyproject(tmp_path, model_dir=str(missing_dir), model_name="demo", c4_system="demo-system")
    # Force `model_io` to re-evaluate its module-level env_dir()/_model_name() calls
    # against the env this test sets up, rather than reusing whatever copy this
    # package's own tests/unit/conftest.py (which imports model_io for its own
    # `importer` fixture) left cached. Deleting the sys.modules entry alone is not
    # enough: "from modelling_specification import model_io" resolves via the
    # `model_io` attribute already bound on the `modelling_specification` package
    # object, bypassing sys.modules entirely, so that attribute must go too.
    monkeypatch.delitem(sys.modules, "modelling_specification.model_io", raising=False)
    monkeypatch.delattr(modelling_specification, "model_io", raising=False)

    code = cli.main(["--config", str(config_path), "build"])

    assert code == 2
    err = capsys.readouterr().err
    assert "FRICTIONLESS_MODEL_DIR" in err
    assert "not an existing directory" in err
    assert "set via the config file" in err
    assert str(config_path) in err
