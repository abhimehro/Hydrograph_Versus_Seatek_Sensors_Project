"""Tests for the data processor module."""

import tempfile
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest

from src.hydrograph_seatek_analysis.core.config import Config
from src.hydrograph_seatek_analysis.data.processor import (
    ProcessingMetrics,
    RiverMileData,
    SeatekDataProcessor,
)


def test_processing_metrics():
    """Test ProcessingMetrics class."""
    metrics = ProcessingMetrics(
        original_rows=100, invalid_rows=10, zero_values=5, null_values=15, valid_rows=70
    )

    assert metrics.original_rows == 100
    assert metrics.invalid_rows == 10
    assert metrics.zero_values == 5
    assert metrics.null_values == 15
    assert metrics.valid_rows == 70


def test_river_mile_data_initialization():
    """Test RiverMileData initialization."""
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir) / "RM_42.5.xlsx"

        # Create a mock Excel file
        with mock.patch("pandas.read_excel", return_value=pd.DataFrame()):
            river_mile_data = RiverMileData(temp_path)
            assert river_mile_data.river_mile == 42.5


def test_river_mile_data_extraction():
    """Test river mile extraction from filename."""
    # Test valid filename
    with tempfile.TemporaryDirectory() as temp_dir:
        valid_path = Path(temp_dir) / "RM_42.5.xlsx"
        river_mile_data = RiverMileData(valid_path)
        assert river_mile_data.river_mile == 42.5

    # Test invalid filename
    with tempfile.TemporaryDirectory() as temp_dir:
        invalid_path = Path(temp_dir) / "InvalidFile.xlsx"
        with pytest.raises(ValueError):
            RiverMileData(invalid_path)


def test_seatek_data_processor_initialization():
    """Test SeatekDataProcessor initialization."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0, 53.0], "Y_Offset": [10.5, 11.2], "Num_Sensors": [2, 2]}
    )

    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    assert processor.data_dir == config.processed_dir
    assert processor.config == config
    assert len(processor.offsets) == 2
    assert processor.offsets[54.0] == 10.5
    assert processor.offsets[53.0] == 11.2


def test_convert_to_navd88():
    """Test conversion to NAVD88 elevations."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [2]}
    )

    test_data = pd.DataFrame(
        {"Time (Seconds)": [0, 60, 120], "Sensor_1": [5.0, 6.0, 7.0]}
    )

    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    # Process the data
    processed = processor.convert_to_navd88(test_data, "Sensor_1", 54.0)

    # Check time conversion
    assert "Time (Minutes)" in processed.columns
    assert processed["Time (Minutes)"].to_numpy().tolist() == [0.0, 1.0, 2.0]

    # Check sensor values were transformed
    assert (
        processed["Sensor_1"].to_numpy().tolist()
        != test_data["Sensor_1"].to_numpy().tolist()
    )

    # Ensure Y offset was applied
    constants = config.navd88_constants

    def expected_formula(x):
        return (
            -(x + constants.offset_a - constants.offset_b) * constants.scale_factor
            + 10.5
        )

    for i, val in enumerate(test_data["Sensor_1"]):
        assert processed["Sensor_1"].iloc[i] == pytest.approx(expected_formula(val))


def test_convert_to_navd88_missing_offset_raises():
    """Test NAVD88 conversion raises when the river-mile offset is missing."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [2]}
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )
    data = pd.DataFrame({"Time (Seconds)": [0], "Sensor_1": [5.0]})

    with pytest.raises(ValueError, match="No Y_Offset found"):
        processor.convert_to_navd88(data, "Sensor_1", 53.0)


def test_setup_offsets_coerces_string_values():
    """Test offset setup coerces numeric strings to floats."""
    config = Config()
    summary_data = pd.DataFrame(
        {
            "River_Mile": pd.Series(["54.0"], dtype=object),
            "Y_Offset": pd.Series(["10.5"], dtype=object),
            "Num_Sensors": [2],
        }
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    assert processor.offsets == {54.0: 10.5}

    data = pd.DataFrame({"Time (Seconds)": [0], "Sensor_1": [5.0]})
    processed = processor.convert_to_navd88(data, "Sensor_1", 54.0)
    constants = config.navd88_constants
    expected = (
        -(5.0 + constants.offset_a - constants.offset_b) * constants.scale_factor + 10.5
    )
    assert processed["Sensor_1"].iloc[0] == pytest.approx(expected)


@pytest.mark.parametrize(
    ("river_miles", "y_offsets"),
    [
        ([54.0], ["abc"]),
        ([54.0], [np.nan]),
        (["RM54"], [10.5]),
        ([54.0], [np.inf]),
        ([54.0], [True]),
        ([54.0], pd.Series([True], dtype=object)),
        ([54.0], pd.Series(pd.to_datetime(["2020-01-01"]))),
        ([54.0], pd.Series(pd.to_timedelta([1], unit="s"))),
    ],
)
def test_setup_offsets_rejects_invalid_values(river_miles, y_offsets):
    """Test offset setup rejects non-numeric and non-finite values."""
    config = Config()
    summary_data = pd.DataFrame(
        {
            "River_Mile": river_miles,
            "Y_Offset": y_offsets,
            "Num_Sensors": [2],
        }
    )

    with pytest.raises(ValueError, match="non-numeric or non-finite"):
        SeatekDataProcessor(
            data_dir=config.processed_dir, summary_data=summary_data, config=config
        )


def test_setup_offsets_conflicting_duplicates_raise():
    """Test conflicting duplicate offsets are rejected and identical ones pass."""
    config = Config()
    conflicting_summary = pd.DataFrame(
        {
            "River_Mile": [54.0, 54.0],
            "Y_Offset": [10.5, 11.0],
            "Num_Sensors": [2, 2],
        }
    )

    with pytest.raises(ValueError, match="Conflicting"):
        SeatekDataProcessor(
            data_dir=config.processed_dir,
            summary_data=conflicting_summary,
            config=config,
        )

    identical_summary = conflicting_summary.assign(Y_Offset=[10.5, 10.5])
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=identical_summary, config=config
    )
    assert processor.offsets == {54.0: 10.5}


def test_setup_sensors_error():
    """Test _setup_sensors raises ValueError when no sensor columns are present."""
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir) / "RM_42.5.xlsx"

        river_mile_data = RiverMileData(temp_path)

        # Manually set data missing any "Sensor_" columns
        river_mile_data.data = pd.DataFrame(
            {
                "Time (Seconds)": [0, 1],
                "Year": [2023, 2023],
                "Hydrograph (Lagged)": [1.0, 2.0],
            }
        )

        with pytest.raises(ValueError, match="No sensor columns found"):
            river_mile_data._setup_sensors()


def test_process_data_missing_river_mile():
    """Test that process_data raises ValueError for an unknown river mile."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [2]}
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    with pytest.raises(ValueError, match="No data loaded for River Mile 99.0"):
        processor.process_data(99.0, 2023, "Sensor_1")


def test_process_data_internal_error():
    """Test that internal errors during processing propagate properly."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [2]}
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    rm_data = mock.Mock()
    rm_data.year_data_cache = {
        2023: pd.DataFrame(
            {"Time (Seconds)": [0], "Time (Minutes)": [0], "Sensor_1": [1.0]}
        )
    }
    processor.river_mile_data[54.0] = rm_data

    with mock.patch.object(
        processor,
        "convert_to_navd88",
        side_effect=RuntimeError("Dataframe processing failed"),
    ):
        with pytest.raises(RuntimeError, match="Dataframe processing failed"):
            processor.process_data(54.0, 2023, "Sensor_1")


def test_process_data_extra_river_mile_without_offset_raises():
    """Test processing fails when loaded river-mile data has no summary offset."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [2]}
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )

    rm_data = mock.Mock()
    rm_data.year_data_cache = {
        2023: pd.DataFrame(
            {"Time (Seconds)": [0], "Time (Minutes)": [0], "Sensor_1": [1.0]}
        )
    }
    processor.river_mile_data[53.0] = rm_data

    with pytest.raises(ValueError, match="No Y_Offset found"):
        processor.process_data(53.0, 2023, "Sensor_1")
