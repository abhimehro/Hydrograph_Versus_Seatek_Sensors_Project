# Security model

## Scope

The Python analysis pipeline reads hydrograph and Seatek workbooks and
produces PNG charts. `validate_data.py` can export JSON validation results.
Spreadsheet export belongs to other analysis components in the wider system.

## Assets and trust boundaries

Protect input data integrity, chart accuracy, output directories, and
repository and CI access. Local inputs, upstream packages, and contributor-
controlled GitHub content cross separate trust boundaries.

## Security invariants

Use these requirements when reviewing changes.

- Validate input and output paths with the project's path helpers, retain XML
  parser hardening in `src/hydrograph_seatek_analysis/utils/security.py`, and
  validate workbook structure before analysis.
- Keep chart and validation exports within the selected output directory and
  preserve the integrity of source workbooks.

## GitHub Actions

When reviewing GitHub Actions changes, assume contributors can control pull
request content and any comments or issue text they submit. Authorize the
actor and verify the source revision before a job can access secrets, write
to a repository, or publish a release. Use scoped, step-local credentials
and pin reviewed actions to full commit SHAs. Check existing action
references when reviewing a workflow for compliance with this requirement.
Treat PR and issue content as data when passing it to shells or AI tools.

## Assumptions

The maintainer supplies the local Seatek data. Findings that require a
malicious Seatek input file may be assigned lower priority. This assumption
applies to local data ingestion. Forks, comments, CI inputs, and dependencies
are independently evaluated.

## Security reporting

Report suspected vulnerabilities privately to the maintainer.
