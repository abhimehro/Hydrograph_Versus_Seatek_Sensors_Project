"""Tests for the data validator module."""

from pathlib import Path
from unittest import mock

import pandas as pd
import pytest

from src.hydrograph_seatek_analysis.core.config import Config
from src.hydrograph_seatek_analysis.data.validator import DataValidator


def _setup_mock_stat(size=1000):
    """Return a mock stat object with a specific size."""
    return mock.Mock(st_size=size)


def _rm_entry(rm, valid=True):
    return {
        "river_mile": rm,
        "river_mile_valid": rm is not None,
        "required_columns_present": valid,
    }


def _hydro(valid=True):
    return {"sheets": [{"name": "RM_54.0", "required_columns_present": valid}]}


def _summary(river_miles, offsets_valid=True, offset_river_miles=None):
    if offset_river_miles is None:
        offset_river_miles = [float(rm) for rm in river_miles]
    return {
        "river_miles": river_miles,
        "offsets_valid": offsets_valid,
        "offset_river_miles": offset_river_miles,
    }


def _run_validation(summary, hydro, processed):
    with (
        mock.patch.object(DataValidator, "validate_summary_file", return_value=summary),
        mock.patch.object(DataValidator, "validate_hydro_file", return_value=hydro),
        mock.patch.object(
            DataValidator, "validate_processed_files", return_value=processed
        ),
    ):
        return DataValidator(Config()).run_validation()


def _validate_summary_with_df(mock_read_excel, mock_df):
    """Validate a mocked summary workbook."""

    def mock_read_excel_func(*args, **kwargs):
        usecols = kwargs.get("usecols")
        if callable(usecols):
            for col in mock_df.columns:
                usecols(col)
        return mock_df

    mock_read_excel.side_effect = mock_read_excel_func
    validator = DataValidator(Config())
    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "stat", return_value=_setup_mock_stat()),
    ):
        return validator.validate_summary_file()


def test_validator_initialization():
    """Test DataValidator initialization."""
    config = Config()
    validator = DataValidator(config)
    assert validator.config == config


@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_summary_file(mock_read_excel, mock_is_symlink):
    """Test validate_summary_file with mocked Excel file."""
    mock_df = pd.DataFrame(
        {"River_Mile": [54.0, 53.0], "Y_Offset": [10.5, 11.2], "Num_Sensors": [2, 2]}
    )

    def mock_read_excel_func(*args, **kwargs):
        usecols = kwargs.get("usecols")
        if callable(usecols):
            for col in mock_df.columns:
                usecols(col)
        return mock_df

    mock_read_excel.side_effect = mock_read_excel_func

    config = Config()
    validator = DataValidator(config)

    # Mock exists check to avoid file not found error
    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "stat", return_value=_setup_mock_stat()),
    ):
        result = validator.validate_summary_file()

    assert result is not None
    assert result["file"] == config.summary_file.name
    assert result["rows"] == 2
    assert "River_Mile" in result["columns"]
    assert result["required_columns_present"] is True
    assert result["river_miles"] == [54.0, 53.0]
    assert result["offsets_valid"] is True
    assert result["invalid_offset_rows"] == []
    assert result["conflicting_offset_rms"] == []
    assert result["offset_river_miles"] == [53.0, 54.0]


@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_summary_file_missing_columns(mock_read_excel, mock_is_symlink):
    """Test validate_summary_file with missing columns."""
    mock_df = pd.DataFrame(
        {
            "River_Mile": [54.0, 53.0],
            # Missing Y_Offset and Num_Sensors
        }
    )

    def mock_read_excel_func(*args, **kwargs):
        usecols = kwargs.get("usecols")
        if callable(usecols):
            for col in mock_df.columns:
                usecols(col)
        return mock_df

    mock_read_excel.side_effect = mock_read_excel_func

    config = Config()
    validator = DataValidator(config)

    # For missing columns, the validator returns None
    # Mock exists check to avoid file not found error
    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "stat", return_value=_setup_mock_stat()),
    ):
        result = validator.validate_summary_file()

    assert result is None


def test_validate_summary_file_excel_mixed_boolean_offset(tmp_path):
    """Test mixed Excel boolean/numeric offsets keep boolean cells invalid."""
    config = Config(base_dir=tmp_path)
    pd.DataFrame(
        {
            "River_Mile": [54.0, 55.0],
            "Y_Offset": [True, 10.5],
            "Num_Sensors": [1, 1],
        }
    ).to_excel(config.summary_file, index=False)

    result = DataValidator(config).validate_summary_file()

    assert result is not None
    assert result["offsets_valid"] is False
    assert result["invalid_offset_rows"] == [0]


@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_summary_file_invalid_offset(mock_read_excel, mock_is_symlink):
    """Test invalid Y_Offset values are reported and invalidate the summary."""
    result = _validate_summary_with_df(
        mock_read_excel,
        pd.DataFrame(
            {
                "River_Mile": [54.0],
                "Y_Offset": ["not-a-number"],
                "Num_Sensors": [2],
            }
        ),
    )

    assert result is not None
    assert result["offsets_valid"] is False
    assert result["invalid_offset_rows"] == [0]
    assert result["conflicting_offset_rms"] == []


@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_summary_file_conflicting_offsets(mock_read_excel, mock_is_symlink):
    """Test duplicate river miles with conflicting offsets invalidate the summary."""
    result = _validate_summary_with_df(
        mock_read_excel,
        pd.DataFrame(
            {
                "River_Mile": [54.0, 54.0],
                "Y_Offset": [10.5, 11.0],
                "Num_Sensors": [2, 2],
            }
        ),
    )

    assert result is not None
    assert result["offsets_valid"] is False
    assert result["invalid_offset_rows"] == []
    assert result["conflicting_offset_rms"] == [54.0]


@mock.patch("pandas.ExcelFile")
@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_hydro_file(mock_read_excel, mock_is_symlink, mock_excel_file_cls):
    """Test validate_hydro_file with mocked Excel file."""
    # Create mock ExcelFile instance
    mock_excel_file = mock.MagicMock()
    mock_excel_file.sheet_names = ["RM_54.0", "RM_53.0", "OtherSheet"]
    mock_excel_file_cls.return_value.__enter__.return_value = mock_excel_file

    # Mock read_excel return values
    df_54 = pd.DataFrame({"Time (Seconds)": [0, 60, 120], "Year": [1, 1, 1]})
    df_53 = pd.DataFrame({"Time (Seconds)": [0, 60, 120], "Year": [1, 1, 1]})

    # Configure mock to return different values based on sheet name
    def mock_read_excel_hydro(*args, **kwargs):
        sheet = kwargs.get("sheet_name")
        df = (
            df_54
            if sheet == "RM_54.0"
            else df_53 if sheet == "RM_53.0" else pd.DataFrame()
        )
        usecols = kwargs.get("usecols")
        if callable(usecols):
            for col in df.columns:
                usecols(col)
        return df

    mock_read_excel.side_effect = mock_read_excel_hydro

    config = Config()
    validator = DataValidator(config)

    # Mock exists check to avoid file not found error
    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "stat", return_value=_setup_mock_stat()),
    ):
        result = validator.validate_hydro_file()

    assert result is not None
    assert result["file"] == config.hydro_file.name
    assert len(result["sheets"]) == 2  # Only RM_ sheets are processed
    assert result["river_mile_sheets"] == ["RM_54.0", "RM_53.0"]

    # Check sheet details
    sheet1 = next(s for s in result["sheets"] if s["name"] == "RM_54.0")
    assert sheet1["rows"] == 3
    assert sheet1["required_columns_present"] is True
    assert sheet1["years"] == [1]
    assert sheet1["time_range"] == [0, 120]


@mock.patch("pandas.ExcelFile")
@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_hydro_file_missing_columns(
    mock_read_excel, mock_is_symlink, mock_excel_file_cls
):
    """Test validate_hydro_file behavior when required columns are absent."""
    mock_excel_file = mock.MagicMock()
    mock_excel_file.sheet_names = ["RM_54.0"]
    mock_excel_file_cls.return_value.__enter__.return_value = mock_excel_file

    # Missing 'Time (Seconds)' and 'Year'
    df_missing = pd.DataFrame(
        {"SomeOtherCol": [0, 60, 120], "YetAnotherCol": [1, 1, 1]}
    )

    def mock_read_excel_hydro(*args, **kwargs):
        usecols = kwargs.get("usecols")
        if callable(usecols):
            # Our stateful filter logic expects columns to be passed iteratively
            for col in df_missing.columns:
                usecols(col)
        # Because we load at least the first column, we mock the dataframe subset
        return df_missing[["SomeOtherCol"]]

    mock_read_excel.side_effect = mock_read_excel_hydro

    config = Config()
    validator = DataValidator(config)

    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "stat", return_value=_setup_mock_stat()),
    ):
        result = validator.validate_hydro_file()

    assert result is not None
    sheet1 = result["sheets"][0]
    # Rows should match the length of the loaded first column (3 rows)
    assert sheet1["rows"] == 3
    # Required columns were absent
    assert sheet1["required_columns_present"] is False
    assert sheet1["years"] is None
    assert sheet1["time_range"] is None


@mock.patch.object(Path, "is_symlink", return_value=False)
@mock.patch("pandas.read_excel")
def test_validate_processed_files_missing_columns(mock_read_excel, mock_is_symlink):
    """Test validate_processed_files behavior when required and sensor columns are absent."""
    df_missing = pd.DataFrame({"RandomData": [1.0, 2.0], "MoreRandomData": [3.0, 4.0]})

    def mock_read_excel_proc(*args, **kwargs):
        usecols = kwargs.get("usecols")
        if callable(usecols):
            for col in df_missing.columns:
                usecols(col)
        return df_missing[["RandomData"]]

    mock_read_excel.side_effect = mock_read_excel_proc

    config = Config()
    validator = DataValidator(config)

    # Create a mock path object that matches glob "RM_*.xlsx"
    mock_file = mock.MagicMock()
    mock_file.name = "RM_54.0.xlsx"
    mock_file.stem = "RM_54.0"
    mock_file.stat.return_value = _setup_mock_stat()
    mock_file.exists.return_value = True
    mock_file.is_symlink.return_value = False

    with (
        mock.patch.object(Path, "is_file", return_value=True),
        mock.patch.object(Path, "glob", return_value=[mock_file]),
    ):

        results = validator.validate_processed_files()

    assert len(results) == 1
    res = results[0]
    assert res["river_mile"] == 54.0
    assert res["river_mile_valid"] is True
    assert res["rows"] == 2
    assert res["required_columns_present"] is False
    assert res["sensor_columns"] == []
    assert res["year_range"] is None
    assert res["time_range"] is None


def test_run_validation_success():
    """Test run_validation when all files are valid and consistent."""
    summary = _summary([54.0, 53.0])
    hydro = _hydro()
    processed = [_rm_entry(54.0), _rm_entry(53.0)]
    result = _run_validation(summary, hydro, processed)

    assert result["summary"] == summary
    assert result["hydrograph"] == hydro
    assert result["processed"] == processed
    assert result["overall_valid"] is True

    assert result["river_mile_consistency"]["all_summary_rms_processed"] is True
    assert (
        result["river_mile_consistency"]["all_processed_rms_have_summary_offsets"]
        is True
    )
    assert set(result["river_mile_consistency"]["missing_processed_rms"]) == set()
    assert set(result["river_mile_consistency"]["extra_processed_rms"]) == set()


def test_run_validation_inconsistent():
    """Test run_validation when required summary river miles are missing."""
    result = _run_validation(
        _summary([54.0, 53.0]),
        _hydro(),
        [_rm_entry(54.0), _rm_entry(55.0)],
    )

    assert result["overall_valid"] is False
    assert result["river_mile_consistency"]["all_summary_rms_processed"] is False
    assert (
        result["river_mile_consistency"]["all_processed_rms_have_summary_offsets"]
        is False
    )
    assert set(result["river_mile_consistency"]["missing_processed_rms"]) == {53.0}
    assert set(result["river_mile_consistency"]["extra_processed_rms"]) == {55.0}


@pytest.mark.parametrize(
    "summary_rms, hydro, processed, expected",
    [
        (
            [54.0],
            _hydro(),
            [_rm_entry(54.0), _rm_entry(55.0)],
            False,
        ),
        ([54.0], _hydro(False), [_rm_entry(54.0)], False),
        ([54.0], _hydro(), [_rm_entry(54.0, False)], False),
        (
            [54.0],
            _hydro(),
            [_rm_entry(54.0), {"file": "RM_53.0.xlsx", "error": "boom"}],
            False,
        ),
    ],
    ids=[
        "extra_rms_only_invalid",
        "hydro_missing_columns",
        "processed_missing_columns",
        "processed_file_error",
    ],
)
def test_run_validation_overall_valid(summary_rms, hydro, processed, expected):
    """Test overall validity for detailed hydrograph and processed results."""
    result = _run_validation(_summary(summary_rms), hydro, processed)

    assert result["overall_valid"] is expected


def test_run_validation_rejects_unparseable_processed_river_mile():
    """Test processed files with invalid river-mile filenames fail validation."""
    result = _run_validation(
        _summary([54.0]),
        _hydro(),
        [
            _rm_entry(54.0),
            {
                "file": "RM_bad.xlsx",
                "river_mile": None,
                "river_mile_valid": False,
                "required_columns_present": True,
            },
        ],
    )

    assert result["overall_valid"] is False
    assert (
        result["river_mile_consistency"]["all_processed_rms_have_summary_offsets"]
        is False
    )
    assert result["river_mile_consistency"]["invalid_processed_files"] == [
        "RM_bad.xlsx"
    ]


def test_run_validation_accepts_numeric_string_summary_river_mile():
    """Test numeric-string summary river miles match processed float river miles."""
    result = _run_validation(_summary(["54.0"]), _hydro(), [_rm_entry(54.0)])

    assert result["overall_valid"] is True
    assert result["river_mile_consistency"]["missing_processed_rms"] == []
    assert result["river_mile_consistency"]["extra_processed_rms"] == []


def test_run_validation_blank_offset_counts_as_missing_coverage():
    """Test a processed mile with no valid summary offset lacks coverage."""
    result = _run_validation(
        _summary([54.0], offsets_valid=False, offset_river_miles=[]),
        _hydro(),
        [_rm_entry(54.0)],
    )

    consistency = result["river_mile_consistency"]
    assert result["overall_valid"] is False
    assert consistency["all_processed_rms_have_summary_offsets"] is False
    assert consistency["processed_rms_missing_summary_offsets"] == [54.0]


def test_run_validation_invalid_or_conflicting_offsets_fail():
    """Test invalid or conflicting summary offsets make validation fail."""
    result = _run_validation(
        _summary([54.0], offsets_valid=False),
        _hydro(),
        [_rm_entry(54.0)],
    )

    assert result["overall_valid"] is False


def test_run_validation_failure():
    """Test run_validation when files are invalid."""
    result = _run_validation(None, None, [])

    assert result["overall_valid"] is False
    assert result["river_mile_consistency"] is None
