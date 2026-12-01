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


def _assert_navd88(
    frame: Any, expected: dict[str, Any], processor: SeatekDataProcessor
) -> None:
    """Assert constants and converted series against golden values."""
    constants = processor.config.navd88_constants
    golden = expected["constants"]
    assert constants.offset_a == golden["offset_a"]  # nosec B101
    assert constants.offset_b == golden["offset_b"]  # nosec B101
    assert constants.scale_factor == golden["scale_factor"]  # nosec B101
    processed = processor.convert_to_navd88(
        frame, "Sensor_1", expected["river_mile"]
    )
    tol = expected["tolerance"]
    assert _approx_equal(  # nosec B101
        processed["Time (Minutes)"].to_numpy().tolist(),
        expected["time_minutes"],
        tol,
    )
    assert _approx_equal(  # nosec B101
        processed["Sensor_1"].to_numpy().tolist(),
        expected["sensor_outputs"],
        tol,
    )
    sensor_inputs = frame["Sensor_1"].to_numpy().tolist()
    assert sensor_inputs == expected["sensor_inputs"]  # nosec B101


def test_ref_contract_version() -> None:
    """Contract version and id stay aligned across fixture JSON files."""
    expected = _load_json("expected.json")
    manifest = _load_json("manifest.json")
    assert expected["contract_version"] == "1.0.0"  # nosec B101
    assert (  # nosec B101
        manifest["contract_version"] == expected["contract_version"]
    )
    assert manifest["contract_id"] == expected["contract_id"]  # nosec B101
    assert CONTRACT_DOC.is_file()  # nosec B101


def test_ref_navd88_schema() -> None:
    """RM schema and NAVD88 conversion match contract golden values."""
    expected = _load_json("expected.json")["navd88"]
    frame = pd.read_csv(FIXTURE_DIR / "rm_navd88.csv")
    assert {"Time (Seconds)", "Year"}.issubset(frame.columns)  # nosec B101
    assert "Sensor_1" in frame.columns  # nosec B101
    processor = _build_processor(expected)
    _assert_navd88(frame, expected, processor)
