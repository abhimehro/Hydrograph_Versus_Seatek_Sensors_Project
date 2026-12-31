"""Tests for the configuration module."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.hydrograph_seatek_analysis.core.config import (
    ChartSettings,
    Config,
    NavdConstants,
)


def test_config_default_initialization():
    """Test that Config can be initialized with default values."""
    config = Config()

    assert config.base_dir is not None
    assert config.data_dir == config.base_dir / "data"
    assert config.raw_data_dir == config.data_dir / "raw"
    assert config.processed_dir == config.data_dir / "processed"
    assert config.output_dir == config.base_dir / "output/charts"


def test_config_custom_base_dir():
    """Test that Config can be initialized with a custom base directory."""
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        config = Config(base_dir=temp_path)

        assert config.base_dir == temp_path
        assert config.data_dir == temp_path / "data"
        assert config.raw_data_dir == temp_path / "data/raw"
        assert config.processed_dir == temp_path / "data/processed"
        assert config.output_dir == temp_path / "output/charts"


def test_navd_constants():
    """Test that NavdConstants can be initialized with default and custom values."""
    # Default values
    constants = NavdConstants()
    assert constants.offset_a == 1.9
    assert constants.offset_b == 0.32
    assert constants.scale_factor == 400 / 30.48

    # Custom values
    custom_constants = NavdConstants(offset_a=2.0, offset_b=0.4, scale_factor=15.0)
    assert custom_constants.offset_a == 2.0
    assert custom_constants.offset_b == 0.4
    assert custom_constants.scale_factor == 15.0


def test_chart_settings():
    """Test that ChartSettings can be initialized with default and custom values."""
    # Default values
    settings = ChartSettings()
    assert settings.dpi == 300
    assert settings.figure_size == (12, 8)
    assert settings.font_family == "Arial"
    assert settings.font_size == 11

    # Custom values
    custom_settings = ChartSettings(
        dpi=200, figure_size=(10, 6), font_family="Times", font_size=12
    )
    assert custom_settings.dpi == 200
    assert custom_settings.figure_size == (10, 6)
    assert custom_settings.font_family == "Times"
    assert custom_settings.font_size == 12


def test_config_from_dict():
    """Test that Config can be created from a dictionary."""
    config_dict = {
        "base_dir": "/tmp/test",
        "navd88_constants": {"offset_a": 2.0, "offset_b": 0.4, "scale_factor": 15.0},
        "chart_settings": {
            "dpi": 200,
            "figure_size": (10, 6),
            "font_family": "Times",
            "font_size": 12,
        },
    }

    config = Config.from_dict(config_dict)

    assert config.base_dir == Path("/tmp/test")
    assert config.navd88_constants.offset_a == 2.0
    assert config.navd88_constants.offset_b == 0.4
    assert config.navd88_constants.scale_factor == 15.0
    assert config.chart_settings.dpi == 200
    assert config.chart_settings.figure_size == (10, 6)
    assert config.chart_settings.font_family == "Times"
    assert config.chart_settings.font_size == 12


class TestConfigBaseDir(unittest.TestCase):
    """Test base directory resolution for dictionary-built configurations."""

    def test_from_dict_default_base_env(self):
        """An omitted base_dir follows HYDROGRAPH_BASE_DIR."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            with patch.dict(os.environ, {"HYDROGRAPH_BASE_DIR": str(tmp_path)}):
                config = Config.from_dict({})

            self.assertEqual(config.base_dir, tmp_path)
            self.assertEqual(config.processed_dir, tmp_path / "data" / "processed")

    def test_from_dict_explicit_base(self):
        """An explicit base_dir takes precedence over HYDROGRAPH_BASE_DIR."""
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / "env"
            explicit = Path(tmp) / "explicit"
            with patch.dict(os.environ, {"HYDROGRAPH_BASE_DIR": str(env_path)}):
                config = Config.from_dict({"base_dir": str(explicit)})

            self.assertEqual(config.base_dir, explicit)
            self.assertEqual(config.processed_dir, explicit / "data" / "processed")

    def test_from_dict_empty_base_cwd(self):
        """A supplied empty base_dir retains the working-directory fallback."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            env_path = tmp_path / "env"
            cwd = tmp_path / "cwd"
            cwd.mkdir()
            for value in ("", None):
                with self.subTest(value=value):
                    env = {"HYDROGRAPH_BASE_DIR": str(env_path)}
                    with patch.dict(os.environ, env):
                        with patch.object(Path, "cwd", return_value=cwd):
                            config = Config.from_dict({"base_dir": value})
                    self.assertEqual(config.base_dir, cwd)
