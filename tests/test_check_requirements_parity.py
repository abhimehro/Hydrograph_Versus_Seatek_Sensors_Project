"""Regression tests for dependency export and pin-parity verification."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_requirements_parity.py"


def _load_parity_module() -> Any:
    """Load scripts/check_requirements_parity.py as a module."""
    if not SCRIPT_PATH.is_file():
        raise FileNotFoundError(
            f"Parity script missing; expected file at {SCRIPT_PATH}"
        )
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


class TestCheckRequirementsParity(unittest.TestCase):
    """Parity export rendering, drift detection, and clean-repo CLI checks."""

    def test_normalize_pep503(self) -> None:
        """Underscores, dots, and hyphens normalize to the same package key."""
        self.assertEqual(parity.normalize_name("Foo_Bar"), "foo-bar")
        self.assertEqual(parity.normalize_name("foo.bar"), "foo-bar")

    def test_render_runtime_export(self) -> None:
        """Runtime export carries the generated header and pillow note."""
        text = parity.render_requirements_txt(
            {"numpy": "2.5.4", "pillow": "12.3.0"}
        )
        self.assertIn("Authoritative pins live in pyproject.toml", text)
        self.assertIn("numpy==2.5.4", text)
        self.assertIn("pillow==12.3.0", text)
        self.assertIn("Explicit floor for matplotlib transitive Pillow", text)

    def test_render_ci_export(self) -> None:
        """CI export starts with -r requirements.txt then dev pins."""
        text = parity.render_requirements_ci(
            {"pytest": "9.1.1", "mypy": "2.4.0"}
        )
        self.assertIn("-r requirements.txt", text)
        self.assertIn("pytest==9.1.1", text)
        self.assertIn("mypy==2.4.0", text)

    def test_diff_version_mismatch(self) -> None:
        """Version disagreement between manifests is reported."""
        problems = parity.diff_pins(
            "left",
            {"numpy": "2.5.4"},
            "right",
            {"numpy": "2.5.3"},
        )
        self.assertEqual(problems, ["numpy: left has 2.5.4, right has 2.5.3"])

    def test_diff_asymmetric_pins(self) -> None:
        """Pins present on only one side are reported."""
        problems = parity.diff_pins(
            "left",
            {"numpy": "2.5.4"},
            "right",
            {"pandas": "3.1.1"},
        )
        self.assertIn("numpy: only in left (2.5.4)", problems)
        self.assertIn("pandas: only in right (3.1.1)", problems)

    def test_write_export_round_trip(self) -> None:
        """--write style export makes export_problems return empty."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with mock.patch.object(
                parity, "REQUIREMENTS_TXT", tmp_path / "requirements.txt"
            ), mock.patch.object(
                parity, "REQUIREMENTS_CI", tmp_path / "requirements-ci.txt"
            ):
                sections = {
                    "main": {"numpy": "2.5.4", "pillow": "12.3.0"},
                    parity._GROUP_DEV: {"pytest": "9.1.1"},
                }
                parity.write_exports(sections)
                self.assertEqual(parity.export_problems(sections), [])
                self.assertIn(
                    "numpy==2.5.4",
                    parity.REQUIREMENTS_TXT.read_text(encoding="utf-8"),
                )
                self.assertIn(
                    "-r requirements.txt",
                    parity.REQUIREMENTS_CI.read_text(encoding="utf-8"),
                )

    def test_export_detects_drift(self) -> None:
        """Stale committed exports surface as export problems."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with mock.patch.object(
                parity, "REQUIREMENTS_TXT", tmp_path / "requirements.txt"
            ), mock.patch.object(
                parity, "REQUIREMENTS_CI", tmp_path / "requirements-ci.txt"
            ):
                sections = {
                    "main": {"numpy": "2.5.4"},
                    parity._GROUP_DEV: {"pytest": "9.1.1"},
                }
                parity.write_exports(sections)
                parity.REQUIREMENTS_TXT.write_text(
                    "numpy==2.5.3\n", encoding="utf-8"
                )
                problems = parity.export_problems(sections)
                self.assertTrue(
                    any("requirements.txt" in problem for problem in problems)
                )

    def test_repo_exports_match(self) -> None:
        """Committed Hydrograph exports match authoritative pyproject pins."""
        sections = parity.pyproject_pins(parity.PYPROJECT)
        self.assertTrue(sections["main"], "expected runtime pins in pyproject")
        self.assertTrue(
            sections[parity._GROUP_DEV], "expected dev pins in pyproject"
        )
        self.assertEqual(parity.export_problems(sections), [])
        self.assertEqual(parity.requirements_problems(sections), [])

    def test_load_missing_script_names_path(self) -> None:
        """Missing parity script raises FileNotFoundError naming the path."""
        missing = REPO_ROOT / "scripts" / "does-not-exist-parity.py"
        with mock.patch(
            "tests.test_check_requirements_parity.SCRIPT_PATH", missing
        ):
            with self.assertRaises(FileNotFoundError) as ctx:
                _load_parity_module()
        self.assertIn(str(missing), str(ctx.exception))

    def test_main_check_passes(self) -> None:
        """Default CLI check exits 0 against the committed manifests."""
        self.assertEqual(parity.main([]), 0)


if __name__ == "__main__":
    unittest.main()
