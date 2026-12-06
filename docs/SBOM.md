# Software bill of materials

The check `Verify installed workflow` has a job named `sbom`. On every pull request and every push to `main` it builds two CycloneDX 1.6 documents, one from `requirements-lock.txt` and one from `frontend/package-lock.json`, and uploads them as the artifact `sbom` with a text report of what they hold. It needs no database and it changes nothing in the repository.

This page says which of the 17 minimum elements in the [2026 Minimum Elements for a Software Bill of Materials](https://www.ic3.gov/CSA/2026/260729.pdf) the two documents fill, and which they cannot. I read that document on December 3, 2026. It replaces the 2021 NTIA list. The names below are the ones it uses. This page does not claim that the documents conform to it or that anyone has attested to them. It only states what the files contain.

## What builds them

| Document | Tool, pinned in `verify.yml` | Input |
| --- | --- | --- |
| `python.cdx.json` | `cyclonedx-bom` 9.0.2, command `cyclonedx-py requirements` | `requirements-lock.txt` |
| `npm.cdx.json` | `@cyclonedx/cyclonedx-npm` 7.0.1, run with `--package-lock-only` | `frontend/package-lock.json` |

Both tools are installed by the job into a temporary folder. Neither is in `requirements-lock.txt`, `tools/requirements-test.txt` or `frontend/package.json`, so the application and the wheel depend on exactly what they did before.

`tools/sbom_elements.py` reads the two documents and prints, for each element, how many components or documents carry it. It counts presence. It does not judge whether a value is right. `tests/test_sbom_elements.py` checks the counting on a small made up document, including that a bare dependency entry is not counted as a relationship. The report is `elements.txt` in the artifact, and the table below was copied from a local run of the same commands on `main` at `750823a`.

## What each element looks like today

The npm document lists 71 components and the Python document lists 34.

| Element | Python document | npm document |
| --- | --- | --- |
| SBOM Author | not filled | not filled |
| SBOM Author Signature | not filled | not filled |
| SBOM Data Format Name | filled (`CycloneDX`) | filled |
| SBOM Data Format Version | filled (`1.6`) | filled |
| SBOM Generation Context | not filled | not filled |
| SBOM Timestamp | filled | filled |
| SBOM Tool Name | filled | filled |
| SBOM Tool Version | filled | filled |
| SBOM Version | filled (`1`) | filled |
| Component Producer | not filled | not filled |
| Component Dependency Relationship | not filled | filled for all 71 |
| Component Hash Value | not filled | filled for all 71, with a caveat below |
| Component Hash Algorithm | not filled | filled for all 71 (`SHA-512`) |
| Component Identifiers | filled (a Package URL for every component) | filled (a Package URL for every component) |
| Component License | not filled | filled (all 71) |
| Component Name | filled | filled |
| Component Version | filled | filled |

## What the documents cannot fill, and why

1. SBOM Author and SBOM Author Signature. The tools do not write an author, and I do not sign these documents. An author field should name the entity that operates the tool, which here is a workflow run. Naming a person or a project there would be a claim I have not made anywhere else, and a signature needs a key I have not set up.
2. SBOM Generation Context. CycloneDX 1.6 can carry it in the lifecycle field, and neither tool sets it. The documents come from lock files, which is a before build view in the guide's words. Nothing in the files says so, because I did not add it.
3. Component Producer. Neither lock file records who produced a package, so a tool reading only the lock has nothing to copy. The guide asks for an explicit unknown in that case, and the documents do not write one.
4. Python hashes and licenses. `requirements-lock.txt` is a list of pinned names and versions with no hashes and no license data, and `cyclonedx-py requirements` does not look anything up. A hashed Python lock would fill the hash elements, but that changes how the lock is made and read by `deploy/render_build.py`, which is a product change this check does not make.
5. Python dependency relationships. The Python lock is flat. It does not say which package needs which, so the document lists the 34 components with no edges.
6. The caveat on npm hashes. The SHA-512 values come from the integrity field in `package-lock.json`. They are hashes of the tarballs the registry serves, not of an executable artifact I built. The guide defines the element as a hash of an executable component artifact, so I call these hashes of the distribution that the lock pins and not more.
7. The timestamp. The tools write an ISO 8601 style timestamp. The guide asks for RFC 9557, which builds on RFC 3339, and I have not checked every form either tool can emit against it.

## What the SBOM does not cover

It lists the packages named in the two lock files, including the development tools that the frontend lock pins. It does not list the Python or Node interpreters, the PostgreSQL image used in the workflow, the GitHub Actions the workflow runs, the browser that the tests download, or system packages on the runner. It does not describe the built wheel, which imports its Python dependencies and embeds React from the npm lock. The two SBOM tools themselves are pinned by version only. Their own dependencies are not locked, so a rebuild of this job can use different tool internals while producing the same kind of document.

The `sbom` job scans nothing for vulnerabilities. The job `vulnerability-gate` does that, against the same two lock files, and judges each finding against the statements in `docs/vex.openvex.json`, as the [vulnerability gate page](vulnerability-gate.md) describes.
