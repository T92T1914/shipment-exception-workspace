# Static analysis gate

The check `Verify installed workflow` has a job named `sast-gate`. It runs two static analysis tools over the Python and TypeScript source and fails when a finding has no statement in [`docs/sast-triage.json`](sast-triage.json) that clears it. Static analysis reads source code without running it. The same job then plants known defects in copies of the source, and the gate has to refuse each one.

`tools/sast_gate.py` is the gate. It uses the Python standard library and the two tools' reports.

## What runs

| Tool | Version in `verify.yml` | Rules |
| --- | --- | --- |
| CodeQL | `github/codeql-action` 4.39.7, pinned by commit. It fetched CodeQL 2.27.7 in the run of December 25, 2026. | The `security-extended` suite for Python and for JavaScript with TypeScript, with server responses counted as untrusted input, from [`tools/codeql-config.yml`](../tools/codeql-config.yml). |
| Semgrep | 1.190.0, installed by the job into a temporary environment | Only the seven project rules in [`tools/semgrep-rules.yml`](../tools/semgrep-rules.yml). No registry rules. |

Semgrep and the planted runs scan `src`, `deploy`, `tools` and `frontend/src`. CodeQL in the job reads the whole checkout for those languages, which includes the tests and the frontend configuration, and a finding there needs a statement too. The gate checks that both tools read every source file in the four folders. The built frontend under `src/shipment_workspace/static` is left out of that check, because its source is `frontend/src`. Both reports are SARIF files, a standard JSON format for analysis results. They stay in the job artifact named `sast` for 14 days. Nothing is sent to GitHub code scanning.

## How a finding meets a statement

A statement names a tool, a rule, a file and a fingerprint of the flagged code. It has a status, a time and a reason.

| What the statement says | Result |
| --- | --- |
| Nothing covers the finding | Refused as untriaged |
| `no_flaw`, with the code path the judgment rests on | Passes |
| `flaw`, with the action to take | Refused until the finding is gone |
| `under_investigation`, dated less than 30 days before the run | Passes until the 30 days run out |
| `under_investigation`, dated 30 days or more before the run, or after it | Refused |
| Two statements cover the same finding | Refused as conflicting |

A comment in the source that silences a scanner clears nothing. The 30 day limit is the same rule the [vulnerability gate](vulnerability-gate.md) uses, set by the maintainer and not taken from a standard.

Exit status 0 means the gate passed and 1 means it refused a finding. Exit status 2 means it could not judge: a report is missing, a tool did not read every source file, a rule the gate relies on did not run, CodeQL reported only on changed lines, or the triage file is invalid. A run that cannot judge never counts as a pass.

The last of those cases happened on a real pull request. On its pull request runs the CodeQL action reports only on changed lines unless told otherwise, and an early run of this job passed on such a partial report. The job now turns that behavior off, and the gate refuses a report that carries its mark.

## What a fingerprint covers

A fingerprint is a hash of the flagged lines, of the innermost Python function around them with its decorators, and of the lines CodeQL names as sources of the value. Moving the function within its file keeps the fingerprint. Changing any of those lines reopens the finding, and so does adding or removing an identical copy.

It does not cover a change anywhere else, such as a caller that passes in a different value or a check removed from an outer function. For TypeScript, and for Python outside a function, only the flagged lines and the sources count. A `no_flaw` statement can therefore outlive the facts it rested on.

## The planted runs

Each run copies the four folders into a new directory, edits the copy, runs the tools on it and judges the result. The `wrong-rule-triage` run uses Semgrep only. A run succeeds only when the gate exits 1 for the planted defect. The job fails if a planted run exits 0 or 2.

| Run | Plant | What has to happen |
| --- | --- | --- |
| `sql-format` | Search text is formatted into the queue query, and a new route formats a request parameter into a query | Semgrep reports the queue query and both queries of the new route, one of them kept in a name and ending in a literal, and CodeQL reports the new route |
| `react-html` | The saved resolution is written to the page with `dangerouslySetInnerHTML` | Semgrep and CodeQL both report it |
| `wrong-rule-triage` | The formatted queue query, with a `no_flaw` statement filed under another rule | The statement does not clear the finding. The same statement under the right rule does. |

`tests/test_sast_gate.py` checks the gate's rules without a network or either scanner.

## What the gate finds today

The first run reported no CodeQL finding and five Semgrep findings, all from the rule for SQL text built from values. A sixth appeared the same day, when the SQL rule was widened to a query kept in a name and ending in a literal. It is the queue query of `queue_browsing.py`. Each was read on December 25, 2026 and marked `no_flaw`. The text put into each query is a constant, a literal table or column list, or a query built from fixed parts, and values from a request are passed as query parameters. The statements in [`sast-triage.json`](sast-triage.json) name each code path. They are one maintainer's judgment and have had no second reviewer.

## What the two tools cannot see

A clean result does not show that the source has no flaw.

1. CodeQL 2.27.7 does not follow this application's own query path. It loses the search text at `request.query_params` and does not recognize a database connection that comes from a FastAPI dependency. When the real queue query was rewritten as formatted text, only Semgrep reported it. This is why the `sql-format` run adds a route CodeQL can follow, which shows that CodeQL ran and not that it covers the existing routes.
2. The Semgrep rules match written patterns. Until December 25, 2026 the SQL rule missed a query kept in a name and ending in a literal, which is how the queue query is written. A shape that no pattern names is still missed, such as a query built in one function and run in another.
3. Neither tool knows who may read or change a record, when a session ends or whether a retry writes twice. The [threat model](../SECURITY.md#threat-model) ties those to tests.
4. No rule here checks the SQL files or the workflow files. Semgrep does not read the tests or the frontend configuration.
5. Dependencies are outside this gate. The [vulnerability gate](vulnerability-gate.md) checks them against published advisories.

Measured studies of other code point the same way. Li and others tested seven free or open source static analysis tools on real Java vulnerabilities and found that 70.9 percent stayed undetected even with all seven combined ([ESEC/FSE 2023](https://doi.org/10.1145/3611643.3616262)). Esposito, Falaschi and Falessi tested tools on a synthetic Java codebase and reported high precision with low recall, meaning most reports were right and many vulnerabilities were never reported ([EASE 2024](https://doi.org/10.1145/3661167.3661199)). Neither study measured the versions, rules or languages used here.

The `sast-gate` job is not a required check on `main`.

## Running it

Run it from a checkout. The source archive does not hold the two scanner settings files under `tools`, so a planted run cannot judge there.

Install CodeQL 2.27.7 and Semgrep 1.190.0 outside the project. A planted run needs a new output folder and the command line tools it uses. On Windows, set `PYTHONUTF8=1` first.

```sh
python tools/sast_gate.py --plant sql-format --codeql-cli <codeql> --semgrep-cli <semgrep> --out <new folder>
```

Exit status 1 is the expected result. To judge reports that already exist, keep Semgrep's JSON report beside its SARIF report under the same name, as the job does with `--json-output`. It holds the list of files read, and without it the gate exits 2.

```sh
python tools/sast_gate.py --codeql <python.sarif> <javascript.sarif> --semgrep <semgrep.sarif> --triage docs/sast-triage.json --out <folder>
```
