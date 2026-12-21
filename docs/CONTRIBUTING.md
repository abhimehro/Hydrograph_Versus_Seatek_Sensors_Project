# Contributing to Hydrograph_Versus_Seatek_Sensors_Project

Thank you for your interest in contributing to the
Hydrograph_Versus_Seatek_Sensors_Project! This guide will walk you through the
contribution process.

## Quick Setup

1. **Fork and Clone**:
   - Fork the repository on GitHub.
   - Clone your fork locally:
     ```bash
     git clone https://github.com/<your-username>/Hydrograph_Versus_Seatek_Sensors_Project.git
     cd Hydrograph_Versus_Seatek_Sensors_Project
     ```
2. **Create a New Branch**:
   - Use a meaningful branch name:
     ```bash
     git checkout -b <feature-or-bugfix-branch>
     ```
3. **Make Your Changes**:
   - Commit with clear, descriptive messages.
   - Follow preconfigured code style and guidelines (see below).
4. **Push and Submit**:
   - Push to your fork:
     ```bash
     git push origin <feature-or-bugfix-branch>
     ```
   - Open a pull request against the main repository.

## Code Guidelines

- **Style**: Adhere to
  [PEP 8 guidelines](https://www.python.org/dev/peps/pep-0008/). Use tools like
  `flake8` or formatters such as `black`.
- **Testing**: Add unit tests for any added/changed functionality. Validate your
  changes before submitting:
  ```bash
  python3 -m pytest tests/
  ```
- **Dependencies**: Edit pins only in `pyproject.toml` (authoritative). If an
  overlapping tool pin also appears in `.pre-commit-config.yaml` (for example
  `mypy` / `black` / `flake8`), update that hook's `rev` to match. Then
  regenerate the lockfile and exported requirements, and confirm CI parity:
  ```bash
  poetry lock
  python3 scripts/check_requirements_parity.py --write
  python3 scripts/check_requirements_parity.py
  ```
- **Documentation**: Update `README.md` and add relevant docstrings and comments
  for any new or updated features.
- **Naming**: Use meaningful variable, function, and branch names. Make your
  commits easy to understand.

## Pull Request Process

1. Review your code for adherence to the coding style.
2. Ensure all tests pass and add updated documentation if necessary.
3. Bump version numbers where applicable (e.g., `README.md` version examples).
4. Submit your pull request; maintainers will review and provide feedback.

## Reporting Issues

- Use GitHub's issue tracker for bug reports and feature suggestions.
- Include detailed steps to reproduce bugs and provide examples or error logs
  where relevant.

## Code of Conduct

This project follows the
[Contributor Code of Conduct](https://github.com/abhimehro/Hydrograph_Versus_Seatek_Sensors_Project/blob/main/docs/CODE_OF_CONDUCT.md).
By contributing, you agree to its terms.

🎉 Thank you for helping improve Hydrograph_Versus_Seatek_Sensors_Project!
