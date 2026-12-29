from pathlib import Path

"""
Data validation utilities for Seatek sensor data.
"""

import logging
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

import numpy as np
import pandas as pd

from ..core.config import Config
from ..utils.security import validate_file_size

logger = logging.getLogger(__name__)

_NON_MEASUREMENT_DTYPE_KINDS = frozenset("bMmc")


class DataValidator:
    """Validates data files and structure."""

    def __init__(self, config: Config):
        """
        Initialize validator with configuration.

        Args:
            config: Application configuration
        """
        self.config = config

    def _create_stateful_col_filter(
        self, keep_condition: Callable[[Any], bool]
    ) -> Tuple[Callable[[Any], bool], List[str]]:
        """Creates a stateful column filter that always includes the first column."""
        seen_cols: List[str] = []

        def filter_func(col: Any) -> bool:
            is_first = not seen_cols
            seen_cols.append(col)
            return keep_condition(col) or is_first

        return filter_func, seen_cols

    def _calculate_missing_values(self, df: pd.DataFrame, columns: set) -> dict:
        """Helper to calculate missing values efficiently."""
        # ⚡ Bolt Optimization: Replace df[cols].isna().sum() with dictionary comprehension and np.count_nonzero
        # to avoid the overhead of creating an intermediate boolean DataFrame in memory and implicit type casting.
        # ⚡ Bolt Optimization: Replacing .values with .to_numpy() is the modern, recommended, and slightly safer/faster method for pandas data extraction.
        return {col: np.count_nonzero(pd.isna(df[col].to_numpy())) for col in columns}

    @staticmethod
    def _coerce_numeric_series(
        series: pd.Series,
    ) -> np.ndarray:
        """Coerce numeric-like values, rejecting non-measurement dtypes."""
        if series.dtype.kind in _NON_MEASUREMENT_DTYPE_KINDS:
            return np.full(len(series), np.nan, dtype=np.float64)
        if pd.api.types.is_object_dtype(series):
            series = series.mask(
                series.map(
                    lambda v: isinstance(
                        v, (bool, np.bool_, complex, np.complexfloating)
                    )
                )
            )
        return pd.to_numeric(series, errors="coerce").to_numpy(dtype=np.float64)

    @staticmethod
    def _record_offset(
        offsets: dict[float, float],
        conflicting_rms: set[float],
        river_mile: float,
        offset: float,
    ) -> None:
        """Record a valid offset unless it conflicts with an existing value."""
        has_conflict = river_mile in conflicting_rms or (
            river_mile in offsets and offsets[river_mile] != offset
        )
        if has_conflict:
            conflicting_rms.add(river_mile)
            offsets.pop(river_mile, None)
        else:
            offsets[river_mile] = offset

    def _validate_offset_values(
        self, summary_df: pd.DataFrame
    ) -> tuple[list[Any], list[float], dict[float, float]]:
        """Return invalid rows, conflicting river miles, and valid offsets."""
        river_miles = self._coerce_numeric_series(summary_df["River_Mile"])
        y_offsets = self._coerce_numeric_series(summary_df["Y_Offset"])

        invalid = ~(np.isfinite(river_miles) & np.isfinite(y_offsets))
        invalid_rows = summary_df.index[invalid].tolist()

        offsets: dict[float, float] = {}
        conflicting_rms: set[float] = set()
        for river_mile, offset in zip(river_miles, y_offsets):
            if not (np.isfinite(river_mile) and np.isfinite(offset)):
                continue
            self._record_offset(
                offsets, conflicting_rms, float(river_mile), float(offset)
            )

        return invalid_rows, sorted(conflicting_rms), offsets

    def validate_summary_file(self) -> Optional[Dict[str, Any]]:
        """
        Validate summary data file.

        Returns:
            Dictionary with validation results or None if validation fails
        """
        summary_file = self.config.summary_file

        try:
            # SECURITY: Limit file size to prevent memory exhaustion (DoS)
            try:
                validate_file_size(summary_file, self.config.max_file_size_bytes)
            except (ValueError, FileNotFoundError) as e:
                logger.error(str(e))
                return None

            required_cols = {"River_Mile", "Y_Offset", "Num_Sensors"}

            # Optimization: load columns dynamically and validate headers in a single pass using stateless lambda
            summary_df = pd.read_excel(
                summary_file,
                usecols=lambda col: col in required_cols,
                dtype={"River_Mile": object, "Y_Offset": object},
            )
            columns = list(summary_df.columns)

            missing = [col for col in required_cols if col not in columns]
            if missing:
                logger.error(f"Missing required columns in summary data: {missing}")
                return None

            # River_Mile/Y_Offset are loaded as objects to preserve Excel booleans;
            # _validate_offset_values performs their numeric validation.
            if not pd.api.types.is_numeric_dtype(summary_df["Num_Sensors"]):
                logger.warning("Num_Sensors column is not numeric")

            # Check for missing values
            missing_values = self._calculate_missing_values(summary_df, required_cols)
            if any(missing_values.values()):
                logger.warning(
                    f"Missing values detected in summary data: {missing_values}"
                )

            invalid_offset_rows, conflicting_offset_rms, offsets = (
                self._validate_offset_values(summary_df)
            )

            return {
                "file": summary_file.name,
                "columns": list(summary_df.columns),
                "rows": len(summary_df),
                "required_columns_present": len(missing) == 0,
                "river_miles": summary_df["River_Mile"]
                .to_numpy()
                .tolist(),  # ⚡ Bolt Optimization: Faster Series to list conversion
                "missing_values": missing_values,  # ⚡ Bolt Optimization: Avoid Series.to_dict() overhead
                "offsets_valid": not invalid_offset_rows and not conflicting_offset_rms,
                "invalid_offset_rows": invalid_offset_rows,
                "conflicting_offset_rms": conflicting_offset_rms,
                "offset_river_miles": sorted(offsets),
            }

        except Exception as e:
            logger.error(f"Error validating summary file: {str(e)}")
            return None

    def _extract_hydro_years(self, df: pd.DataFrame) -> Optional[List[int]]:
        """Helper to extract years safely."""
        if "Year" not in df.columns or len(df) == 0:
            return None
        year_arr = np.asarray(df["Year"].to_numpy(), dtype=np.float64)
        if len(year_arr) == 0 or np.isnan(year_arr).all():
            return None
        years = np.unique(year_arr[~np.isnan(year_arr)])
        return cast(List[int], years.astype(int).tolist())

    def _extract_range(
        self, df: pd.DataFrame, col: str, type_cast: Callable
    ) -> Optional[List]:
        """Extract min and max range for a column."""
        if col not in df.columns or len(df) == 0:
            return None
        arr = np.asarray(df[col].to_numpy(), dtype=np.float64)
        if len(arr) == 0 or np.isnan(arr).all():
            return None
        return [
            type_cast(np.nanmin(arr)),
            type_cast(np.nanmax(arr)),
        ]

    def _extract_hydro_time_range(self, df: pd.DataFrame) -> Optional[List[float]]:
        """Helper to extract time range safely."""
        return self._extract_range(df, "Time (Seconds)", float)

    def _process_hydro_sheet(
        self, excel: Any, hydro_file: Any, sheet: str
    ) -> Dict[str, Any]:
        """Process a single hydrograph sheet."""
        required_cols = {"Time (Seconds)", "Year"}

        # Optimization: check headers and conditionally load only required in single pass.
        # First column is unconditionally included as an anchor to guarantee a non-empty dataframe for row-count retrieval.
        filter_cols, seen_cols = self._create_stateful_col_filter(
            lambda c: c in required_cols
        )

        # SECURITY: Limit file size to prevent memory exhaustion (DoS)
        validate_file_size(hydro_file, self.config.max_file_size_bytes)

        df = pd.read_excel(excel, sheet_name=sheet, usecols=filter_cols)
        columns = list(seen_cols)
        missing = [col for col in required_cols if col not in columns]

        years = self._extract_hydro_years(df)
        time_range = self._extract_hydro_time_range(df)

        return {
            "name": sheet,
            "columns": columns,
            "rows": len(df),
            "required_columns_present": len(missing) == 0,
            "years": years,
            "time_range": time_range,
        }

    def validate_hydro_file(self) -> Optional[Dict[str, Any]]:
        """
        Validate hydrograph data file.

        Returns:
            Dictionary with validation results or None if validation fails
        """
        hydro_file = self.config.hydro_file

        try:
            # SECURITY: Limit file size to prevent memory exhaustion (DoS)
            try:
                validate_file_size(hydro_file, self.config.max_file_size_bytes)
            except (ValueError, FileNotFoundError) as e:
                logger.error(str(e))
                return None

            with pd.ExcelFile(hydro_file) as excel:
                sheets = excel.sheet_names
                rm_sheets = [
                    s for s in sheets if isinstance(s, str) and s.startswith("RM_")
                ]

                if not rm_sheets:
                    logger.error("No river mile sheets found in hydrograph file")
                    return None

                sheet_info = [
                    self._process_hydro_sheet(excel, hydro_file, sheet)
                    for sheet in rm_sheets
                ]

                return {
                    "file": hydro_file.name,
                    "sheets": sheet_info,
                    "river_mile_sheets": rm_sheets,
                }

        except Exception as e:
            logger.error(f"Error validating hydrograph file: {str(e)}")
            return None

    def _extract_processed_year_range(self, df: pd.DataFrame) -> Optional[List[int]]:
        return self._extract_range(df, "Year", int)

    def _extract_processed_time_range(self, df: pd.DataFrame) -> Optional[List[float]]:
        return self._extract_range(df, "Time (Seconds)", float)

    def _process_processed_file(
        self, file_path: Path, required_cols: set[str]
    ) -> Dict[str, Any]:
        """Process a single processed river mile file."""
        # Extract river mile
        try:
            rm_str = file_path.stem.split("_")[1]
            river_mile = float(rm_str)
        except (IndexError, ValueError):
            logger.warning(f"Invalid river mile file name: {file_path.name}")
            river_mile = None

        # Optimization: load columns dynamically and load in a single pass.
        # First column is unconditionally included as an anchor so df may include a column that is neither required nor a Sensor_ column.
        filter_cols, seen_cols = self._create_stateful_col_filter(
            lambda c: c in required_cols or str(c).startswith("Sensor_")
        )

        df = pd.read_excel(file_path, usecols=filter_cols)
        columns = list(seen_cols)

        missing = [col for col in required_cols if col not in columns]
        sensor_cols = [col for col in columns if str(col).startswith("Sensor_")]

        # Check data range
        year_range = self._extract_processed_year_range(df)
        time_range = self._extract_processed_time_range(df)

        return {
            "file": file_path.name,
            "river_mile": river_mile,
            "river_mile_valid": river_mile is not None,
            "columns": columns,
            "rows": len(df),
            "required_columns_present": len(missing) == 0,
            "sensor_columns": sensor_cols,
            "year_range": year_range,
            "time_range": time_range,
        }

    def validate_processed_files(self) -> List[Dict[str, Any]]:
        """
        Validate processed river mile files.

        Returns:
            List of dictionaries with validation results for each file
        """
        results: List[Dict[str, Any]] = []
        processed_dir = self.config.processed_dir

        if not processed_dir.exists():
            logger.error(f"Processed directory not found: {processed_dir}")
            return results

        rm_files = list(processed_dir.glob("RM_*.xlsx"))
        required_cols = {"Time (Seconds)", "Year"}

        for file_path in rm_files:
            try:
                # SECURITY: Limit file size to prevent memory exhaustion (DoS)
                try:
                    validate_file_size(file_path, self.config.max_file_size_bytes)
                except (ValueError, FileNotFoundError) as e:
                    logger.error(str(e))
                    results.append({"file": file_path.name, "error": str(e)})
                    continue

                res = self._process_processed_file(file_path, required_cols)
                results.append(res)

            except Exception as e:
                logger.error(
                    f"Error validating processed file {file_path.name}: {str(e)}"
                )
                results.append({"file": file_path.name, "error": str(e)})

        return results

    @staticmethod
    def _entry_is_valid(entry: Dict[str, Any]) -> bool:
        """
        Check that a hydro sheet or processed file result passed validation.

        Args:
            entry: Result dict for one hydro sheet or processed file.

        Returns:
            True if required columns are present and no error was recorded.
        """
        return (
            "error" not in entry
            and entry.get("required_columns_present") is True
            and entry.get("river_mile_valid", True) is True
        )

    def _compute_overall_valid(self, results: Dict[str, Any]) -> bool:
        """
        Derive the overall verdict from the detailed validation results.

        Args:
            results: Combined validation results from run_validation.

        Returns:
            True only if every detailed check passed.
        """
        summary, hydro = results["summary"], results["hydrograph"]
        processed, consistency = results["processed"], results["river_mile_consistency"]
        hydro_sheets = (hydro or {}).get("sheets", [])
        checks = (
            summary is not None,
            summary is not None and summary.get("offsets_valid") is True,
            hydro is not None,
            bool(processed),
            all(map(self._entry_is_valid, hydro_sheets)),
            all(map(self._entry_is_valid, processed)),
            bool(
                consistency
                and consistency["all_summary_rms_processed"]
                and consistency["all_processed_rms_have_summary_offsets"]
            ),
        )
        return all(checks)

    def run_validation(self) -> Dict[str, Any]:
        """
        Run full validation on all data files.

        Returns:
            Dictionary with validation results
        """
        logger.info("Running data validation")

        summary_validation = self.validate_summary_file()
        hydro_validation = self.validate_hydro_file()
        processed_validation = self.validate_processed_files()

        # Check for consistency between summary and processed files
        river_mile_consistency = None

        if summary_validation and processed_validation:
            # Extract river miles from summary and processed files. Normalize summary
            # values the same way as offset validation so numeric strings match the
            # float river miles parsed from processed filenames.
            summary_rm_values = self._coerce_numeric_series(
                pd.Series(summary_validation.get("river_miles", []))
            )
            summary_rms = {float(rm) for rm in summary_rm_values if np.isfinite(rm)}
            processed_rms = {
                float(r["river_mile"])
                for r in processed_validation
                if r.get("river_mile") is not None
            }

            # Check for consistency
            missing_rms = summary_rms - processed_rms
            extra_rms = processed_rms - summary_rms

            summary_offset_rms = {
                float(rm) for rm in summary_validation.get("offset_river_miles", [])
            }
            processed_rms_missing_offsets = processed_rms - summary_offset_rms
            invalid_processed_files = sorted(
                str(r.get("file"))
                for r in processed_validation
                if r.get("river_mile_valid") is False
            )

            river_mile_consistency = {
                "all_summary_rms_processed": len(missing_rms) == 0,
                "all_processed_rms_have_summary_offsets": (
                    not processed_rms_missing_offsets and not invalid_processed_files
                ),
                "missing_processed_rms": list(missing_rms),
                "extra_processed_rms": list(extra_rms),
                "processed_rms_missing_summary_offsets": sorted(
                    processed_rms_missing_offsets
                ),
                "invalid_processed_files": invalid_processed_files,
            }

        results: Dict[str, Any] = {
            "summary": summary_validation,
            "hydrograph": hydro_validation,
            "processed": processed_validation,
            "river_mile_consistency": river_mile_consistency,
        }
        results["overall_valid"] = self._compute_overall_valid(results)
        return results
