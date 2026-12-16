"""Tests for the data processor module."""

import tempfile
from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

from src.hydrograph_seatek_analysis.core.config import Config
from src.hydrograph_seatek_analysis.data.processor import (
    ProcessingMetrics,
    RiverMileData,
    RiverMileLoadError,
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


def _make_two_rm_processor():
    """Build a processor with two river miles for load_data tests."""
    config = Config()
    summary_data = pd.DataFrame(
        {
            "River_Mile": [54.0, 53.0],
            "Y_Offset": [10.5, 11.2],
            "Num_Sensors": [2, 2],
        }
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )
    return processor


def _run_load_data(processor, side_effect=None):
    """Load two mocked river mile files."""
    with (
        mock.patch.object(
            processor,
            "_find_river_mile_files",
            return_value=[Path("RM_53.0.xlsx"), Path("RM_54.0.xlsx")],
        ),
        mock.patch.object(
            RiverMileData, "load_data", autospec=True, side_effect=side_effect
        ),
    ):
        processor.load_data()


def test_load_data_raises_when_one_river_mile_file_fails():
    """Test that load_data raises after attempting all river mile files."""
    processor = _make_two_rm_processor()

    with pytest.raises(RiverMileLoadError) as exc_info:
        _run_load_data(processor, side_effect=[ValueError("corrupt"), None])

    assert exc_info.value.failures == {"RM_53.0.xlsx": "corrupt"}
    assert exc_info.value.total == 2
    assert 54.0 in processor.river_mile_data
    assert 53.0 not in processor.river_mile_data


def test_load_data_raises_when_all_river_mile_files_fail():
    """Test that load_data reports every failed river mile file."""
    processor = _make_two_rm_processor()

    with pytest.raises(RiverMileLoadError) as exc_info:
        _run_load_data(
            processor,
            side_effect=[ValueError("corrupt"), ValueError("corrupt")],
        )

    assert set(exc_info.value.failures) == {"RM_53.0.xlsx", "RM_54.0.xlsx"}
    assert exc_info.value.total == 2
    assert processor.river_mile_data == {}


def test_load_data_succeeds_when_all_files_load():
    """Test that load_data succeeds when every river mile file loads."""
    processor = _make_two_rm_processor()
    _run_load_data(processor)

    assert 53.0 in processor.river_mile_data
    assert 54.0 in processor.river_mile_data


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


def _processor_for_year(frame: pd.DataFrame) -> SeatekDataProcessor:
    """Processor whose only loaded year is the given frame."""
    config = Config()
    summary_data = pd.DataFrame(
        {"River_Mile": [54.0], "Y_Offset": [10.5], "Num_Sensors": [1]}
    )
    processor = SeatekDataProcessor(
        data_dir=config.processed_dir, summary_data=summary_data, config=config
    )
    rm_data = mock.Mock()
    rm_data.year_data_cache = {2023: frame}
    processor.river_mile_data[54.0] = rm_data
    return processor


def test_process_data_counts_rows_the_mask_drops():
    """invalid_rows is rows omitted from the merge, not rows conversion kept."""
    frame = pd.DataFrame(
        {
            "Time (Seconds)": [0.0, 60.0],
            "Time (Minutes)": [0.0, 1.0],
            "Sensor_1": [1.0, float("nan")],
        }
    )
    merged, metrics = _processor_for_year(frame).process_data(54.0, 2023, "Sensor_1")

    assert metrics.original_rows == 2
    assert metrics.null_values == 1
    assert metrics.valid_rows == 1
    assert metrics.invalid_rows == 1
    assert len(merged) == 1


def test_process_data_all_masked_rows_are_invalid():
    """An empty merge reports every input row as invalid."""
    frame = pd.DataFrame(
        {
            "Time (Seconds)": [0.0, 60.0],
            "Time (Minutes)": [0.0, 1.0],
            "Sensor_1": [float("nan"), float("nan")],
        }
    )
    merged, metrics = _processor_for_year(frame).process_data(54.0, 2023, "Sensor_1")

    assert metrics.valid_rows == 0
    assert metrics.invalid_rows == 2
    assert merged.empty
