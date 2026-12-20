"""Unit tests for modelling_specification.derived (ADR-0045 amendment, GH #238)."""

from __future__ import annotations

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
