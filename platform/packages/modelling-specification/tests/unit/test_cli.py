"""Unit tests for cli.py -- the entry point root's build.py/render_diagrams.py and the
model-archimate skill's validate.py now shell into (ADR-0037, R2)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from modelling_specification import cli, derived, model_io, rendering, viewpoints


def test_build_against_the_real_repo_model_is_valid(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["build"]) == 0
    out = capsys.readouterr().out
    assert "VALID" in out
    assert "elements" in out


def test_build_reports_errors_without_writing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(model_io, "write_and_validate", lambda: (2, ["boom"], [], None))
    assert cli.main(["build"]) == 2
    assert "error: boom" in capsys.readouterr().err


def test_build_prints_findings_when_invalid(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = {
        "elements": 1,
        "relationships": 0,
        "findings": [{"check": "illegal_relationship", "id": "x", "detail": "bad"}],
        "clean": False,
    }
    monkeypatch.setattr(model_io, "write_and_validate", lambda: (1, [], ["a warning"], result))
    assert cli.main(["build"]) == 1
    out = capsys.readouterr().out
    assert "a warning" in out
    assert "INVALID — 1 finding(s)" in out
    assert "[illegal_relationship] x: bad" in out


def test_render_check_reports_up_to_date(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    # The real check-against-the-repo-model path is exercised once, in
    # test_rendering.py::test_render_diagrams_check_against_the_real_repo_is_up_to_date
    # (full real re-render is expensive); this test only needs to confirm the
    # CLI wires render_diagrams' result through to the right exit code/message.
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (0, [], []))
    assert cli.main(["render", "--check"]) == 0
    assert "diagrams up to date" in capsys.readouterr().out


def test_render_missing_model_is_an_error(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (2, [], []))
    assert cli.main(["render", "--check"]) == 2
    assert "missing" in capsys.readouterr().err


def test_render_check_lists_stale_and_orphan(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (1, ["a.puml"], ["b.puml"]))
    assert cli.main(["render", "--check"]) == 1
    out = capsys.readouterr().out
    assert "STALE   a.puml" in out
    assert "ORPHAN  b.puml" in out
    assert "run: poetry run python" in out


def test_render_without_check_reports_regenerated_and_removed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (0, ["a.puml"], ["b.puml"]))
    assert cli.main(["render", "--no-svg"]) == 0
    out = capsys.readouterr().out
    assert "regenerated a.puml" in out
    assert "removed b.puml" in out


def test_render_without_check_reports_nothing_to_do(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (0, [], []))
    assert cli.main(["render"]) == 0
    assert "nothing regenerated" in capsys.readouterr().out


def test_validate_json_against_the_real_repo_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", str(model_io.OUT), "--json"]) == 0
    payload: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert payload["clean"] is True
    assert payload["elements"] > 0


def test_validate_text_against_the_real_repo_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", str(model_io.OUT)]) == 0
    assert "VALID" in capsys.readouterr().out


def test_validate_text_reports_findings(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    result = {
        "path": "x",
        "elements": 1,
        "relationships": 1,
        "views": 0,
        "clean": False,
        "findings": [{"check": "broken_connection", "id": "c1", "detail": "bad ref"}],
    }
    monkeypatch.setattr(model_io, "validate_model", lambda path: result)
    assert cli.main(["validate", "whatever"]) == 1
    out = capsys.readouterr().out
    assert "INVALID — 1 finding(s)" in out
    assert "[broken_connection] c1: bad ref" in out


def test_validate_unreadable_model_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", "/no/such/model.xml", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["clean"] is False
    assert "error" in payload


def test_validate_unreadable_model_text(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["validate", "/no/such/model.xml"]) == 2
    assert "could not load" in capsys.readouterr().err


def test_pipeline_success_builds_and_renders(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = {
        "elements": 3,
        "relationships": 2,
        "findings": [],
        "clean": True,
    }
    monkeypatch.setattr(model_io, "write_and_validate", lambda: (0, [], [], result))
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (0, [], []))
    assert cli.main(["pipeline"]) == 0
    out = capsys.readouterr().out
    assert f"wrote {model_io.project_relative(model_io.OUT)}" in out
    assert "3 elements, 2 relationships" in out
    assert "diagrams already up to date, nothing regenerated" in out


def test_pipeline_build_errors_does_not_render(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _render_must_not_be_called(check: bool, svg: bool) -> tuple[int, list[str], list[str]]:
        raise AssertionError("render_diagrams must not be called when the build itself errors")

    monkeypatch.setattr(model_io, "write_and_validate", lambda: (2, ["boom"], [], None))
    monkeypatch.setattr(rendering, "render_diagrams", _render_must_not_be_called)
    assert cli.main(["pipeline"]) == 2
    assert "error: boom" in capsys.readouterr().err


def test_pipeline_invalid_model_does_not_render(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = {
        "elements": 1,
        "relationships": 0,
        "findings": [{"check": "illegal_relationship", "id": "x", "detail": "bad"}],
        "clean": False,
    }

    def _render_must_not_be_called(check: bool, svg: bool) -> tuple[int, list[str], list[str]]:
        raise AssertionError("render_diagrams must not be called when the model is invalid")

    monkeypatch.setattr(model_io, "write_and_validate", lambda: (1, [], [], result))
    monkeypatch.setattr(rendering, "render_diagrams", _render_must_not_be_called)
    assert cli.main(["pipeline"]) == 1
    out = capsys.readouterr().out
    assert "INVALID — 1 finding(s)" in out
    assert "[illegal_relationship] x: bad" in out


def test_pipeline_check_lists_stale_and_orphan(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    result = {"elements": 1, "relationships": 0, "findings": [], "clean": True}
    monkeypatch.setattr(model_io, "write_and_validate", lambda: (0, [], [], result))
    monkeypatch.setattr(rendering, "render_diagrams", lambda check, svg: (1, ["a.puml"], ["b.puml"]))
    assert cli.main(["pipeline", "--check"]) == 1
    out = capsys.readouterr().out
    assert "STALE   a.puml" in out
    assert "ORPHAN  b.puml" in out
    assert "run: poetry run python" in out
    assert "regenerated" not in out
    assert "removed" not in out


def test_viewpoint_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["viewpoint-list"]) == 0
    assert "value_stream" in capsys.readouterr().out


def test_viewpoint_show(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["viewpoint-show", "value_stream"]) == 0
    out = capsys.readouterr().out
    assert "slug          : value_stream" in out
    assert "name          : Value Stream" in out


def test_viewpoint_show_unknown_slug(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["viewpoint-show", "nope"]) == 2
    assert "unknown viewpoint" in capsys.readouterr().err


def test_viewpoint_check_conformant(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(viewpoints, "_cmd_check", lambda model, view, viewpoint: 0)
    assert cli.main(["viewpoint-check", "m.xml", "--view", "Goals", "--viewpoint", "motivation"]) == 0


def test_viewpoint_check_non_conformant(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(viewpoints, "_cmd_check", lambda model, view, viewpoint: 1)
    assert cli.main(["viewpoint-check", "m.xml", "--view", "Goals", "--viewpoint", "value_stream"]) == 1


def test_check_derived_json(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    result = {
        "path": "m.xml",
        "checked_relationships": 10,
        "extended_scope": True,
        "findings": [
            {"type": "Serving", "detail": "an unexplained duplicate", "accepted_reason": None},
            {"type": "Flow", "detail": "an accepted duplicate", "accepted_reason": "reviewed and kept"},
        ],
        "unexplained_count": 1,
        "clean": False,
    }
    monkeypatch.setattr(derived, "check", lambda model, include_dependency=True: result)
    assert cli.main(["check-derived", "m.xml", "--json"]) == 0
    payload: dict[str, Any] = json.loads(capsys.readouterr().out)
    assert payload == result


def test_check_derived_text(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    result = {
        "path": "m.xml",
        "checked_relationships": 10,
        "extended_scope": True,
        "findings": [
            {"type": "Serving", "detail": "an unexplained duplicate", "accepted_reason": None},
            {"type": "Flow", "detail": "an accepted duplicate", "accepted_reason": "reviewed and kept"},
        ],
        "unexplained_count": 1,
        "clean": False,
    }
    monkeypatch.setattr(derived, "check", lambda model, include_dependency=True: result)
    assert cli.main(["check-derived", "m.xml"]) == 0
    out = capsys.readouterr().out
    assert "m.xml: 10 relationships checked (extended scope)" in out
    assert "2 possible derived relationship(s) found (1 accepted exception(s), 1 unexplained):" in out
    assert "[Serving] an unexplained duplicate" in out
    assert "[Flow] [accepted] an accepted duplicate — reviewed and kept" in out


def test_check_derived_clean_text(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    result = {
        "path": "m.xml",
        "checked_relationships": 5,
        "extended_scope": False,
        "findings": [],
        "unexplained_count": 0,
        "clean": True,
    }
    monkeypatch.setattr(derived, "check", lambda model, include_dependency=True: result)
    assert cli.main(["check-derived", "m.xml", "--strict"]) == 0
    out = capsys.readouterr().out
    assert "(strict scope)" in out
    assert "no likely-derived relationships found" in out


def test_check_derived_unreadable_model_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise(model: str, include_dependency: bool = True) -> dict[str, Any]:
        raise ValueError("boom")

    monkeypatch.setattr(derived, "check", _raise)
    assert cli.main(["check-derived", "/no/such/model.xml", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["clean"] is False
    assert "error" in payload


def test_check_derived_unreadable_model_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise(model: str, include_dependency: bool = True) -> dict[str, Any]:
        raise ValueError("boom")

    monkeypatch.setattr(derived, "check", _raise)
    assert cli.main(["check-derived", "/no/such/model.xml"]) == 2
    assert "could not load" in capsys.readouterr().err


def test_describe_error_augments_a_message_naming_a_sourced_env_var() -> None:
    sources = {"FRICTIONLESS_MODEL_DIR": "the config file (pyproject.toml)"}
    exc = ValueError("FRICTIONLESS_MODEL_DIR=/bad/path does not exist")
    assert cli._describe_error(exc, sources) == (
        "FRICTIONLESS_MODEL_DIR=/bad/path does not exist (set via the config file (pyproject.toml))"
    )


def test_describe_error_leaves_an_unrelated_message_unchanged() -> None:
    sources = {"FRICTIONLESS_MODEL_DIR": "the config file (pyproject.toml)"}
    exc = ValueError("something else went wrong")
    assert cli._describe_error(exc, sources) == "something else went wrong"
