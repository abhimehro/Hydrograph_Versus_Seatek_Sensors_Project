#!/usr/bin/env python3
"""
Verify that exported requirements stay aligned with pyproject.toml.

``pyproject.toml`` (Poetry) is the single authoritative dependency definition.
``requirements.txt`` and ``requirements-ci.txt`` are exported mirrors for pip
and CI installs. ``poetry.lock`` and overlapping ``.pre-commit-config.yaml``
hook revs must also agree with the declared ``==`` pins.

Dependabot often bumps a dependency in only one manifest per PR, so pins
drift silently (Lesson 0fy: a poetry-side mypy bump was green while the CI
typecheck job still installed the old mypy from requirements-ci.txt).
Running this check in CI before dependency installation turns that drift
into a visible failure on the PR that introduces it.

Usage:
  python3 scripts/check_requirements_parity.py
  python3 scripts/check_requirements_parity.py --write

Exits 0 when every manifest agrees, 1 with a mismatch report otherwise.
Stdlib only; requires Python 3.11+ for tomllib.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = REPO_ROOT / "pyproject.toml"
REQUIREMENTS_TXT = REPO_ROOT / "requirements.txt"
REQUIREMENTS_CI = REPO_ROOT / "requirements-ci.txt"
POETRY_LOCK = REPO_ROOT / "poetry.lock"
PRE_COMMIT_CONFIG = REPO_ROOT / ".pre-commit-config.yaml"

_PIN_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*==\s*([^\s;#]+)")

_CLI_DESCRIPTION = (
    "Verify that exported requirements stay aligned with pyproject.toml."
)

_FIX_HINT = (
    "Fix by editing pyproject.toml (authoritative); if an overlapping tool "
    "pin also appears in .pre-commit-config.yaml, update that hook's rev; "
    "then run `poetry lock` and "
    "`python3 scripts/check_requirements_parity.py --write` so "
    "requirements*.txt, poetry.lock, and pre-commit revs match."
)

_RUNTIME_HEADER = (
    "# Generated from pyproject.toml [tool.poetry.dependencies].\n"
    "# Authoritative pins live in pyproject.toml. Do not edit by hand.\n"
    "# Sync: python3 scripts/check_requirements_parity.py --write\n"
)

_CI_HEADER = (
    "# Generated from pyproject.toml [tool.poetry.group.dev.dependencies].\n"
    "# Authoritative pins live in pyproject.toml. Do not edit by hand.\n"
    "# Sync: python3 scripts/check_requirements_parity.py --write\n"
    "-r requirements.txt\n"
    "\n"
)

# Optional per-package notes preserved above exported pin lines.
_PIN_NOTES: dict[str, tuple[str, ...]] = {
    "pillow": (
        "# Explicit floor for matplotlib transitive Pillow; see pyproject.toml.",
    ),
}

# Poetry section key for [tool.poetry.group.dev.dependencies].
_GROUP_DEV = "group.dev"


def normalize_name(name: str) -> str:
    """PEP 503 normalization so ``foo_bar`` and ``foo-bar`` compare equal."""
    return re.sub(r"[-_.]+", "-", name).lower()


def normalize_text(text: str) -> str:
    """Normalize file text for stable export comparisons."""
    lines = [line.rstrip() for line in text.splitlines()]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


def pyproject_pins(path: Path) -> dict[str, dict[str, str]]:
    """
    Return {section: {normalized_name: version}} for ``==`` pins only.

    Sections are ``main`` plus one key per dependency group. Non-``==``
    specs (e.g. ``python = "^3.12"``) are skipped: they declare no exact
    pin for requirements files to mirror. Insertion order follows
    ``pyproject.toml``.
    """
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    poetry = data.get("tool", {}).get("poetry", {})
    sections: dict[str, dict[str, str]] = {}

    def collect(target: dict[str, str], deps: dict[str, object]) -> None:
        for name, spec in deps.items():
            if normalize_name(name) == "python":
                continue
            if isinstance(spec, str) and spec.startswith("=="):
                target[normalize_name(name)] = spec[2:]

    collect(sections.setdefault("main", {}), poetry.get("dependencies", {}))
    for group_name, group in poetry.get("group", {}).items():
        collect(
            sections.setdefault(f"group.{group_name}", {}),
            group.get("dependencies", {}),
        )
    return sections


def requirements_pins(path: Path) -> dict[str, str]:
    """Return {normalized_name: version} for ``name==version`` lines."""
    # Comments, blank lines, options (``-r`` includes, ``-e``, index flags)
    # and non-``==`` lines are ignored.
    pins: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = _PIN_RE.match(line)
        if match:
            pins[normalize_name(match.group(1))] = match.group(2)
    return pins


def lock_pins(path: Path) -> dict[str, str]:
    """Return {normalized_name: version} for every locked package."""
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return {
        normalize_name(pkg["name"]): pkg["version"]
        for pkg in data.get("package", [])
    }


def pre_commit_revs(path: Path) -> dict[str, str]:
    """Return {tool_name: rev} for hook repos in .pre-commit-config.yaml."""
    # Each ``- repo: <url>`` block carries one ``rev:`` line. The tool name
    # is the URL's last path segment with a ``mirrors-`` prefix stripped
    # (``pre-commit/mirrors-mypy`` -> ``mypy``). Revs may be optionally
    # quoted and are returned without a leading ``v`` so ``v2.4.0``
    # compares equal to ``==2.4.0``.
    revs: dict[str, str] = {}
    current_repo: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        repo_match = re.match(r"\s*-\s*repo:\s*(\S+)", line)
        if repo_match:
            current_repo = repo_match.group(1)
            continue
        rev_match = re.match(r"""\s*rev:\s*(['"]?)([^'"\s]+)\1""", line)
        if rev_match and current_repo is not None:
            tool = current_repo.rstrip("/").rsplit("/", 1)[-1]
            tool = tool.removeprefix("mirrors-")
            revs[normalize_name(tool)] = rev_match.group(2).removeprefix("v")
            current_repo = None
    return revs


def _render_requirements(header: str, pins: dict[str, str]) -> str:
    """Render a requirements export from a header and ordered pin map."""
    lines = [header.rstrip("\n"), ""]
    for name, version in pins.items():
        lines.extend(_PIN_NOTES.get(name, ()))
        lines.append(f"{name}=={version}")
    return normalize_text("\n".join(lines) + "\n")


def render_requirements_txt(pins: dict[str, str]) -> str:
    """Render the canonical ``requirements.txt`` export from main pins."""
    return _render_requirements(_RUNTIME_HEADER, pins)


def render_requirements_ci(pins: dict[str, str]) -> str:
    """Render the canonical ``requirements-ci.txt`` export from dev pins."""
    return _render_requirements(_CI_HEADER, pins)


def write_exports(sections: dict[str, dict[str, str]]) -> None:
    """Rewrite exported requirements files from pyproject sections."""
    REQUIREMENTS_TXT.write_text(
        render_requirements_txt(sections.get("main", {})), encoding="utf-8"
    )
    REQUIREMENTS_CI.write_text(
        render_requirements_ci(sections.get(_GROUP_DEV, {})), encoding="utf-8"
    )


def export_problems(sections: dict[str, dict[str, str]]) -> list[str]:
    """Report when committed exports diverge from pyproject-derived content."""
    problems: list[str] = []
    expected_runtime = render_requirements_txt(sections.get("main", {}))
    expected_ci = render_requirements_ci(sections.get(_GROUP_DEV, {}))
    actual_runtime = normalize_text(REQUIREMENTS_TXT.read_text(encoding="utf-8"))
    actual_ci = normalize_text(REQUIREMENTS_CI.read_text(encoding="utf-8"))
    if actual_runtime != expected_runtime:
        problems.append(
            "requirements.txt does not match the export from "
            "pyproject.toml [tool.poetry.dependencies]"
        )
    if actual_ci != expected_ci:
        problems.append(
            "requirements-ci.txt does not match the export from "
            "pyproject.toml [tool.poetry.group.dev.dependencies]"
        )
    return problems


def diff_pins(
    left_label: str,
    left: dict[str, str],
    right_label: str,
    right: dict[str, str],
) -> list[str]:
    """Report asymmetric or mismatched pins between two manifests."""
    problems: list[str] = []
    for name in sorted(set(left) | set(right)):
        if name not in left:
            problems.append(f"{name}: only in {right_label} ({right[name]})")
        elif name not in right:
            problems.append(f"{name}: only in {left_label} ({left[name]})")
        elif left[name] != right[name]:
            problems.append(
                f"{name}: {left_label} has {left[name]}, "
                f"{right_label} has {right[name]}"
            )
    return problems


def diff_pre_commit(declared: dict[str, str]) -> list[str]:
    """Report pyproject pins whose .pre-commit-config.yaml rev disagrees."""
    hook_revs = pre_commit_revs(PRE_COMMIT_CONFIG)
    problems: list[str] = []
    for tool in sorted(set(hook_revs) & set(declared)):
        if hook_revs[tool] != declared[tool]:
            problems.append(
                f"{tool}: pyproject.toml has {declared[tool]}, "
                f".pre-commit-config.yaml has {hook_revs[tool]}"
            )
    return problems


def requirements_problems(sections: dict[str, dict[str, str]]) -> list[str]:
    """Report drift between pyproject sections and requirements files."""
    problems = diff_pins(
        "pyproject.toml [tool.poetry.dependencies]",
        sections.get("main", {}),
        "requirements.txt",
        requirements_pins(REQUIREMENTS_TXT),
    )
    problems += diff_pins(
        "pyproject.toml [tool.poetry.group.dev.dependencies]",
        sections.get(_GROUP_DEV, {}),
        "requirements-ci.txt",
        requirements_pins(REQUIREMENTS_CI),
    )
    return problems


def lock_problems(declared: dict[str, str]) -> list[str]:
    """Report drift between pyproject pins and poetry.lock."""
    locked = lock_pins(POETRY_LOCK)
    # Lockfile holds transitive-only packages; compare only declared names.
    locked_declared = {n: v for n, v in locked.items() if n in declared}
    return diff_pins("pyproject.toml", declared, "poetry.lock", locked_declared)


def collect_problems() -> tuple[list[str], int]:
    """Gather all drift reports plus the count of pins checked."""
    sections = pyproject_pins(PYPROJECT)
    declared = {name: ver for pins in sections.values() for name, ver in pins.items()}
    ci_pins = requirements_pins(REQUIREMENTS_CI)
    runtime_pins = requirements_pins(REQUIREMENTS_TXT)
    problems = (
        requirements_problems(sections)
        + export_problems(sections)
        + lock_problems(declared)
        + diff_pre_commit(declared)
    )
    return problems, len(declared) + len(ci_pins) + len(runtime_pins)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """Parse CLI arguments for check or export-write mode."""
    parser = argparse.ArgumentParser(description=_CLI_DESCRIPTION)
    parser.add_argument(
        "--write",
        action="store_true",
        help=(
            "Rewrite requirements.txt and requirements-ci.txt from "
            "pyproject.toml, then re-check lock/pre-commit parity."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run export write or all parity checks and print a mismatch report."""
    args = _parse_args(argv)
    if args.write:
        write_exports(pyproject_pins(PYPROJECT))
        print(
            "Wrote requirements.txt and requirements-ci.txt from pyproject.toml."
        )

    problems, checked = collect_problems()
    if problems:
        lines = "\n".join(f"  - {problem}" for problem in problems)
        print(f"Dependency pin drift detected:\n{lines}\n{_FIX_HINT}", file=sys.stderr)
        return 1
    print(
        f"Pin parity OK: {checked} pins aligned; "
        "exported requirements match pyproject.toml."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
