"""
Data processing utilities for Seatek sensor data.
This module implements decoupled filtering for sensor and hydrograph values,
and merges the two streams using a full outer join so that all valid sensor readings
(as well as all valid lagged hydrograph measurements) are preserved.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, cast

import numpy as np
import numpy.typing as npt
import pandas as pd

from ..core.config import Config
from ..utils.security import validate_file_size

logger = logging.getLogger(__name__)

_NON_MEASUREMENT_DTYPE_CHECKS = (
    pd.api.types.is_bool_dtype,
    pd.api.types.is_datetime64_any_dtype,
    pd.api.types.is_timedelta64_dtype,
    pd.api.types.is_complex_dtype,
)


@dataclass
class ProcessingMetrics:
    """Metrics for data processing operations."""

    original_rows: int = 0
    invalid_rows: int = 0
    zero_values: int = 0
    null_values: int = 0
    valid_rows: int = 0

    def log_metrics(self) -> None:
        """Log processing metrics."""
        logger.info(
            "Data processing metrics:\n"
            f"  Original rows: {self.original_rows}\n"
            f"  Invalid rows: {self.invalid_rows}\n"
            f"  Zero values: {self.zero_values}\n"
            f"  Null values: {self.null_values}\n"
            f"  Valid rows: {self.valid_rows}"
        )


class RiverMileData:
    """Container for river mile–specific data and metadata."""

    def __init__(self, file_path: Path):
        """
        Initialize river mile data from file.

        Args:
            file_path: Path to the Excel file containing river mile data
        """
        self.file_path = file_path
        self.river_mile = self._extract_river_mile()
        self.data: Optional[pd.DataFrame] = None
        self.year_data_cache: Dict[int, pd.DataFrame] = {}
        self.y_offset: float = 0
        self.sensors: List[str] = []

    def _extract_river_mile(self) -> float:
        """
        Extract river mile from the filename.

        Returns:
            The river mile as a float

        Raises:
            ValueError: If the river mile cannot be extracted from the filename
        """
        try:
            rm_str = self.file_path.stem.split("_")[1]
            return float(rm_str)
        except (IndexError, ValueError) as e:
            raise ValueError(
                f"Invalid river mile file name: {self.file_path.name}"
            ) from e

    def load_data(self, max_file_size_bytes: int = 100 * 1024 * 1024) -> None:
        """
        Load and validate data from the Excel file.

        Args:
            max_file_size_bytes: Maximum allowed file size to prevent memory exhaustion

        Raises:
            Exception: If the data cannot be loaded or validated
        """
        try:
            # SECURITY: Limit file size to prevent memory exhaustion (DoS)
            validate_file_size(self.file_path, max_file_size_bytes)

            required_cols = {"Time (Seconds)", "Year"}

            # Optimization: load columns dynamically and load in a single pass using stateless lambda
            self.data = pd.read_excel(
                self.file_path,
                usecols=lambda col: (
                    col in required_cols
                    or str(col).startswith("Sensor_")
                    or col == "Hydrograph (Lagged)"
                ),
            )
            cols = list(self.data.columns)

            # Check required columns
            missing = [c for c in required_cols if c not in cols]
            if missing:
                raise ValueError(f"Missing required columns: {set(missing)}")

            # Find sensor columns
            self.sensors = [col for col in cols if str(col).startswith("Sensor_")]
            if not self.sensors:
                raise ValueError("No sensor columns found")

            # Keep original validation steps to ensure no methods are bypassed
            self._validate_data()
            self._setup_sensors()

            # ⚡ Bolt Optimization: Pre-calculate Time (Minutes) once during data loading
            # to avoid redundantly dividing Time (Seconds) by 60 for every sensor and year combination
            self.data["Time (Minutes)"] = (
                self.data["Time (Seconds)"].to_numpy(dtype=np.float64) / 60.0
            )

            # Optimization: Pre-group data by year to avoid O(N) boolean masking
            # for each sensor during data processing.
            self.year_data_cache = {}
            for raw_year, df in self.data.groupby("Year", sort=False):
                year = int(cast(int, raw_year))
                self.year_data_cache[year] = df
        except Exception as e:
            logger.error(f"Error loading {self.file_path.name}: {str(e)}")
            raise

    def _validate_data(self) -> None:
        """
        Ensure that required columns exist.

        Raises:
            ValueError: If required columns are missing
        """
        required_cols = {"Time (Seconds)", "Year"}
        missing = (
            required_cols - set(self.data.columns)
            if self.data is not None
            else required_cols
        )
        if missing:
            raise ValueError(f"Missing required columns: {missing}")

    def _setup_sensors(self) -> None:
        """
        Identify available sensor columns (those whose names begin with 'Sensor_').

        Raises:
            ValueError: If no sensor columns are found
        """
        self.sensors = (
            [col for col in self.data.columns if col.startswith("Sensor_")]
            if self.data is not None
            else []
        )
        if not self.sensors:
            raise ValueError("No sensor columns found")


class RiverMileLoadError(RuntimeError):
    """Raised when one or more river mile files fail to load."""

    def __init__(self, failures: Dict[str, str], total: int) -> None:
        """Initialize the aggregated failure details."""
        self.failures = failures
        self.total = total
        details = "; ".join(f"{name}: {err}" for name, err in failures.items())
        super().__init__(
            f"Failed to load {len(failures)} of {total} river mile files: {details}"
        )


@dataclass
class SeatekDataProcessor:
    """
    Handles Seatek sensor data processing and conversion to NAVD88,
    while independently filtering sensor and hydrograph streams and merging them.

    The key modifications are as follows:
    • Data (including sensor values) are first converted (e.g. to NAVD88) and time is converted to minutes.
    • The hydrograph stream (column "Hydrograph (Lagged)") is filtered to retain only its nonzero, non-null values.
    • The sensor stream is filtered separately to retain only nonzero, non-null sensor values.
    • If the sensor data are completely missing (but hydrograph data exist), the hydrograph values can be forced to 0.
    • Finally, the two streams are merged with an outer join on "Time (Seconds)" so that all valid sensor points are preserved,
      in addition to all valid hydrograph points.
    """

    data_dir: Path
    summary_data: pd.DataFrame
    config: Config
    river_mile_data: Dict[float, RiverMileData] = field(default_factory=dict)
    offsets: Dict[float, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Initialize processor after creation."""
        self._setup_offsets()

    def _coerce_numeric_column(self, column: str) -> npt.NDArray[np.float64]:
        """Coerce a summary column to floats, mapping non-measurement values to NaN."""
        series = self.summary_data[column]
        if any(check(series) for check in _NON_MEASUREMENT_DTYPE_CHECKS):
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

    def _setup_offsets(self) -> None:
        """Build validated Y_Offset values keyed by float river mile.

        Raises:
            ValueError: If River_Mile/Y_Offset are non-numeric or non-finite, or a
                river mile has conflicting offsets.
        """
        river_miles = self._coerce_numeric_column("River_Mile")
        y_offsets = self._coerce_numeric_column("Y_Offset")

        invalid = ~(np.isfinite(river_miles) & np.isfinite(y_offsets))
        if invalid.any():
            bad_rows = self.summary_data.index[invalid].tolist()
            raise ValueError(
                "Summary data has non-numeric or non-finite River_Mile/Y_Offset "
                f"values in rows: {bad_rows}"
            )

        offsets: Dict[float, float] = {}
        for rm, offset in zip(river_miles, y_offsets):
            key = float(rm)
            if key in offsets and offsets[key] != float(offset):
                raise ValueError(f"Conflicting Y_Offset values for River Mile {key}")
            offsets[key] = float(offset)
        self.offsets = offsets

    def _get_offset(self, river_mile: float) -> float:
        """Return the Y_Offset for a river mile.

        Raises:
            ValueError: If no offset exists for the river mile.
        """
        try:
            return self.offsets[float(river_mile)]
        except KeyError as e:
            raise ValueError(
                f"No Y_Offset found in summary data for River Mile {river_mile}"
            ) from e

    def convert_to_navd88(
        self, data: pd.DataFrame, sensor: str, river_mile: float, copy: bool = True
    ) -> pd.DataFrame:
        """
        Convert Seatek sensor readings to NAVD88 elevation using the
        river mile–specific offset, and convert time from seconds to minutes.

        Args:
            data: DataFrame containing sensor data.
            sensor: Name of the sensor column.
            river_mile: River mile for the data.
            copy: Whether to operate on a copy of ``data``. Defaults to ``True``.
                If ``True``, this method works on a copy and leaves the input
                ``data`` unchanged. If ``False``, this method mutates the
                passed-in DataFrame in place (it adds a ``"Time (Minutes)"``
                column and overwrites the specified ``sensor`` column) and
                returns the same object.

        Returns:
            DataFrame with converted sensor readings. When ``copy=False``,
            the returned DataFrame is the same object as the input ``data``.

        Raises:
            ValueError: If no Y_Offset exists for ``river_mile``.
        """
        processed = data.copy() if copy else data
        y_offset = self._get_offset(river_mile)

        # ⚡ Bolt Optimization: Ensure Time (Minutes) is calculated if missing.
        # This preserves backwards compatibility for external callers, while internal loops
        # avoid redundant calculation by pre-calculating it during load_data.
        if (
            "Time (Minutes)" not in processed.columns
            and "Time (Seconds)" in processed.columns
        ):
            processed["Time (Minutes)"] = (
                processed["Time (Seconds)"].to_numpy(dtype=np.float64) / 60.0
            )

        # Convert the sensor column to numeric and apply the NAVD88 conversion.
        # Optimization: Avoid pd.to_numeric if the column is already numeric.
        if pd.api.types.is_numeric_dtype(processed[sensor]):
            raw_data = processed[sensor]
        else:
            raw_data = pd.to_numeric(processed[sensor], errors="coerce")
        # Get conversion constants from config
        constants = self.config.navd88_constants

        # Optimization: Pre-calculate scalar coefficients to minimize memory allocations
        # and array operations. Math simplification:
        # -(raw_data + A - B) * C + D  ==>  raw_data * (-C) + (D - (A - B) * C)
        m = -constants.scale_factor
        b = y_offset + (constants.offset_a - constants.offset_b) * m

        processed[sensor] = raw_data.to_numpy(dtype=np.float64) * m + b

        return processed

    def _get_na_value(self, series: pd.Series) -> Any:
        """Return the appropriate NA sentinel for the series dtype.

        Args:
            series: The pandas Series to check.

        Returns:
            ``pd.NA`` for object-dtype series, ``np.nan`` otherwise.
        """
        return pd.NA if pd.api.types.is_object_dtype(series) else np.nan

    def _create_empty_merged(
        self, has_hydro: bool, sensor_any: bool, hydro_any: bool, sensor: str
    ) -> pd.DataFrame:
        """Create an empty DataFrame with the correct merged column order.

        Args:
            has_hydro: Whether hydrograph data is present.
            sensor_any: Whether any valid sensor readings exist.
            hydro_any: Whether any valid hydrograph readings exist.
            sensor: Name of the sensor column.

        Returns:
            An empty DataFrame with the appropriate columns.
        """
        cols = self._get_merged_columns(has_hydro, sensor_any, hydro_any, sensor)
        return pd.DataFrame(columns=cols)

    def _get_merged_columns(
        self, has_hydro: bool, sensor_any: bool, hydro_any: bool, sensor: str
    ) -> List[str]:
        """Determine the correct column order to match pd.merge output."""
        if not has_hydro:
            return ["Time (Seconds)", "Time (Minutes)", sensor]

        if not sensor_any:
            return ["Time (Seconds)", "Time (Minutes)", "Hydrograph (Lagged)"]
        elif not hydro_any:
            return ["Time (Seconds)", "Time (Minutes)", sensor]
        else:
            return [
                "Time (Seconds)",
                sensor,
                "Time (Minutes)",
                "Hydrograph (Lagged)",
            ]

    def _extract_year_data(
        self, river_mile: float, year: int, sensor: str
    ) -> Tuple[pd.DataFrame, ProcessingMetrics]:
        if river_mile not in self.river_mile_data:
            raise ValueError(f"No data loaded for River Mile {river_mile}")

        rm_data = self.river_mile_data[river_mile]

        # Optimization: Use pre-grouped year data cache instead of O(N) boolean masking
        cached_year_data = rm_data.year_data_cache.get(year)
        if cached_year_data is None:
            year_data = pd.DataFrame()
        else:
            # Optimization: Only extract the required columns (Time, current sensor, and Hydrograph)
            # to avoid redundantly copying all other sensor columns on every iteration.
            cols = ["Time (Seconds)", "Time (Minutes)", sensor]
            if "Hydrograph (Lagged)" in cached_year_data.columns:
                cols.append("Hydrograph (Lagged)")
            year_data = cached_year_data[cols].copy()

        metrics = ProcessingMetrics(original_rows=len(year_data))
        return year_data, metrics

    def _compute_validity_masks(
        self, processed: pd.DataFrame, sensor: str
    ) -> Tuple[npt.NDArray[np.bool_], Optional[npt.NDArray[np.bool_]], int, int]:
        sensor_vals = processed[sensor].to_numpy(dtype=np.float64)
        sensor_isna = np.isnan(sensor_vals)
        sensor_iszero = sensor_vals == 0

        null_values = int(np.count_nonzero(sensor_isna))
        zero_values = int(np.count_nonzero(sensor_iszero))

        # ⚡ Bolt Optimization: Combine conditions to avoid intermediate arrays where possible
        sensor_mask_arr = ~(sensor_isna | sensor_iszero)

        hydro_mask_arr: Optional[npt.NDArray[np.bool_]] = None

        has_hydro = "Hydrograph (Lagged)" in processed.columns
        if has_hydro:
            hydro_vals = processed["Hydrograph (Lagged)"].to_numpy(dtype=np.float64)
            hydro_mask_arr = ~(np.isnan(hydro_vals) | (hydro_vals == 0))

        return (
            sensor_mask_arr,
            hydro_mask_arr,
            null_values,
            zero_values,
        )

    def _apply_sensor_sentinels(
        self,
        merged: pd.DataFrame,
        sensor: str,
        sensor_keep_arr: npt.NDArray[np.bool_],
        has_hydro: bool,
    ) -> None:
        if not sensor_keep_arr.all():
            # ⚡ Bolt Optimization: Replace merged.loc[~mask, col] with merged[col] = np.where(mask, merged[col], na_val)
            # Use .to_numpy() on Pandas Series in np.where to bypass index alignment and __array__ coercion overhead.
            na_val = self._get_na_value(merged[sensor]) if has_hydro else np.nan
            merged[sensor] = np.where(
                sensor_keep_arr, merged[sensor].to_numpy(), na_val
            )

    def _apply_hydro_sentinels(
        self,
        merged: pd.DataFrame,
        hydro_keep_arr: npt.NDArray[np.bool_],
        sensor_any: bool,
        hydro_any: bool,
    ) -> None:
        if not hydro_keep_arr.all():
            na_val = self._get_na_value(merged["Hydrograph (Lagged)"])
            # ⚡ Bolt Optimization: Replace pd.Series.where with np.where and use .to_numpy() to avoid intermediate Pandas object allocation overhead
            merged["Hydrograph (Lagged)"] = np.where(
                hydro_keep_arr, merged["Hydrograph (Lagged)"].to_numpy(), na_val
            )

        if not sensor_any and hydro_any:
            merged["Hydrograph (Lagged)"] = 0

    def _apply_sentinels_and_merge(
        self,
        processed: pd.DataFrame,
        sensor: str,
        sensor_mask_arr: npt.NDArray[np.bool_],
        hydro_mask_arr: Optional[npt.NDArray[np.bool_]],
    ) -> pd.DataFrame:
        has_hydro = "Hydrograph (Lagged)" in processed.columns
        sensor_any = bool(sensor_mask_arr.any())

        keep_mask_arr = sensor_mask_arr
        hydro_any = False

        if has_hydro and hydro_mask_arr is not None:
            hydro_any = bool(hydro_mask_arr.any())
            keep_mask_arr = sensor_mask_arr | hydro_mask_arr

        merged = processed[keep_mask_arr].copy()
        sensor_keep_arr = sensor_mask_arr[keep_mask_arr]

        self._apply_sensor_sentinels(merged, sensor, sensor_keep_arr, has_hydro)

        if has_hydro and hydro_mask_arr is not None:
            hydro_keep_arr = hydro_mask_arr[keep_mask_arr]
            self._apply_hydro_sentinels(merged, hydro_keep_arr, sensor_any, hydro_any)

        cols = self._get_merged_columns(has_hydro, sensor_any, hydro_any, sensor)
        merged = merged[cols]

        return merged

    def process_data(
        self, river_mile: float, year: int, sensor: str
    ) -> Tuple[pd.DataFrame, ProcessingMetrics]:
        """
        Process data for a given river mile, year, and sensor with decoupled filtering.

        Steps:
        • Extract data for the specified year.
        • Convert time and sensor readings (to NAVD88); this also creates a
          "Time (Minutes)" column.
        • Independently filter the hydrograph stream: keep only rows where
          "Hydrograph (Lagged)" is nonzero and non-null.
        • Independently filter the sensor stream: keep only rows where the
          sensor value is nonzero and non-null.
        • Update processing metrics (based on the sensor column).
        • (Optionally) – if sensor data are entirely missing but hydrograph
          data exist, force hydrograph values to 0.
        • Merge the two streams using an outer join on "Time (Seconds)"
          so that all valid sensor points and all valid hydrograph
          points are retained.
        • Finally, recalculate the time in minutes (if needed), sort by
          time, and update metrics.

        Args:
            river_mile: River mile to process
            year: Year to process
            sensor: Sensor column to process

        Returns:
            Tuple containing processed DataFrame and processing metrics

        Raises:
            ValueError: If no data is loaded for the specified river mile
            ValueError: If no Y_Offset exists for ``river_mile``.
        """
        year_data, metrics = self._extract_year_data(river_mile, year, sensor)

        if len(year_data) == 0:
            return pd.DataFrame(), metrics

        # Convert the sensor values.
        processed = self.convert_to_navd88(year_data, sensor, river_mile, copy=False)

        (
            sensor_mask_arr,
            hydro_mask_arr,
            null_vals,
            zero_vals,
        ) = self._compute_validity_masks(processed, sensor)

        metrics.null_values = null_vals
        metrics.zero_values = zero_vals

        sensor_any = bool(sensor_mask_arr.any())
        hydro_any = False
        if hydro_mask_arr is not None:
            hydro_any = bool(hydro_mask_arr.any())

        keep_any = sensor_any or hydro_any
        has_hydro = "Hydrograph (Lagged)" in processed.columns

        if not keep_any:
            merged = self._create_empty_merged(has_hydro, sensor_any, hydro_any, sensor)
            metrics.valid_rows = 0
            metrics.invalid_rows = metrics.original_rows - len(processed)
            metrics.log_metrics()
            return merged, metrics

        merged = self._apply_sentinels_and_merge(
            processed,
            sensor,
            sensor_mask_arr,
            hydro_mask_arr,
        )

        # Optimization: Check if already sorted (O(N)) before doing O(N log N) sort
        if not merged["Time (Minutes)"].is_monotonic_increasing:
            merged.sort_values("Time (Minutes)", inplace=True)

        metrics.valid_rows = len(merged)
        metrics.invalid_rows = metrics.original_rows - len(processed)
        metrics.log_metrics()

        return merged, metrics

    def load_data(self) -> None:
        """
        Load data from all river mile Excel files present in the data directory.

        Raises:
            FileNotFoundError: If no valid river mile files are found
            Exception: If an error occurs while loading data
            RiverMileLoadError: If any river mile file fails to load (raised after all
                files are attempted)
        """
        try:
            rm_files = self._find_river_mile_files()

            if not rm_files:
                raise FileNotFoundError("No valid river mile files found")

            failures = self._load_river_mile_files(rm_files)
            if failures:
                raise RiverMileLoadError(failures, len(rm_files))
        except Exception as e:
            logger.error(f"Error loading data: {str(e)}")
            raise

    def _load_river_mile_files(self, rm_files: List[Path]) -> Dict[str, str]:
        """Load each river mile file, returning ``{file_name: error}`` for failures."""
        failures: Dict[str, str] = {}
        for file_path in rm_files:
            try:
                self._load_river_mile_file(file_path)
            except Exception as e:
                logger.error(f"Error loading {file_path.name}: {str(e)}")
                failures[file_path.name] = str(e)
        return failures

    def _load_river_mile_file(self, file_path: Path) -> None:
        """Load one river mile file into ``river_mile_data``."""
        rm_data = RiverMileData(file_path)
        rm_data.load_data(max_file_size_bytes=self.config.max_file_size_bytes)
        self.river_mile_data[rm_data.river_mile] = rm_data
        logger.info(f"Loaded data for River Mile {rm_data.river_mile}")

    def _find_river_mile_files(self) -> List[Path]:
        """
        Find all Excel files in the data directory with names starting with 'RM_'.

        Returns:
            List of Paths to river mile Excel files

        Raises:
            FileNotFoundError: If the data directory doesn't exist
        """
        if not self.data_dir.exists():
            raise FileNotFoundError(f"Data directory not found: {self.data_dir}")
        rm_files = list(self.data_dir.glob("RM_*.xlsx"))
        return sorted(rm_files)
