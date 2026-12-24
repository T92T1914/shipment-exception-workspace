# Accessibility record

This is a record of accessibility checks on the synthetic demonstration application. It is not a VPAT, an Accessibility Conformance Report or a conformance claim. It does not say that the application meets Section 508 or any version of WCAG.

The rows follow the [ICT Testing Baseline for Web](https://ictbaseline.access-board.gov/allwebbaselines.html), version 3.1 of April 1, 2024 (read December 23, 2026), which tests the Revised 508 Standards through WCAG 2.0 levels A and AA. It has 62 tests. Criteria added in WCAG 2.1 and 2.2 are outside it.

## How to read the table

The automated column holds `pass` only where a named check covers part of that test. It is not a pass of the whole baseline test, and the table under [What the automated checks cover](#what-the-automated-checks-cover) says which part. Every other automated entry is `not tested`. The manual column is `not tested` until the maintainer runs that test.

## Runs

| Run | Method | Date | Revision | Browser | Screen reader |
| --- | --- | --- | --- | --- | --- |
| S | axe scans with `@axe-core/playwright` 4.14.1 and the placeholder ratio | December 23, 2026 | `1195b8f` | Chrome 159.0.8154.113, headless | none |
| K | keyboard only journey at 1280 px and 390 px | December 23, 2026 | `1195b8f` | Chrome 159.0.8154.113, headless | none |
| M | manual | not run | not run | not run | not run |

Both automated runs used the built wheel installed into a fresh consumer on Windows. The pull request check `Verify installed workflow` runs the same tests on each change and keeps the scan results as the `axe-results` artifact.

The scans cover login, the loading queue, the queue, the new exception form, record detail, the stale edit warning, the interrupted response warning and resolved history, each at 1280 px and 390 px in light and dark mode. A violation at the `wcag2a` or `wcag2aa` tags fails the check. Results at `wcag21a`, `wcag21aa` and `wcag22aa` are reported apart. A planted run removes the name of the retry button and has to fail the same gate, which shows the gate can fail.

The keyboard journey reads what the page exposes to assistive technology. It does not show what a screen reader says.

## Tests

| Baseline test | Name | Automated | Run | Manual (run M) |
| --- | --- | --- | --- | --- |
| `1.A-KeyboardAccess` | Keyboard Access | pass | K | not tested |
| `1.B-NoKeyboardTrap` | No Keyboard Trap | not tested |  | not tested |
| `2.A-FocusVisible` | Focus Visible | pass | K | not tested |
| `2.B-FocusOrder` | Focus Order | pass | K | not tested |
| `2.C-OnFocus` | On Focus | not tested |  | not tested |
| `3.A-NonInterference` | Non-Interference | not tested |  | not tested |
| `4.A-BypassBlocks` | Bypass Blocks | pass | S | not tested |
| `4.B-ConsistentNavigation` | Consistent Navigation | not tested |  | not tested |
| `4.C-ConsistentIdentification` | Consistent Identification | not tested |  | not tested |
| `5.A-ControlName` | Control Name | pass | S | not tested |
| `5.B-ControlRole` | Control Role | not tested |  | not tested |
| `5.C-ControlState` | Control State | not tested |  | not tested |
| `5.D-ControlValue` | Control Value | not tested |  | not tested |
| `6.A-MeaningfulImage` | Images with a non-empty text alternative | not tested |  | not tested |
| `6.B-DecorativeImage` | Images with an empty text alternative | not tested |  | not tested |
| `6.C-Captcha` | Captchas | not tested |  | not tested |
| `6.D-ImageText` | Images of Text | not tested |  | not tested |
| `7.A-Color` | Use of Color | not tested |  | not tested |
| `7.B-SensoryCharacteristics` | Sensory Characteristics | not tested |  | not tested |
| `7.C-AudibleCues` | Audible Cues | not tested |  | not tested |
| `8.A-ContrastMinimum` | Contrast (minimum) | pass | S | not tested |
| `9.A-Flashes` | Three Flashes or Below Threshold | not tested |  | not tested |
| `10.A-FormName` | Form Names | pass | S | not tested |
| `10.B-FormDescriptiveLabel` | Form Labels Descriptive | not tested |  | not tested |
| `10.C-OnInput` | On Input | not tested |  | not tested |
| `10.D-ErrorIdentification` | Error Identification | not tested |  | not tested |
| `10.E-FormHasLabel` | Form has a Visible Label | not tested |  | not tested |
| `10.F-ErrorSuggestion` | Error Suggestion | not tested |  | not tested |
| `10.G-ErrorPrevention` | Error Prevention (Legal, Financial, Data) | not tested |  | not tested |
| `11.A-PageTitled` | Page Titled | pass | S | not tested |
| `12.A-DataTableRole` | Data Table Roles | not tested |  | not tested |
| `12.B-DataTableHeaderAssociation` | Data Table Header Association | not tested |  | not tested |
| `12.C-LayoutTable` | Layout Tables | not tested |  | not tested |
| `13.A-HeadingDescriptive` | Descriptive Headings | not tested |  | not tested |
| `13.B-VisHeadingProg` | Visual Headings Programmatic | not tested |  | not tested |
| `13.C-ProgHeadingVisual` | Programmatic Headings Visual | not tested |  | not tested |
| `13.D-List` | Visually Apparent Lists | not tested |  | not tested |
| `14.A-LinkPurpose` | Link Purpose (In Context) | pass | S | not tested |
| `15.A-LanguagePage` | Language of Page | pass | S | not tested |
| `15.B-LanguagePart` | Language of Parts | not tested |  | not tested |
| `16.A-AudioOnlyTranscript` | Audio-only (Prerecorded) | not tested |  | not tested |
| `16.B-VideoOnlyAlt` | Video-only (Prerecorded) | not tested |  | not tested |
| `16.C-AudioMediaAlternative` | Audio Media Alternative (Prerecorded) | not tested |  | not tested |
| `16.D-VideoMediaAlternative` | Video Media Alternative (Prerecorded) | not tested |  | not tested |
| `17.A-MediaPlayerCCADControls` | Media Player Controls | not tested |  | not tested |
| `17.B-MediaPlayerCCLevel` | Media Player Caption Control Level | not tested |  | not tested |
| `17.C-MediaPlayerADLevel` | Media Player Audio Description Control Level | not tested |  | not tested |
| `17.D-CaptionsPrerecorded` | Captions (Prerecorded) | not tested |  | not tested |
| `17.E-ADPrerecorded` | Audio Description (Prerecorded) | not tested |  | not tested |
| `17.F-CaptionsLive` | Captions (Live) | not tested |  | not tested |
| `17.G-SyncMediaAlternative` | Sync Media Alternative (Prerecorded) | not tested |  | not tested |
| `18.B-CSSPositionedContent` | CSS Positioned Content | not tested |  | not tested |
| `19.A-FrameTitle` | Frames | not tested |  | not tested |
| `19.B-iFrameName` | iFrames | not tested |  | not tested |
| `20.A-ConformingAltVersion` | Conforming Alternate Version | not tested |  | not tested |
| `21.A-TimingAdjustable` | Timing Adjustable | not tested |  | not tested |
| `21.B-MovingInfo` | Moving Information | not tested |  | not tested |
| `21.C-AutoUpdate` | Auto-updating information | not tested |  | not tested |
| `21.D-AudioControl` | Audio Control | not tested |  | not tested |
| `22.A-ResizeText` | Resize Text | not tested |  | not tested |
| `23.A-MultipleWays` | Related Web Pages | not tested |  | not tested |
| `24.A-Parsing` | Parsing | not tested |  | not tested |

## What the automated checks cover

| Baseline test | Check | Part it covers |
| --- | --- | --- |
| `1.A-KeyboardAccess` | keyboard journey | sign in, create, stale save, refresh, retry and resolve work by keyboard |
| `2.A-FocusVisible` | keyboard journey | each control the journey tabs to draws an outline, as do the workspace title after sign in and the record title after create. The color and contrast of the outline are not measured |
| `2.B-FocusOrder` | keyboard journey | every Tab stop on the journey, and where focus lands after each action |
| `4.A-BypassBlocks` | `bypass` | each screen offers a way past repeated blocks |
| `5.A-ControlName` | `button-name`, `label`, `select-name`, `link-name` | controls have a programmatic name, not whether the name is right |
| `8.A-ContrastMinimum` | `color-contrast` | text against its background, and the placeholder ratio on the detail screen |
| `10.A-FormName` | `label`, `select-name` | form fields have a programmatic name |
| `11.A-PageTitled` | `document-title` | the page has a title, not whether it describes the page |
| `14.A-LinkPurpose` | `link-name` | links have a name, not whether it states the purpose |
| `15.A-LanguagePage` | `html-has-lang`, `html-lang-valid` | the page declares a valid language |

## Manual check

The manual pass takes about two hours. Build the application from the revision under test and run it locally with the seeded accounts, using the steps in [install](install.md) with that wheel. Write the date, revision, browser and screen reader into run M, then replace each manual `not tested` with `pass` or `fail`. Where the application has no content a test applies to, the baseline records it as `DNA` (does not apply). A failure also needs the screen and what happened.

1. Keyboard, about 30 minutes. Use every control without a pointer, including sign out, search, the status filter, queue and history paging and record selection. Covers baselines 1, 2 and 4.
2. Screen reader, about 40 minutes. Walk the eight screens listed above. Covers baselines 5, 10, 13 and 14, and the two questions below.
3. Sight and zoom, about 30 minutes. Set text to 200 percent, then check use of color, contrast, visible labels, headings, error text, the page title and the page language. Covers baselines 7, 8, 10, 11, 13, 15 and 22.
4. The rest, about 20 minutes. Record baselines 3, 6, 9, 12, 16 to 21, 23 and 24, several of which cover content the application may not contain.

The screen reader questions are these.

1. After a saved assignment, is "Assignment saved." read once?
2. Focus then moves to the record title. Does that cut the message short?
