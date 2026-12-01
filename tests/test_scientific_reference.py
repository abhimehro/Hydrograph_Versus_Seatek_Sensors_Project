"""Numerical regression against coordinated scientific reference fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from src.hydrograph_seatek_analysis.core.config import Config
from src.hydrograph_seatek_analysis.data.processor import SeatekDataProcessor

FIXTURE_DIR = (
    Path(__file__).resolve().parent / "fixtures" / "scientific-reference" / "v1"
)
CONTRACT_DOC = (
    Path(__file__).resolve().parents[1] / "docs" / "scientific-reference-contract.md"
)


def _load_json(name: str) -> dict:
    with (FIXTURE_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def test_scientific_reference_contract_version_consistent() -> None:
    expected = _load_json("expected.json")
    manifest = _load_json("manifest.json")
    assert expected["contract_version"] == "1.0.0"
    assert manifest["contract_version"] == expected["contract_version"]
    assert manifest["contract_id"] == expected["contract_id"]
    assert CONTRACT_DOC.is_file()


def test_scientific_reference_rm_schema_and_navd88() -> None:
    expected = _load_json("expected.json")["navd88"]
    frame = pd.read_csv(FIXTURE_DIR / "rm_navd88.csv")

    assert {"Time (Seconds)", "Year"}.issubset(frame.columns)
    assert "Sensor_1" in frame.columns

    summary_data = pd.DataFrame(
        {
            "River_Mile": [expected["river_mile"]],
            "Y_Offset": [expected["y_offset"]],
            "Num_Sensors": [1],
        }
    )
    processor = SeatekDataProcessor(
        data_dir=Config().processed_dir,
        summary_data=summary_data,
        config=Config(),
    )

    constants = processor.config.navd88_constants
    assert constants.offset_a == pytest.approx(expected["constants"]["offset_a"])
    assert constants.offset_b == pytest.approx(expected["constants"]["offset_b"])
    assert constants.scale_factor == pytest.approx(
        expected["constants"]["scale_factor"]
    )

    processed = processor.convert_to_navd88(
        frame, "Sensor_1", expected["river_mile"]
    )
    tol = expected["tolerance"]

    assert processed["Time (Minutes)"].to_numpy().tolist() == pytest.approx(
        expected["time_minutes"], abs=tol
    )
    assert processed["Sensor_1"].to_numpy().tolist() == pytest.approx(
        expected["sensor_outputs"], abs=tol
    )
    assert frame["Sensor_1"].to_numpy().tolist() == expected["sensor_inputs"]
