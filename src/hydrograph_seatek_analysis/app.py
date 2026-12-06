"""Main application module for Seatek and Hydrograph data processing."""

import argparse
import logging
import sys
from pathlib import Path
from typing import Any, Optional

from .core.config import Config
from .core.logger import configure_root_logger
from .data.data_loader import DataLoader
from .data.processor import SeatekDataProcessor
from .utils.security import is_safe_path, sanitize_filename
from .visualization.chart_generator import ChartGenerator


class Application:
    """Main application class for Seatek data processing."""

    def __init__(self, config: Optional[Config] = None):
        """
        Initialize application with optional config.

        Args:
            config: Optional configuration, if not provided, default config will be created
        """
        self.config = config or Config()
        self.logger = logging.getLogger(__name__)
        self._chart_paths: set[Path] = set()

        # Initialize components
        self.data_loader = DataLoader(self.config)
        self.chart_generator = ChartGenerator(self.config)

        # Placeholder for processor (will be initialized after data is loaded)
        self.processor: Optional[SeatekDataProcessor] = None

    def setup(self) -> bool:
        """
        Set up application environment.

        Returns:
            True if successful, False otherwise
        """
        try:
            self.logger.info("⚙️  Setting up application environment")

            # Verify directories exist
            required_dirs = [
                self.config.data_dir,
                self.config.raw_data_dir,
                self.config.processed_dir,
                self.config.output_dir,
            ]

            for directory in required_dirs:
                directory.mkdir(parents=True, exist_ok=True)
                self.logger.debug(f"Verified directory: {directory}")

            return True

        except Exception as e:
            self.logger.error(f"Error setting up application: {e}")
            return False

    def load_data(self) -> bool:
        """
        Load data from files.

        Returns:
            True if successful, False otherwise
        """
        try:
            self.logger.info("📂 Loading data")

            summary_data = self.data_loader.load_summary_data()

            # Initialize processor
            self.processor = SeatekDataProcessor(
                data_dir=self.config.processed_dir,
                summary_data=summary_data,
                config=self.config,
            )

            # Load river mile data
            self.processor.load_data()

            self.logger.info(
                f"✅ Loaded data for {len(self.processor.river_mile_data):,} river miles"
            )
            return True

        except Exception as e:
            self.logger.error(f"❌ Error loading data: {e}")
            return False

    @staticmethod
    def _create_chart_metadata(
        river_mile: float, year: int, sensor: str
    ) -> dict[str, str]:
        """Create metadata for chart accessibility."""
        sensor_num = sensor.split("_")[1] if "_" in sensor else sensor
        return {
            "Title": (
                f"River Mile {river_mile:.1f} - Year {year} " f"Sensor {sensor_num}"
            ),
            "Description": (
                "Chart showing Seatek "
                f"Sensor {sensor_num} data (NAVD88) and "
                "Hydrograph flow (GPM) over time for "
                f"River Mile {river_mile:.1f} in Year {year}."
            ),
            "Author": "Hydrograph vs Seatek Sensors Analysis Project",
        }

    def _save_generated_chart(
        self, chart: Any, rm_data: Any, year: int, sensor: str
    ) -> bool:
        """Helper to safely save a generated chart."""
        safe_year = sanitize_filename(str(year))
        safe_sensor = sanitize_filename(str(sensor))
        safe_rm = sanitize_filename(f"{rm_data.river_mile:.1f}")

        output_path = (
            self.config.output_dir
            / f"RM_{safe_rm}"
            / f"Year_{safe_year}_{safe_sensor}.png"
        )

        # SECURITY: Verify that the generated path remains within the output directory
        if not is_safe_path(self.config.output_dir, output_path):
            self.logger.error(
                f"SECURITY: Attempted path traversal detected. Path outside output directory: {output_path}"
            )
            return False

        resolved_path = output_path.resolve()
        if resolved_path in self._chart_paths:
            self.logger.error(
                "Duplicate chart output path for "
                f"RM={rm_data.river_mile} year={year} sensor={sensor}: {output_path}"
            )
            return False
        self._chart_paths.add(resolved_path)

        # Construct metadata for a11y
        metadata = self._create_chart_metadata(rm_data.river_mile, year, sensor)

        try:
            saved = self.chart_generator.save_chart(
                chart, str(output_path), metadata=metadata
            )
        except Exception:
            self._chart_paths.discard(resolved_path)
            raise
        if not saved:
            # Allow a later retry in the same run after a transient save failure.
            self._chart_paths.discard(resolved_path)
        return saved

    def process_data(self) -> bool:
        """
        Process data and generate visualizations.

        Returns:
            True if successful, False otherwise
        """
        if not self.processor:
            self.logger.error(
                "❌ Processor not initialized.\n"
                "   💡 Call load_data() before process_data()."
            )
            return False

        try:
            self._chart_paths.clear()
            self.logger.info("📊 Processing data and generating visualizations")
            success_count = 0
            error_count = 0

            # Process each river mile, year, and sensor
            for rm_data in self.processor.river_mile_data.values():
                # Optimization: Extract unique years from the pre-grouped dictionary cache
                # and sort them once per river mile rather than repeatedly calling
                # sorted() inside the sensor loop.
                sorted_years = sorted(rm_data.year_data_cache.keys())
                for sensor in rm_data.sensors:
                    for year in sorted_years:
                        try:
                            # Process data
                            processed_data, metrics = self.processor.process_data(
                                rm_data.river_mile, year, sensor
                            )

                            if len(processed_data) == 0:
                                self.logger.warning(
                                    f"⚠️  No data to process for RM {rm_data.river_mile}, "
                                    f"Year {year}, Sensor {sensor}"
                                )
                                continue

                            # Generate chart
                            chart, chart_metrics = self.chart_generator.create_chart(
                                processed_data, rm_data.river_mile, year, sensor
                            )

                            if chart:
                                if self._save_generated_chart(
                                    chart, rm_data, year, sensor
                                ):
                                    success_count += 1
                                else:
                                    error_count += 1
                            else:
                                self.logger.error(
                                    f"❌ Failed to create chart for RM {rm_data.river_mile}, "
                                    f"Year {year}, Sensor {sensor}\n"
                                    f"   💡 Check if the data contains valid numerical values."
                                )
                                error_count += 1

                        except Exception as e:
                            self.logger.error(
                                f"❌ Error processing RM {rm_data.river_mile}, "
                                f"Year {year}, Sensor {sensor}: {str(e)}"
                            )
                            error_count += 1
                            continue

            self.logger.info(
                f"🏁 Processed {success_count:,} charts successfully, {error_count:,} errors"
            )
            return error_count == 0

        except Exception as e:
            self.logger.error(f"❌ Error processing data: {e}")
            return False

    def run(self) -> bool:
        """
        Run the full processing pipeline.

        Returns:
            True if successful, False otherwise
        """
        if not self.setup():
            self.logger.error(
                "❌ Failed to set up application\n"
                "   💡 Check your directory permissions and ensure the drive is not full."
            )
            return False

        if not self.load_data():
            self.logger.error(
                "❌ Failed to load data\n"
                "   💡 Please ensure 'Data_Summary.xlsx' is in data/raw/ and processed RM_*.xlsx files are in data/processed/."
            )
            return False

        if not self.process_data():
            self.logger.warning(
                "⚠️  Errors occurred during data processing\n"
                "   💡 Check the logs above for specific row/column errors or missing data."
            )
            return False

        self.logger.info("✨ Processing completed successfully")
        return True


def _package_version() -> str:
    """Return the installed package version, falling back to a default."""
    try:
        from importlib.metadata import version

        return version("hydrograph-seatek-analysis")
    except Exception:
        return "1.0.0"


def _build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="seatek-processor",
        description="Process Seatek sensor and hydrograph data into visualizations.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {_package_version()}",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default=None,
        help="Base data directory (overrides HYDROGRAPH_BASE_DIR and the current directory)",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    """
    Main entry point for the application.

    Args:
        argv: Optional command-line arguments; defaults to ``sys.argv[1:]``.

    Returns:
        Exit code (0 for success, non-zero for error)
    """
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        # Configure logging
        log_dir = Path("logs")
        log_dir.mkdir(exist_ok=True)
        configure_root_logger(
            level=logging.INFO, log_dir=log_dir, log_filename="sensor_visualization.log"
        )

        logger = logging.getLogger(__name__)
        logger.info("Starting Seatek data processing")

        # Create and run application
        config = Config(base_dir=Path(args.data_dir)) if args.data_dir else Config()
        app = Application(config=config)
        success = app.run()

        if success:
            logger.info("Application completed successfully")
            return 0
        else:
            logger.error("Application completed with errors")
            return 1

    except Exception as e:
        logging.error(f"Fatal error in main execution: {str(e)}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
