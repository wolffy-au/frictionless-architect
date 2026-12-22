"""Unit tests: pyproject.toml keeps the model-tooling/authoring dependency split (ADR-0045)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"
PLATFORM_PYPROJECT = Path(__file__).resolve().parents[4] / "pyproject.toml"

AUTHORING_ONLY_PACKAGES = [
    "fastapi",
    "uvicorn",
    "litellm",
    "markdown",
    "nh3",
    "llm-provider-config",
    "digital-twin-knowledge-graph",
    "pii-gateway",
]

MODEL_TOOLING_PACKAGES = [
    "pyarchimate",
    "rapidfuzz",
    "pyyaml",
    "defusedxml",
    "filelock",
]


def _load_pyproject() -> dict[str, Any]:
    with PYPROJECT.open("rb") as handle:
        return tomllib.load(handle)


def test_authoring_packages_are_absent_from_core_dependencies() -> None:
    dependencies = _load_pyproject()["project"]["dependencies"]
    for package in AUTHORING_ONLY_PACKAGES:
        assert not any(dep.split(" ")[0].split("(")[0].strip() == package for dep in dependencies), (
            f"{package} should not be a core dependency"
        )


def test_authoring_packages_are_present_in_authoring_extra() -> None:
    authoring = _load_pyproject()["project"]["optional-dependencies"]["authoring"]
    for package in AUTHORING_ONLY_PACKAGES:
        assert any(dep.split(" ")[0].split("(")[0].strip() == package for dep in authoring), (
            f"{package} should be in the authoring extra"
        )


def test_model_tooling_dependencies_are_still_present() -> None:
    dependencies = _load_pyproject()["project"]["dependencies"]
    for package in MODEL_TOOLING_PACKAGES:
        assert any(dep.split(" ")[0].split("(")[0].strip() == package for dep in dependencies), (
            f"{package} should still be a core dependency"
        )


def test_platform_root_requests_the_authoring_extra() -> None:
    """platform/pyproject.toml's [tool.poetry.dependencies] `extras = [...]` override is
    poetry-specific metadata on an already-named dependency, not itself a resolver request
    for a PEP 621 `[project]` consumer -- the extra must be requested with PEP 508 bracket
    syntax in [project.dependencies] itself, or poetry lock silently drops the extra's
    packages (confirmed: nh3/markdown never made it into platform/poetry.lock without this).
    """
    with PLATFORM_PYPROJECT.open("rb") as handle:
        platform_pyproject = tomllib.load(handle)
    dependencies = platform_pyproject["project"]["dependencies"]
    assert "modelling-specification[authoring]" in dependencies, (
        "platform/pyproject.toml must request modelling-specification's `authoring` extra "
        "via PEP 508 syntax in [project.dependencies], or poetry lock drops its packages"
    )
