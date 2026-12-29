# Hydrograph vs Seatek Sensors Analysis Project

[![CodeScene general](https://codescene.io/images/analyzed-by-codescene-badge.svg)](https://codescene.io/projects/80824)
[![Python Version](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Changelog Status](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/actions/workflows/changelog.yml/badge.svg)](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/actions/workflows/changelog.yml)

[![CodeScene Average Code Health](https://codescene.io/projects/80824/status-badges/average-code-health)](https://codescene.io/projects/80824)
[![CodeScene Hotspot Code Health](https://codescene.io/projects/80824/status-badges/hotspot-code-health)](https://codescene.io/projects/80824)
[![CodeScene System Mastery](https://codescene.io/projects/80824/status-badges/system-mastery)](https://codescene.io/projects/80824)
[![CodeScene Missed Goals](https://codescene.io/projects/80824/status-badges/missed-goals)](https://codescene.io/projects/80824)
![CodeRabbit Pull Request Reviews](https://img.shields.io/coderabbit/prs/github/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project?utm_source=oss&utm_medium=github&utm_campaign=abhimehro%2FHydrograph_Versus_Seatek_Sensors_Project&labelColor=171717&color=FF570A&link=https%3A%2F%2Fcoderabbit.ai&label=CodeRabbit+Reviews)

[![Quality gate](https://sonarcloud.io/api/project_badges/quality_gate?project=abhimehro_Hydrograph_Versus_Seatek_Sensors_Project)](https://sonarcloud.io/summary/new_code?id=abhimehro_Hydrograph_Versus_Seatek_Sensors_Project)

## Table of Contents

- [Introduction](#introduction)
- [Project Overview](#project-overview)
- [Project Structure](#project-structure)
- [Key Features](#key-features)
- [Technology Stack](#technology-stack)
- [Getting Started](#getting-started)
- [Example Visualizations](#example-visualizations)
- [Documentation](#documentation)
- [Contributing](#contributing)
- [Changelog](#changelog)
- [License](#license)
- [Contact](#contact)
- [Acknowledgments](#acknowledgments)

# Seatek Sensor Data Processor

## Introduction

This project processes and visualizes Seatek sensor data alongside hydrograph
measurements, providing insights into river bed dynamics and water flow
patterns. The system converts raw Seatek readings to NAVD88 elevations and
generates professional-grade visualizations for analysis.

## Project Overview

The Hydrograph vs Seatek Sensors Analysis Project combines environmental
monitoring data to understand the relationship between water flow (hydrograph)
and river bed elevation (Seatek sensors). This tool is essential for:

- Monitoring river bed changes over time
- Analyzing water flow patterns
- Understanding sediment transport dynamics
- Supporting environmental research decisions

## Project Structure

```
Hydrograph_Versus_Seatek_Sensors_Project/
├── src/
│   └── hydrograph_seatek_analysis/      # Main package
│       ├── core/                        # Core functionality
│       │   ├── config.py                # Configuration settings
│       │   └── logger.py                # Logging utilities
│       ├── data/                        # Data processing
│       │   ├── data_loader.py           # Data loading utilities
│       │   ├── processor.py             # Data processing logic
│       │   └── validator.py             # Data validation utilities
│       └── visualization/               # Visualization utilities
│           └── chart_generator.py       # Chart generation
├── data/
│   ├── raw/                             # Raw input data files
│   └── processed/                       # Processed data files
├── output/
│   └── charts/                          # Generated visualizations
├── logs/                                # Processing logs
├── docs/                                # Documentation
├── tests/                               # Test files
├── seatek_processor.py                  # Main script
├── validate_data.py                     # Data validation script
├── pyproject.toml                       # Authoritative Poetry dependency pins
├── requirements.txt                     # Exported runtime pins (from pyproject)
├── requirements-ci.txt                  # Exported CI/dev pins (from pyproject)
└── README.md                            # Project documentation
```

## Key Features

- **NAVD88 Conversion**: Accurate conversion of Seatek readings to NAVD88
  elevations
- **Time Series Analysis**: Proper handling of temporal data with
  minute-resolution
- **Dual-axis Visualization**: Professional plots combining Seatek and
  Hydrograph data
- **Data Validation**: Comprehensive error checking and data quality assurance
- **Automated Processing**: Batch processing of multiple sensors and time
  periods
- **Detailed Logging**: Comprehensive logging system for tracking processing
  steps
- **Modular Architecture**: Well-organized code with proper separation of
  concerns

## Technology Stack

- **Python 3.12+**: Core programming language
- **pandas & numpy**: Data processing and analysis
- **matplotlib & seaborn**: Data visualization
- **openpyxl**: Excel file handling
- **colorlog**: Enhanced logging with color support
- **Poetry**: Dependency management and lock file

## Getting Started

### Prerequisites

Direct package dependencies are pinned to exact versions in `pyproject.toml`
(Python itself remains a `^3.12` constraint). That file is the single
authoritative dependency definition. `requirements.txt` and
`requirements-ci.txt` are generated exports for pip/CI; keep them in sync with
`python3 scripts/check_requirements_parity.py --write`. `poetry.lock` provides
a fully resolved environment. CI runs the parity check before installs.

### Installation

1. Clone the repository

   ```bash
   git clone https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project.git
   cd Hydrograph_Versus_Seatek_Sensors_Project
   ```

2. Create and activate a virtual environment:

   **Windows (PowerShell or Command Prompt):**

   ```powershell
   py -3.12 -m venv venv
   venv\Scripts\activate
   ```

   **macOS/Linux:**

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

3. Install the project:

   ```bash
   # Option 1: Install using Poetry (reproducible, uses poetry.lock)
   poetry install

   # Option 2: Install in development mode
   pip install -e .

   # Option 3: Install using requirements.txt
   pip install -r requirements.txt
   ```

### Usage

1. Place your data files in the appropriate directories:
   - **Raw Data**: `data/raw/Data_Summary.xlsx`
     `data/raw/Hydrograph_Seatek_Data.xlsx`
     - Each `data/processed/RM_*.xlsx` river mile with readings to convert must
       have a row here with numeric `River_Mile` and `Y_Offset`; converting its
       readings fails without a valid offset.

   - **Processed Data**: `data/processed/RM_*.xlsx`
     Every `RM_*.xlsx` file must load. If any file fails, the processor logs
     each failure and exits non-zero without generating charts.

2. Run the processing script:

   ```bash
   # Option 1: Run directly (set MPLBACKEND=Agg in headless environments)
   python3 seatek_processor.py

   # Option 2: If installed as package
   seatek-processor
   ```

3. Validate data files:

   ```bash
   # Option 1: Run directly
   python3 validate_data.py

   # Option 2: Run with JSON output
   python3 validate_data.py --json

   # Option 3: Save validation results to file
   python3 validate_data.py --output validation_results.json

   # Option 4: If installed as package
   validate-data
   ```

4. Find generated visualizations in the `output/charts` directory.

Excel inputs under `data/raw/` and `data/processed/` are gitignored. Unit tests
mock those files. For a local end-to-end run without writing into the repo, set
`HYDROGRAPH_BASE_DIR` to a scratch directory that contains the same
`data/raw/` + `data/processed/` layout, for example:

```bash
MPLBACKEND=Agg HYDROGRAPH_BASE_DIR=/tmp/hydro_demo python3 seatek_processor.py
```

## Example Visualizations

The visualization shows:

- Seatek sensor readings (NAVD88) on the left y-axis
- Hydrograph measurements (GPM) on the right y-axis
- Time series in minutes on the x-axis
- Clear correlation between water flow and bed elevation changes

### Sensor 1 Hydrograph Versus Seatek Analysis Visualization

![Chart showing Seatek Sensor 1 data (NAVD88) and Hydrograph flow (GPM) over time for River Mile 54.0 in Year 1](https://github.com/user-attachments/assets/de2307b3-68f3-44b3-8b63-2e2bcc8253cf)

### Sensor 2 Hydrograph Versus Seatek Analysis Visualization

![Chart showing Seatek Sensor 1 data (NAVD88) and Hydrograph flow (GPM) over time for River Mile 54.0 in Year 2](https://github.com/user-attachments/assets/c351c096-9db8-4c70-94be-dfd9e1f5dc96)

For more of the above visualizations, check the respective directories in the
`output/charts/RM_54.0` folder.

## Documentation

- [Installation Guide](docs/technical/installation.md)
- [Data Format Specification](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/visualization/data_format.md)
- [API Reference](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/visualization/API_Documentation.md)

## Contributing

Contributions are welcome! Please read our
[Contributing Guide](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/CONTRIBUTING.md)
and
[Code of Conduct](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/CODE_OF_CONDUCT.md).

If CodeScene fails on a PR during review/salvage sessions, post:

```bash
/cs-agent skill:fix-code-health-degradations
```

Then continue salvage verification after that run finishes.

## Changelog

CHANGELOG.md is auto-updated via GitHub Actions.

## License

This project is licensed under the MIT License - see the
[License](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/LICENSE.md)
file for details.

## Contact

- **Author**: Abhi Mehrotra
- **Email**: AbhiMhrtr@pm.me
- **Project Link**:
  [GitHub Repository](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project)

## Acknowledgments

- LSU Center for River Studies
- Louisiana State University
- The Louisiana Freshwater Sponge Project
- Baton Rouge Community College
