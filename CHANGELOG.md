# Changelog

Released versions are described in the [GitHub releases](https://github.com/T92T1914/shipment-exception-workspace/releases).

## 0.11.0, December 28, 2026

The application code and the locked dependencies are the same as in 0.10.0, so the screens behave as before. The database stays at schema version 4.

### Added

- A test that the documents offering the current release name the version in `pyproject.toml`.
- A [gate](docs/sast-gate.md) on the findings of CodeQL (`github/codeql-action` 4.39.7) and Semgrep 1.190.0. It refuses a finding that has no statement in `docs/sast-triage.json`, and three planted runs have to be refused. The five findings it started with are each marked `no_flaw` with their code path. The rule for SQL text now also reports a query kept in a name and ending in a literal, which added a sixth statement for the queue query.
- The source archive holds the two scanner settings files that a planted run needs.

### Changed

- The deployment helper installs the released 0.10.0 wheel. The hosted demo was upgraded separately on December 25, 2026.

## 0.10.0, December 24, 2026

The database stays at schema version 4, so a workspace at that version needs no migration. The hosted demo reported 0.9.1 on November 11, 2026, and this version does not update it.

### Added

- axe scans of the screens at 1280 px and 390 px in light and dark mode, with `@axe-core/playwright` 4.14.1 (MPL 2.0) as a development dependency only. A violation at the `wcag2a` or `wcag2aa` tags fails the pull request check.
- A planted run that removes the name of the retry button and has to fail that gate.
- A keyboard only journey through create, stale save, refresh, retry and resolve.
- A contrast assertion for the resolution note placeholder.
- An [accessibility record](docs/ACCESSIBILITY.md) by ICT Testing Baseline test ID. Its manual tests have not been run.
- A [software bill of materials](docs/SBOM.md) built from both lock files in the pull request check.
- A [vulnerability gate](docs/vulnerability-gate.md) on the locked versions, with planted runs that it has to refuse.
- A [map of SSDF practices](docs/ssdf-evidence.md) to the evidence this repository holds, which claims no attestation.
- A [threat model](SECURITY.md#threat-model) whose rows name a test or a stated limit.
- Tests of write route isolation and of retry and reference races, a reference model of the workflow and a check of concurrent histories against it.
- Two recordings of the automated browser tests in the README.

### Changed

- `opentelemetry-api` moved from 1.45.1 to 1.45.2 and `vite` to 8.3.7.
- The workflow figure was redrawn, and the project explainer page has new colors and plainer words.
- The license names Trinidy Farris as the copyright holder.

### Fixed

- Text colors in light mode that fell below the contrast minimum, the resolution note placeholder among them.
- Focus now moves to what an action produced when the control that had it is removed or disabled.
- Success messages land in one polite live region that is already in the page.
