# Changelog

Released versions are described in the [GitHub releases](https://github.com/T92T1914/shipment-exception-workspace/releases).

## Unreleased

This section covers the accessibility work only.

### Added

- axe scans of the screens at 1280 px and 390 px in light and dark mode, with `@axe-core/playwright` 4.14.1 (MPL 2.0) as a development dependency only. A violation at the `wcag2a` or `wcag2aa` tags fails the pull request check.
- A planted run that removes the name of the retry button and has to fail that gate.
- A keyboard only journey through create, stale save, refresh, retry and resolve.
- A contrast assertion for the resolution note placeholder.
- An [accessibility record](docs/ACCESSIBILITY.md) by ICT Testing Baseline test ID. Its manual tests have not been run.

### Fixed

- Text colors in light mode that fell below the contrast minimum, the resolution note placeholder among them.
- Focus now moves to what an action produced when the control that had it is removed or disabled.
- Success messages land in one polite live region that is already in the page.
