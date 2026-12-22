"""Unit tests for modelling_specification.derived (ADR-0045 amendment, GH #238)."""

from __future__ import annotations

import json

import pytest
from modelling_specification import derived, model_io


def test_check_against_the_real_repo_model_has_the_expected_shape() -> None:
    result = derived.check(str(model_io.OUT))
    assert result["path"] == str(model_io.OUT)
    assert isinstance(result["checked_relationships"], int)
    assert result["checked_relationships"] > 0
    assert result["extended_scope"] is True
    assert isinstance(result["findings"], list)
    assert isinstance(result["unexplained_count"], int)
    assert isinstance(result["clean"], bool)
    assert result["clean"] == (result["unexplained_count"] == 0)


def test_the_portal_serving_duplicate_is_an_accepted_exception() -> None:
    """GH #99: Serving 'Portal' -> 'Compliance Officer / Auditor' is kept deliberately
    for the C4 container view (if-portal-ui, an ApplicationInterface, is dropped from
    that projection)."""
    result = derived.check(str(model_io.OUT))
    accepted = [f for f in result["findings"] if f["accepted_reason"]]
    assert accepted
    assert any(
        f["type"] == "Serving" and f["source"] == "Portal" and f["target"] == "Compliance Officer / Auditor"
        for f in accepted
    )


def test_all_findings_accepted_means_clean_despite_non_empty_findings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(derived, "_accepted_reason", lambda finding: "accepted for test purposes")
    result = derived.check(str(model_io.OUT))
    assert result["findings"]
    assert result["unexplained_count"] == 0
    assert result["clean"] is True


def test_no_findings_accepted_means_unexplained_count_matches_findings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(derived, "_accepted_reason", lambda finding: None)
    result = derived.check(str(model_io.OUT))
    assert result["findings"]
    assert result["unexplained_count"] == len(result["findings"])
    assert result["clean"] is False


def test_an_it4it_flow_between_it4it_elements_is_an_accepted_exception() -> None:
    finding = {"type": "Flow", "source": "IT4IT: Request", "target": "IT4IT: Fulfil"}
    assert derived._accepted_reason(finding) == derived.IT4IT_FLOW_EXCEPTION_REASON


def test_a_flow_not_between_two_it4it_elements_is_not_the_it4it_exception() -> None:
    finding = {"type": "Flow", "source": "IT4IT: Request", "target": "Portal"}
    assert derived._accepted_reason(finding) != derived.IT4IT_FLOW_EXCEPTION_REASON


def test_cmd_check_prints_json_on_success(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = derived._cmd_check(str(model_io.OUT), json_output=True, strict=False)
    assert exit_code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["path"] == str(model_io.OUT)


def test_cmd_check_prints_text_on_success(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = derived._cmd_check(str(model_io.OUT), json_output=False, strict=True)
    assert exit_code == 0
    out = capsys.readouterr().out
    assert "relationships checked" in out
    assert "strict scope" in out


def test_cmd_check_reports_a_loader_error_as_json(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise(path: str, include_dependency: bool = True) -> dict[str, object]:
        raise ValueError("boom")

    monkeypatch.setattr(derived, "check", _raise)
    exit_code = derived._cmd_check("/no/such/model.xml", json_output=True, strict=False)
    assert exit_code == 2
    result = json.loads(capsys.readouterr().out)
    assert result["clean"] is False
    assert "/no/such/model.xml" in result["path"]


def test_cmd_check_reports_a_loader_error_as_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def _raise(path: str, include_dependency: bool = True) -> dict[str, object]:
        raise ValueError("boom")

    monkeypatch.setattr(derived, "check", _raise)
    exit_code = derived._cmd_check("/no/such/model.xml", json_output=False, strict=False)
    assert exit_code == 2
    assert "could not load /no/such/model.xml" in capsys.readouterr().err


def test_main_parses_argv_and_delegates_to_cmd_check(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["check-derived", str(model_io.OUT), "--json", "--strict"])
    exit_code = derived.main()
    assert exit_code == 0
    result = json.loads(capsys.readouterr().out)
    assert result["extended_scope"] is False
