"""Configuration management for Seatek data processing."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Tuple


@dataclass
class NavdConstants:
    """Constants for NAVD88 conversion."""

    offset_a: float = 1.9
    offset_b: float = 0.32
    scale_factor: float = 400 / 30.48


@dataclass
class ChartSettings:
    """Chart configuration settings."""

    dpi: int = 300
    figure_size: Tuple[int, int] = (12, 8)
    font_family: str = "Arial"
    font_size: int = 11


@dataclass
class Config:
    """Configuration settings for the Seatek data processing pipeline."""

    # Override with environment variable if provided
    base_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("HYDROGRAPH_BASE_DIR", Path.cwd()))
    )
    data_dir: Path = field(init=False)
    raw_data_dir: Path = field(init=False)
    processed_dir: Path = field(init=False)
    output_dir: Path = field(init=False)

    summary_file: Path = field(init=False)
    hydro_file: Path = field(init=False)

    navd88_constants: NavdConstants = field(default_factory=NavdConstants)
    chart_settings: ChartSettings = field(default_factory=ChartSettings)

    # SECURITY: Prevent DoS by limiting max file size loaded into memory
    max_file_size_bytes: int = 100 * 1024 * 1024  # 100 MB

    def __post_init__(self) -> None:
        """Initialize derived paths and ensure directories exist."""
        self.data_dir = self.base_dir / "data"
        self.raw_data_dir = self.data_dir / "raw"
        self.processed_dir = self.data_dir / "processed"
        self.output_dir = self.base_dir / "output/charts"

        # Ensure directories exist
        self._ensure_directories()

        # Data file paths
        self.summary_file = self.raw_data_dir / "Data_Summary.xlsx"
        self.hydro_file = self.raw_data_dir / "Hydrograph_Seatek_Data.xlsx"

    def _ensure_directories(self) -> None:
        """Create directories if they don't exist."""
        for directory in [
            self.data_dir,
            self.raw_data_dir,
            self.processed_dir,
            self.output_dir,
        ]:
            directory.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_dict(cls, config_dict: Dict[str, Any]) -> "Config":
        """Create a Config instance from a dictionary."""
        # Extract NavdConstants if present
        navd_dict = config_dict.pop("navd88_constants", {})
        navd_constants = NavdConstants(**navd_dict) if navd_dict else NavdConstants()

        # Extract ChartSettings if present
        chart_dict = config_dict.pop("chart_settings", {})
        chart_settings = ChartSettings(**chart_dict) if chart_dict else ChartSettings()

        # Only an omitted base_dir uses the field default_factory, which reads
        # HYDROGRAPH_BASE_DIR. Supplied empty values keep the previous cwd fallback.
        has_base_dir = "base_dir" in config_dict
        base_dir = config_dict.pop("base_dir", None)
        kwargs: dict[str, Any] = {
            "navd88_constants": navd_constants,
            "chart_settings": chart_settings,
        }
        if base_dir:
            kwargs["base_dir"] = Path(base_dir)
        elif has_base_dir:
            kwargs["base_dir"] = Path.cwd()
        return cls(**kwargs)
