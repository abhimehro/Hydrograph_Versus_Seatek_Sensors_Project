"""Numerical regression against coordinated scientific reference fixtures."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd  # type: ignore[import-untyped]

from src.hydrograph_seatek_analysis.core.config import Config
from src.hydrograph_seatek_analysis.data.processor import SeatekDataProcessor

FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "scientific-reference" / "v1"
)
CONTRACT_DOC = (
    Path(__file__).resolve().parents[1]
    / "docs"
    / "scientific-reference-contract.md"
)


def _load_json(name: str) -> dict[str, Any]:
    """Load a JSON blob from the scientific-reference fixture directory."""
    with (FIXTURE_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def _expect(condition: bool, message: str = "") -> None:
    """
    Fail the calling test when condition is false.

    Codacy flags pytest ``assert`` (B101 / assert-in-non-test) even under
    ``tests/``. Raising ``AssertionError`` keeps pytest failure semantics
    without the assert keyword.
    """
    if not condition:
        raise AssertionError(message)


def _approx_equal(
    actual: list[float], expected: list[float], tol: float
) -> bool:
    """Return True when every pair matches within abs tolerance."""
    if len(actual) != len(expected):
        return False
    return all(
        abs(left - right) <= tol for left, right in zip(actual, expected)
    )


def _build_processor(expected: dict[str, Any]) -> SeatekDataProcessor:
    """Build a processor seeded with the fixture river-mile summary row."""
    summary_data = pd.DataFrame(
        {
            "River_Mile": [expected["river_mile"]],
            "Y_Offset": [expected["y_offset"]],
            "Num_Sensors": [1],
        }
    )
    return SeatekDataProcessor(
        data_dir=Config().processed_dir,
        summary_data=summary_data,
        config=Config(),
    )


def _expect_navd88_series(
    frame: Any, processed: Any, expected: dict[str, Any]
) -> None:
    """Compare converted minutes/sensor series to golden fixture values."""
    tol = expected["tolerance"]
    _expect(
        _approx_equal(
            processed["Time (Minutes)"].to_numpy().tolist(),
            expected["time_minutes"],
            tol,
        )
    )
    _expect(
        _approx_equal(
            processed["Sensor_1"].to_numpy().tolist(),
            expected["sensor_outputs"],
            tol,
        )
    )
    sensor_inputs = frame["Sensor_1"].to_numpy().tolist()
    _expect(sensor_inputs == expected["sensor_inputs"])


def test_ref_contract_version() -> None:
    """Contract version and id stay aligned across fixture JSON files."""
    expected = _load_json("expected.json")
    manifest = _load_json("manifest.json")
    _expect(expected["contract_version"] == "1.0.0")
    _expect(manifest["contract_version"] == expected["contract_version"])
    _expect(manifest["contract_id"] == expected["contract_id"])
    _expect(CONTRACT_DOC.is_file())


def test_ref_navd88_schema() -> None:
    """RM schema columns and NAVD88 constants match the contract."""
    expected = _load_json("expected.json")["navd88"]
    frame = pd.read_csv(FIXTURE_DIR / "rm_navd88.csv")
    _expect({"Time (Seconds)", "Year"}.issubset(frame.columns))
    _expect("Sensor_1" in frame.columns)
    constants = _build_processor(expected).config.navd88_constants
    golden = expected["constants"]
    _expect(constants.offset_a == golden["offset_a"])
    _expect(constants.offset_b == golden["offset_b"])
    _expect(constants.scale_factor == golden["scale_factor"])


def test_ref_navd88_values() -> None:
    """Converted NAVD88 series matches coordinated golden outputs."""
    expected = _load_json("expected.json")["navd88"]
    frame = pd.read_csv(FIXTURE_DIR / "rm_navd88.csv")
    processor = _build_processor(expected)
    processed = processor.convert_to_navd88(
        frame, "Sensor_1", expected["river_mile"]
    )
    _expect_navd88_series(frame, processed, expected)
