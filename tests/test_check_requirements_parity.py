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
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


parity = _load_parity_module()


def test_normalize_pep503_equivalence() -> None:
    """Underscores, dots, and hyphens normalize to the same package key."""
    assert parity._normalize("Foo_Bar") == "foo-bar"
    assert parity._normalize("foo.bar") == "foo-bar"


def test_render_requirements_txt_includes_header_and_notes() -> None:
    """Runtime export carries the generated header and pillow note."""
    text = parity.render_requirements_txt(
        {"numpy": "2.5.4", "pillow": "12.3.0"}
    )
    assert "Authoritative pins live in pyproject.toml" in text
    assert "numpy==2.5.4" in text
    assert "pillow==12.3.0" in text
    assert "Explicit floor for matplotlib transitive Pillow" in text


def test_render_requirements_ci_includes_runtime_include() -> None:
    """CI export starts with -r requirements.txt then dev pins."""
    text = parity.render_requirements_ci({"pytest": "9.1.1", "mypy": "2.4.0"})
    assert "-r requirements.txt" in text
    assert "pytest==9.1.1" in text
    assert "mypy==2.4.0" in text


def test_diff_pins_reports_version_mismatch() -> None:
    """Version disagreement between manifests is reported."""
    problems = parity.diff_pins(
        "left",
        {"numpy": "2.5.4"},
        "right",
        {"numpy": "2.5.3"},
    )
    assert problems == ["numpy: left has 2.5.4, right has 2.5.3"]


def test_diff_pins_reports_asymmetric_membership() -> None:
    """Pins present on only one side are reported."""
    problems = parity.diff_pins(
        "left",
        {"numpy": "2.5.4"},
        "right",
        {"pandas": "3.1.1"},
    )
    assert "numpy: only in left (2.5.4)" in problems
    assert "pandas: only in right (3.1.1)" in problems


def test_write_and_export_problems_round_trip(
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
    assert parity.export_problems(sections) == []
    assert "numpy==2.5.4" in parity.REQUIREMENTS_TXT.read_text(encoding="utf-8")
    assert "-r requirements.txt" in parity.REQUIREMENTS_CI.read_text(
        encoding="utf-8"
    )


def test_export_problems_detects_drift(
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
    assert any("requirements.txt" in problem for problem in problems)


def test_repo_exports_match_pyproject() -> None:
    """Committed Hydrograph exports match the authoritative pyproject pins."""
    sections = parity.pyproject_pins(parity.PYPROJECT)
    assert sections["main"], "expected runtime pins in pyproject.toml"
    assert sections["group.dev"], "expected dev pins in pyproject.toml"
    assert parity.export_problems(sections) == []
    assert parity.requirements_problems(sections) == []


def test_main_check_passes_on_clean_repo() -> None:
    """Default CLI check exits 0 against the committed manifests."""
    assert parity.main([]) == 0
