# Secure development evidence map

This page lists the practices of NIST SP 800-218, the Secure Software Development Framework version 1.1, for which this repository holds evidence, and the ones for which it holds none. It is a map from a practice to a file or a check. It is not an attestation, and it does not claim conformance with the framework. One person maintains the repository, so every practice that needs a second party or a separate team is listed as having no evidence.

Practice names are shortened from the framework's titles. Each row names what exists today. A check counts only for the revision it ran against. See the [verification record](VERIFICATION.md) for the revisions.

## Practices with evidence

| Practice | Evidence | What it leaves out |
| --- | --- | --- |
| PO.1 Define security requirements | The [threat model](../SECURITY.md#threat-model) lists 25 threats, the path each one takes and the test or the stated limit that covers it. | It states requirements for this application only. No organization level policy exists. |
| PO.3 Implement supporting toolchains | Every action in the three workflows is pinned to a full commit hash, and the PostgreSQL image is pinned by digest. `requirements-lock.txt` and `frontend/package-lock.json` fix the versions. | The Python lock holds versions and no file hashes. |
| PO.4 Define criteria for software security checks | The [vulnerability gate](vulnerability-gate.md) states which findings pass and which fail. The finish line of each step is a check that can be run. | The 30 day limit on an open investigation is the maintainer's own rule. |
| PS.1 Protect all forms of code from unauthorized access and tampering | A ruleset on `main`, read on December 24, 2026, refuses deletion and force pushes, requires a pull request and requires the `vulnerability-gate` check to pass. | It requires no approving review and no other check. The ruleset is a repository setting, so no file here records it. |
| PS.3 Archive and protect each release | The GitHub release for each version holds the wheel, the lock file and a checksum file. The [install guide](install.md) tells the reader to compare the checksum. | A checksum identifies bytes and not a trustworthy publisher. The release is not signed. |
| PW.1 Design software to meet security requirements | [Design](DESIGN.md) explains the authorization and transaction boundaries. Each threat row ties to a test that runs with its guard removed where a guard exists. | The design has not been reviewed by anyone else. |
| PW.4 Reuse existing, well secured software | Password hashing uses Argon2id through `argon2-cffi`. The `sbom` job builds a CycloneDX document from each lock file, as the [SBOM page](SBOM.md) describes. | A locked version is not a judgment that the package is well secured. |
| PW.5 Create source code by adhering to secure coding practices | Queries are parameterized, and `tests/test_queue.py` and `tests/test_api.py` pass SQL and markup as search and resolution text. `tests/test_stored_credentials.py` checks that no password is stored as plain text. | No coding standard document exists. |
| PW.7 Review and analyze human readable code | The `sast-gate` job runs CodeQL and Semgrep and refuses a finding with no statement in [`sast-triage.json`](sast-triage.json). Planted defects have to be refused. Each finding so far has a written `no_flaw` judgment with its code path. The [gate page](sast-gate.md) gives the limits. | It is automated analysis only. No second reviewer reads the code or the judgments, the two tools miss flaws, and the job is not a required check. |
| PW.8 Test executable code | The pull request check runs the database tests against PostgreSQL 18.1, the concurrent history check and the browser tests in isolated Chromium. | The [limits](LIMITATIONS.md) list what the tests do not reach. |
| PW.9 Configure software to have secure settings by default | The session cookie is HttpOnly and SameSite Strict, and writes require the exact origin and a CSRF token. Both are asserted in `tests/test_api.py`. | Production hardening of a host is outside the repository. |
| RV.1 Identify and confirm vulnerabilities on an ongoing basis | The `vulnerability-gate` job runs pip-audit and npm audit on every pull request and every push to `main`. It also runs with a planted vulnerable pin for each scanner and requires the planted run to fail. | It runs only when a commit is pushed. No scheduled run exists. It sees only advisories that the two databases hold. |
| RV.2 Assess, prioritize and remediate vulnerabilities | [`vex.openvex.json`](vex.openvex.json) is where each finding gets one OpenVEX statement, with a status, a justification and an impact statement. It holds none today, because the locked versions have no advisory. Two statements were written and then removed when a lock move fixed their findings, and the [gate page](vulnerability-gate.md) keeps the record. | A `not_affected` status is the maintainer's judgment with its reason. It is not a proof. |

## Practices with no evidence

| Practice | Why none exists |
| --- | --- |
| PO.2 Implement roles and responsibilities | One maintainer holds every role. |
| PO.5 Implement and maintain secure environments | The repository documents no controls on the development machine. The workflows run on hosted runners that the repository does not configure. |
| PS.2 Provide a mechanism for verifying software release integrity | Releases carry a checksum and no signature or provenance attestation. |
| PW.2 Review the software design | No second reviewer exists. |
| PW.6 Configure the compilation and build processes | No build hardening settings are recorded. |
| RV.3 Analyze vulnerabilities to identify root causes | No process exists. The one finding so far was triaged for reachability and not for how the package came to hold the flaw. |
