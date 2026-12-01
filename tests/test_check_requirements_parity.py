"""Regression tests for dependency export and pin-parity verification."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_requirements_parity.py"


def _load_parity_module():
    """Load scripts/check_requirements_parity.py as a module."""
    spec = importlib.util.spec_from_file_location(
        "check_requirements_parity", SCRIPT_PATH
    )
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load parity module from {SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


parity = _load_parity_module()


def test_normalize_pep503() -> None:
    """Underscores, dots, and hyphens normalize to the same package key."""
    assert parity.normalize_name("Foo_Bar") == "foo-bar"  # nosec B101
    assert parity.normalize_name("foo.bar") == "foo-bar"  # nosec B101


def test_render_runtime_export() -> None:
    """Runtime export carries the generated header and pillow note."""
    text = parity.render_requirements_txt(
        {"numpy": "2.5.4", "pillow": "12.3.0"}
    )
    assert "Authoritative pins live in pyproject.toml" in text  # nosec B101
    assert "numpy==2.5.4" in text  # nosec B101
    assert "pillow==12.3.0" in text  # nosec B101
    assert "Explicit floor for matplotlib transitive Pillow" in text  # nosec B101


def test_render_ci_export() -> None:
    """CI export starts with -r requirements.txt then dev pins."""
    text = parity.render_requirements_ci({"pytest": "9.1.1", "mypy": "2.4.0"})
    assert "-r requirements.txt" in text  # nosec B101
    assert "pytest==9.1.1" in text  # nosec B101
    assert "mypy==2.4.0" in text  # nosec B101


def test_diff_version_mismatch() -> None:
    """Version disagreement between manifests is reported."""
    problems = parity.diff_pins(
        "left",
        {"numpy": "2.5.4"},
        "right",
        {"numpy": "2.5.3"},
    )
    assert problems == ["numpy: left has 2.5.4, right has 2.5.3"]  # nosec B101


def test_diff_asymmetric_pins() -> None:
    """Pins present on only one side are reported."""
    problems = parity.diff_pins(
        "left",
        {"numpy": "2.5.4"},
        "right",
        {"pandas": "3.1.1"},
    )
    assert "numpy: only in left (2.5.4)" in problems  # nosec B101
    assert "pandas: only in right (3.1.1)" in problems  # nosec B101


def test_write_export_round_trip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--write style export makes export_problems return empty."""
    monkeypatch.setattr(parity, "REQUIREMENTS_TXT", tmp_path / "requirements.txt")
    monkeypatch.setattr(parity, "REQUIREMENTS_CI", tmp_path / "requirements-ci.txt")
    sections = {
        "main": {"numpy": "2.5.4", "pillow": "12.3.0"},
        "group.dev": {"pytest": "9.1.1"},
    }
    parity.write_exports(sections)
    assert parity.export_problems(sections) == []  # nosec B101
    assert "numpy==2.5.4" in parity.REQUIREMENTS_TXT.read_text(  # nosec B101
        encoding="utf-8"
    )
    assert "-r requirements.txt" in parity.REQUIREMENTS_CI.read_text(  # nosec B101
        encoding="utf-8"
    )


def test_export_detects_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stale committed exports surface as export problems."""
    monkeypatch.setattr(parity, "REQUIREMENTS_TXT", tmp_path / "requirements.txt")
    monkeypatch.setattr(parity, "REQUIREMENTS_CI", tmp_path / "requirements-ci.txt")
    sections = {
        "main": {"numpy": "2.5.4"},
        "group.dev": {"pytest": "9.1.1"},
    }
    parity.write_exports(sections)
    parity.REQUIREMENTS_TXT.write_text("numpy==2.5.3\n", encoding="utf-8")
    problems = parity.export_problems(sections)
    assert any("requirements.txt" in problem for problem in problems)  # nosec B101


def test_repo_exports_match() -> None:
    """Committed Hydrograph exports match the authoritative pyproject pins."""
    sections = parity.pyproject_pins(parity.PYPROJECT)
    assert sections["main"], "expected runtime pins in pyproject.toml"  # nosec B101
    assert sections["group.dev"], "expected dev pins in pyproject.toml"  # nosec B101
    assert parity.export_problems(sections) == []  # nosec B101
    assert parity.requirements_problems(sections) == []  # nosec B101


def test_main_check_passes() -> None:
    """Default CLI check exits 0 against the committed manifests."""
    assert parity.main([]) == 0  # nosec B101
