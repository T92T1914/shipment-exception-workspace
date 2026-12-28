"""Fail the pull request check on a static analysis finding that nobody has triaged.

CodeQL and Semgrep read the source and write SARIF reports. Every finding is
matched to the statements in docs/sast-triage.json by tool, rule, file and
fingerprint. The gate passes only when every finding has one statement that says
no_flaw, or says under_investigation and is less than INVESTIGATION_DAYS old. A
finding with no statement, a flaw statement, an overdue investigation or two
statements fails the gate. An inline comment that silences a scanner clears
nothing here.

A fingerprint is a hash of the flagged lines, of the innermost Python function
around them with its decorators, and of the lines CodeQL names as sources of the
value. It stays the same when the function moves up or down its file and changes
when any of those lines or their indentation within the function change. Copies that hash alike are
numbered 1/2 and 2/2, so adding or removing a copy reopens the others. A change
anywhere else does not reopen a finding, such as a caller that passes in another
value or a check dropped from an outer function. In TypeScript, and in Python
outside a function, only the flagged lines and the sources count.

Exit status 0 means the gate passed. Exit status 1 means it refused at least one
finding. Exit status 2 means it could not judge, because a report is missing,
a scanner did not read every source file, did not run a rule the gate relies on
or reported only on changed lines, or the triage file is not valid.

With --plant the gate copies the source into the output folder, puts a known
defect into the copy, runs the scanners on it and judges what they report. Then
exit status 1 means the planted defect was refused for lack of a statement,
which is the result the job requires. Exit status 0 means it got through, and 2
still means the gate could not judge.
"""

import argparse
import ast
import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from vulnerability_gate import INVESTIGATION_DAYS, CannotJudge, parse_time

ROOT = Path(__file__).resolve().parents[1]
FOLDERS = ("src", "deploy", "tools", "frontend/src")
SUFFIXES = {"python": (".py",), "javascript": (".ts", ".tsx", ".js", ".jsx", ".cjs", ".mjs")}
# The frontend build writes here. Git ignores it, and its source is frontend/src.
BUILT = "src/shipment_workspace/static"
RULES_FILE = "tools/semgrep-rules.yml"
# The job and the planted runs read the same settings, so a plant also tries them out.
CODEQL_CONFIG = "tools/codeql-config.yml"
# For each language, the rule that catches the plant and one that only the
# security-extended suite holds. A report without both ran some other suite.
CODEQL_RULES = {"python": ("py/sql-injection", "py/log-injection"), "javascript": ("js/xss", "js/log-injection")}

TRIAGE_FORMAT = 1
TOOLS = ("codeql", "semgrep")
# Each status with the field it needs beside the reason.
STATUSES = {"no_flaw": "code_path", "flaw": "action", "under_investigation": None}
FIELDS = ("id", "tool", "rule", "file", "fingerprint", "status", "timestamp", "reason")


@dataclass(frozen=True)
class Finding:
    tool: str
    rule: str
    file: str
    line: int
    column: int
    message: str
    text: str
    function: str = ""
    sources: tuple = ()
    suppressed: bool = False
    fingerprint: str = ""


@dataclass
class Verdict:
    finding: Finding
    outcome: str
    passed: bool
    detail: str
    statement: dict = field(default=None)


# The source tree


def source_files(root, suffixes=None):
    """Return the files in the scanned folders, as paths from the root with forward slashes."""
    found = []
    for folder in FOLDERS:
        if not (root / folder).is_dir():
            raise CannotJudge(f"the source has no folder {folder}")
        for path in (root / folder).rglob("*"):
            name = path.relative_to(root).as_posix()
            if "__pycache__" in path.parts or ".egg-info/" in name or name.startswith(BUILT + "/"):
                continue
            if path.is_file() and (suffixes is None or path.suffix in suffixes):
                found.append(name)
    return sorted(found)


def lines_at(root, file, region):
    """Return the text of the flagged lines without the indentation they share."""
    # Text mode reads both line endings as one, so a Windows checkout gives the same text.
    lines = (root / file).read_text(encoding="utf-8").split("\n")
    first = region.get("startLine")
    last = region.get("endLine", first)
    if not isinstance(first, int) or not isinstance(last, int) or not 1 <= first <= last <= len(lines):
        raise CannotJudge(f"a report names line {first} to {last} of {file}, which has {len(lines)} lines")
    # Indentation inside the block stays. In Python it decides whether a check still guards a line.
    return textwrap.dedent("\n".join(line.rstrip() for line in lines[first - 1:last]))


def function_around(root, file, region):
    """Return the text of the innermost Python function that holds the flagged lines, or nothing."""
    if not file.endswith(".py"):
        return ""
    first, last = region["startLine"], region.get("endLine", region["startLine"])
    around = []
    for node in ast.walk(ast.parse((root / file).read_text(encoding="utf-8"))):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            start = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
            if start <= first and last <= node.end_lineno:
                around.append((start, node.end_lineno))
    if not around:
        return ""
    start, end = max(around)
    return lines_at(root, file, {"startLine": start, "endLine": end})


# Reports


def report_run(path, name, tool):
    """Return the one run of a SARIF report, once it is from the right tool and finished."""
    report = json.loads(Path(path).read_text(encoding="utf-8"))
    runs = report.get("runs")
    if not runs:
        raise CannotJudge(f"{path} holds no run")
    if len(runs) != 1:
        raise CannotJudge(f"{path} holds {len(runs)} runs, and the gate reads one")
    (run,) = runs
    if not run["tool"]["driver"]["name"].startswith(name):
        raise CannotJudge(f"{path} is not a {name} report")
    invocations = run.get("invocations") or [{}]
    if not all(invocation.get("executionSuccessful") is True for invocation in invocations):
        raise CannotJudge(f"{tool} did not finish, says {path}")
    problems = [
        note["message"].get("text", "")[:300]
        for note in notifications(run)
        # SARIF 2.1.0 gives a notification without a level the level warning.
        if note.get("level", "warning") in ("warning", "error")
    ]
    if problems:
        raise CannotJudge(f"{tool} could not read all of the source: " + " | ".join(problems[:5]))
    if not isinstance(run.get("results"), list):
        raise CannotJudge(f"{path} has no list of results, not even an empty one")
    return run


def notifications(run):
    kinds = ("toolExecutionNotifications", "toolConfigurationNotifications")
    return [n for i in run.get("invocations", []) for kind in kinds for n in i.get(kind, [])]


def rules_run(run):
    components = [run["tool"]["driver"], *run["tool"].get("extensions", [])]
    return {rule["id"] for component in components for rule in component.get("rules", [])}


def place(physical, root):
    """Return the file and the region of a location. A place outside the source cannot be judged."""
    uri = unquote(physical["artifactLocation"]["uri"]).replace("\\", "/")
    name = PurePosixPath(uri)
    if ":" in uri or name.is_absolute() or ".." in name.parts or not (root / name).is_file():
        raise CannotJudge(f"a report names {uri}, which is outside the source")
    return name.as_posix(), physical["region"]


def read_results(run, tool, root, rule_name=lambda rule: rule):
    """Read each result once per rule, place and source. A suppressed result is still a finding."""
    findings = {}
    for entry in run["results"]:
        rule = rule_name(entry.get("ruleId") or entry["rule"]["id"])
        if not entry.get("locations"):
            raise CannotJudge(f"a {tool} finding of {rule} names no place in the source")
        file, region = place(entry["locations"][0]["physicalLocation"], root)
        # CodeQL lists each source twice, so a source counts once per place. Two places
        # with the same text stay two sources, or a new one could hide behind an old one.
        sources = {}
        for related in entry.get("relatedLocations", []):
            source_file, source_region = place(related["physicalLocation"], root)
            where = (source_file, json.dumps(source_region, sort_keys=True))
            sources[where] = (source_file, lines_at(root, source_file, source_region))
        found = Finding(tool, rule, file, region["startLine"], region.get("startColumn", 1),
                        entry["message"].get("text", ""), lines_at(root, file, region),
                        function_around(root, file, region), tuple(sorted(sources.values())),
                        bool(entry.get("suppressions")))
        findings[(rule, file, json.dumps(region, sort_keys=True), found.sources)] = found
    return list(findings.values())


def require_coverage(tool, read, root, suffixes):
    missing = sorted(set(source_files(root, suffixes)) - {name.replace("\\", "/") for name in read})
    if missing:
        raise CannotJudge(f"{tool} did not read {len(missing)} source file(s): {', '.join(missing)}")


def codeql_findings(paths, root, languages):
    findings, read, rules = [], set(), set()
    for path in paths:
        run = report_run(path, "CodeQL", "codeql")
        partial = run.get("properties", {}).get("incrementalMode")
        if partial:
            # On a pull request the CodeQL action reports only on the changed lines, unless told not to.
            raise CannotJudge(f"{path} covers only part of the source, its incrementalMode is {partial}")
        rules |= rules_run(run)
        for note in notifications(run):
            if note["descriptor"]["id"].endswith("/successfully-extracted-files"):
                read |= {unquote(l["physicalLocation"]["artifactLocation"]["uri"]) for l in note["locations"]}
        findings += read_results(run, "codeql", root)
    for language in languages:
        for rule in CODEQL_RULES[language]:
            if rule not in rules:
                raise CannotJudge(f"codeql did not run {rule}")
    require_coverage("codeql", read, root, tuple(s for language in languages for s in SUFFIXES[language]))
    return findings


def project_rules(root):
    """Return the rule IDs in the committed Semgrep rules. Each one starts a list entry of its own."""
    rules = re.findall(r"^  - id: (\S+)$", (root / RULES_FILE).read_text(encoding="utf-8"), re.M)
    if not rules:
        raise CannotJudge(f"{RULES_FILE} holds no rule")
    return rules


def semgrep_findings(path, root):
    def bare(rule):
        # Semgrep writes tools.RULE, from the folder the rules file is in. No project rule has a dot in it.
        return rule.rsplit(".", 1)[-1]

    path = Path(path)
    run = report_run(path, "Semgrep", "semgrep")
    names = {bare(rule) for rule in rules_run(run)}
    for rule in project_rules(root):
        if rule not in names:
            raise CannotJudge(f"semgrep did not run {rule}")
    # Its SARIF report does not say which files it read, so the job also keeps its JSON report.
    companion = path.with_suffix(".json")
    if not companion.is_file():
        raise CannotJudge(f"{companion.name} is not beside {path}, and only it lists the files Semgrep read")
    details = json.loads(companion.read_text(encoding="utf-8"))
    if details["errors"]:
        raise CannotJudge(f"semgrep could not read all of the source: {json.dumps(details['errors'])[:1500]}")
    require_coverage("semgrep", details["paths"]["scanned"], root, SUFFIXES["python"] + SUFFIXES["javascript"])
    findings = read_results(run, "semgrep", root, bare)
    kept = set()
    for entry in run["results"]:
        file, region = place(entry["locations"][0]["physicalLocation"], root)
        kept.add((bare(entry["ruleId"]), file, region["startLine"], region.get("startColumn"),
                  region.get("endLine", region["startLine"]), region.get("endColumn")))
    listed = {(bare(r["check_id"]), r["path"].replace("\\", "/"), r["start"]["line"], r["start"]["col"],
               r["end"]["line"], r["end"]["col"]) for r in details["results"]}
    lost = sorted(listed - kept)
    if lost:
        raise CannotJudge(f"{companion.name} lists findings that {path.name} does not: {lost}")
    return findings


def fingerprinted(findings):
    """Give each finding its fingerprint: a hash, its number among the copies that hash alike and their count."""
    def key(finding):
        basis = json.dumps([finding.text, finding.function, finding.sources], ensure_ascii=False)
        return finding.tool, finding.rule, finding.file, hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]

    ordered = sorted(findings, key=lambda f: (f.tool, f.rule, f.file, f.line, f.column, f.sources))
    copies, seen, done = Counter(key(f) for f in ordered), Counter(), []
    for finding in ordered:
        same = key(finding)
        seen[same] += 1
        # Without the count, removing the first copy would move the second one onto its statement.
        done.append(replace(finding, fingerprint=f"{same[-1]}:{seen[same]}/{copies[same]}"))
    return done


# Triage statements


def load_triage(document):
    """Check the fields the gate relies on and return the statements. Any problem means CannotJudge."""
    if document.get("format") != TRIAGE_FORMAT:
        raise CannotJudge(f"the triage file format must be {TRIAGE_FORMAT}")
    statements = document.get("statements")
    if not isinstance(statements, list):
        raise CannotJudge("the triage file has no list of statements")
    problems, seen = [], set()
    for index, statement in enumerate(statements, start=1):
        where = f"statement {index}"
        if not isinstance(statement, dict):
            problems.append(f"{where} is not an object")
            continue
        status = statement.get("status")
        extra = STATUSES.get(status)
        for name in (*FIELDS, *([extra] if extra else [])):
            if not isinstance(statement.get(name), str) or not statement[name].strip():
                problems.append(f"{where} has no {name}")
        if status not in STATUSES:
            problems.append(f"{where} has status {status!r}, not one of {', '.join(STATUSES)}")
        if statement.get("tool") not in TOOLS:
            problems.append(f"{where} has tool {statement.get('tool')!r}, not one of {', '.join(TOOLS)}")
        for name in statement:
            if name not in (*FIELDS, extra):
                problems.append(f"{where} has an unknown field {name}")
        if statement.get("id") in seen:
            problems.append(f"{where} repeats the id {statement['id']}")
        seen.add(statement.get("id"))
        try:
            parse_time(statement.get("timestamp"), where)
        except CannotJudge as error:
            problems.append(str(error))
    if problems:
        raise CannotJudge("\n".join(dict.fromkeys(problems)))
    return statements


def statement_matches(statement, finding):
    return all(statement[name] == getattr(finding, name) for name in ("tool", "rule", "file", "fingerprint"))


def judge(findings, statements, now):
    verdicts = []
    for finding in findings:
        matched = [s for s in statements if statement_matches(s, finding)]
        if not matched:
            verdicts.append(Verdict(finding, "untriaged", False, "no statement covers this finding"))
            continue
        if len(matched) > 1:
            ids = ", ".join(s["id"] for s in matched)
            verdicts.append(Verdict(finding, "conflicting", False, f"{len(matched)} statements cover it: {ids}"))
            continue
        (statement,) = matched
        status = statement["status"]
        if status == "no_flaw":
            verdicts.append(Verdict(finding, status, True, statement["reason"], statement))
        elif status == "flaw":
            verdicts.append(Verdict(finding, status, False, statement["action"], statement))
        else:
            issued = parse_time(statement["timestamp"], statement["id"])
            due = issued + dt.timedelta(days=INVESTIGATION_DAYS)
            if issued > now:
                verdicts.append(Verdict(finding, "investigation_from_the_future", False,
                                        f"the statement is dated {issued.isoformat()}, after this run", statement))
            elif now >= due:
                verdicts.append(Verdict(finding, "investigation_overdue", False,
                                        f"triage was due by {due.date().isoformat()}", statement))
            else:
                verdicts.append(Verdict(finding, status, True, f"triage is due by {due.date().isoformat()}", statement))
    return verdicts


def unused_statements(statements, findings):
    """Statements that cover no finding. They do not fail the gate, and the report lists them."""
    return [s["id"] for s in statements if not any(statement_matches(s, f) for f in findings)]


# Planted defects


@dataclass(frozen=True)
class Edit:
    file: str
    old: str
    new: str


@dataclass(frozen=True)
class Expected:
    """A finding the plant has to cause: the tool, its rule and text from the flagged lines."""
    tool: str
    rule: str
    file: str
    text: str


@dataclass(frozen=True)
class Plant:
    edits: tuple
    expected: tuple
    language: str = None
    wrong_rule: bool = False


QUEUE = "src/shipment_workspace/queue_browsing.py"
SCREEN = "frontend/src/main.tsx"
SQL_RULE = "sql-text-built-from-values"

# Search text formatted into the query of the queue page. The request reaches this
# function as query_params and the connection comes from a FastAPI dependency.
# CodeQL 2.27.7 follows neither, so only Semgrep is expected to report this one.
PAGE_QUERY = Edit(
    QUEUE,
    """    query = EXCEPTION_SELECT + " WHERE " + " AND ".join(where) + ' ORDER BY e.reference COLLATE "C",e.id LIMIT %s'\n""",
    """    query = f"{EXCEPTION_SELECT} WHERE {' AND '.join(where)} AND e.summary ILIKE '%%{q}%%' ORDER BY e.id LIMIT %s"\n""",
)
# The same mistake in a route of its own, with a parameter and a connection that
# CodeQL does follow. Both scanners have to report it.
SEARCH_ROUTE = Edit(
    QUEUE,
    """    return {"items": items, "next_cursor": next_cursor, "page_size": limit}\n""",
    """    return {"items": items, "next_cursor": next_cursor, "page_size": limit}


from fastapi import APIRouter

from .db import connect

router = APIRouter()


@router.get("/api/exceptions/search")
def search(text: str):
    with connect("postgresql://planted.invalid/none") as conn:
        found = conn.execute(f"SELECT id FROM shipment_exceptions WHERE reference='{text}'").fetchall()
        # A query kept in a name and ending in a literal, a shape the Semgrep rule once missed.
        joined = "SELECT id FROM shipment_exceptions WHERE summary='" + text + "'"
        return found + conn.execute(joined).fetchall()
""",
)
# The saved resolution written to the page as HTML.
RESOLUTION = Edit(
    SCREEN,
    """<p className="resolution-text">{current.resolution}</p>""",
    """<p className="resolution-text" dangerouslySetInnerHTML={{ __html: current.resolution ?? '' }} />""",
)
PAGE_FOUND = Expected("semgrep", SQL_RULE, QUEUE, "e.summary ILIKE '%%{q}%%'")
ROUTE_TEXT = "WHERE reference='{text}'"
JOINED_TEXT = "conn.execute(joined)"
HTML_TEXT = "__html: current.resolution"

PLANTS = {
    "sql-format": Plant(
        edits=(PAGE_QUERY, SEARCH_ROUTE),
        expected=(PAGE_FOUND, Expected("semgrep", SQL_RULE, QUEUE, ROUTE_TEXT),
                  Expected("semgrep", SQL_RULE, QUEUE, JOINED_TEXT),
                  Expected("codeql", "py/sql-injection", QUEUE, ROUTE_TEXT)),
        language="python",
    ),
    "react-html": Plant(
        edits=(RESOLUTION,),
        expected=(Expected("semgrep", "react-raw-html", SCREEN, HTML_TEXT),
                  Expected("codeql", "js/xss", SCREEN, HTML_TEXT)),
        language="javascript",
    ),
    # Statements are compared the same way for both tools, so this one needs no CodeQL run.
    "wrong-rule-triage": Plant(edits=(PAGE_QUERY,), expected=(PAGE_FOUND,), wrong_rule=True),
}


def copy_source(root, copy):
    """Copy the scanned folders. The copy must be new, so nothing in it is left from another run."""
    names = source_files(root)
    if copy.exists():
        raise CannotJudge(f"{copy} exists already, and a planted run needs a new output folder")
    for name in names:
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, copy / name)


def apply_plant(plant, copy):
    for edit in plant.edits:
        path = copy / edit.file
        text = path.read_text(encoding="utf-8")
        if text.count(edit.old) != 1:
            raise CannotJudge(f"the plant fits {text.count(edit.old)} places in {edit.file}, not one: {edit.old.strip()}")
        path.write_text(text.replace(edit.old, edit.new), encoding="utf-8")


def is_expected(expected, finding):
    return (finding.tool, finding.rule, finding.file) == (expected.tool, expected.rule, expected.file) \
        and expected.text in finding.text


def misfile(findings, plant, rules, now):
    """Write a no_flaw statement for each planted finding, under another rule and under its own."""
    wrong, right = [], []
    for number, finding in enumerate(f for f in findings if any(is_expected(e, f) for e in plant.expected)):
        for made, rule in ((wrong, next(r for r in sorted(rules) if r != finding.rule)), (right, finding.rule)):
            made.append({"id": f"planted-{number}", "tool": finding.tool, "rule": rule, "file": finding.file,
                         "fingerprint": finding.fingerprint, "status": "no_flaw", "timestamp": now.isoformat(),
                         "reason": "Planted by the gate.", "code_path": "Planted by the gate."})
    return wrong, right


def plant_problems(plant, verdicts):
    """Say how the plant got through. An empty list means every expected finding was refused as untriaged."""
    problems = []
    for expected in plant.expected:
        found = [v for v in verdicts if is_expected(expected, v.finding)]
        if not found:
            problems.append(f"{expected.tool} did not report {expected.rule} in {expected.file} at {expected.text}")
        problems += [f"{expected.tool} reported {expected.rule} in {expected.file}, and the gate said {v.outcome}"
                     for v in found if v.outcome != "untriaged"]
    return problems


# Running the scanners on a planted copy


def call(command, **options):
    completed = subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", timeout=600, **options)
    if completed.returncode != 0:
        raise CannotJudge(f"{Path(command[0]).stem} exited {completed.returncode}: {completed.stderr.strip()[-2000:]}")


def run_semgrep(cli, source, output):
    companion = output.with_suffix(".json")
    for old in (output, companion):
        old.unlink(missing_ok=True)
    call([cli, "scan", "--metrics=off", "--disable-version-check", "--disable-nosem", "--config", RULES_FILE,
          "--sarif-output", output, "--json-output", companion, *FOLDERS],
         cwd=source, env=dict(os.environ, PYTHONUTF8="1"))


def run_codeql(cli, source, language, output, threads):
    output.unlink(missing_ok=True)
    # The database is large and says nothing the report does not, so it is not kept.
    with tempfile.TemporaryDirectory(prefix="sast-gate-", ignore_cleanup_errors=True) as scratch:
        database = Path(scratch) / "database"
        call([cli, "database", "create", database, f"--language={language}", f"--source-root={source}",
              "--build-mode=none", f"--codescanning-config={source / CODEQL_CONFIG}", f"--threads={threads}"])
        # With no query named here, CodeQL runs what the settings file asks for.
        call([cli, "database", "analyze", database, "--format=sarif-latest", f"--output={output}",
              f"--threads={threads}"])


# Report


def describe(verdict):
    finding = verdict.finding
    muted = "  (an inline comment suppresses it, which clears nothing here)" if finding.suppressed else ""
    return (f"{'pass' if verdict.passed else 'FAIL'}  {finding.file}:{finding.line}  {finding.rule}  [{finding.tool}]  "
            f"{verdict.outcome}: {verdict.detail}{muted}\n      fingerprint {finding.fingerprint}")


def gather(args, report):
    """Read the reports, or plant the defect and scan the copy. Return the findings and the statements to judge by."""
    now = parse_time(report["time"], "--now")
    statements = load_triage(json.loads(args.triage.read_text(encoding="utf-8")))
    if not args.plant:
        findings = codeql_findings(args.codeql, args.source, tuple(SUFFIXES))
        return fingerprinted(findings + semgrep_findings(args.semgrep, args.source)), statements

    plant, copy = PLANTS[args.plant], args.out / "planted-source"
    copy_source(args.source, copy)
    apply_plant(plant, copy)
    run_semgrep(args.semgrep_cli, copy.resolve(), args.out.resolve() / "semgrep.sarif")
    findings = semgrep_findings(args.out / "semgrep.sarif", copy)
    if plant.language:
        output = args.out.resolve() / f"{plant.language}.sarif"
        run_codeql(args.codeql_cli, copy.resolve(), plant.language, output, args.threads)
        findings += codeql_findings([output], copy, (plant.language,))
    findings = fingerprinted(findings)
    if plant.wrong_rule:
        wrong, right = misfile(findings, plant, project_rules(copy), now)
        # The same statement under the right rule has to clear the finding. If it did
        # not, the refusal below would say nothing about the rule.
        control = [v for v in judge(findings, statements + right, now)
                   if any(is_expected(e, v.finding) for e in plant.expected)]
        if not all(v.passed for v in control):
            raise CannotJudge("a statement under the right rule does not clear the planted finding either")
        statements = statements + wrong
    return findings, statements


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--codeql", type=Path, nargs="+", metavar="SARIF", help="the CodeQL reports, one per language")
    parser.add_argument("--semgrep", type=Path, metavar="SARIF", help="the Semgrep report, with its JSON report beside it")
    parser.add_argument("--triage", type=Path, default=ROOT / "docs/sast-triage.json")
    parser.add_argument("--out", type=Path, required=True, help="folder for the report, and for the copy of a planted run")
    parser.add_argument("--source", type=Path, default=ROOT, help="the source the reports are about")
    parser.add_argument("--plant", choices=sorted(PLANTS), help="scan a copy that holds this defect instead")
    parser.add_argument("--codeql-cli", default="codeql", help="the CodeQL command line, for a planted run")
    parser.add_argument("--semgrep-cli", default="semgrep", help="the Semgrep command line, for a planted run")
    parser.add_argument("--threads", type=int, default=2, help="threads for CodeQL in a planted run")
    parser.add_argument("--now", help="judge as of this ISO 8601 time instead of the clock")
    args = parser.parse_args(argv)
    if args.plant and (args.codeql or args.semgrep):
        parser.error("a planted run makes its own reports, so it takes neither --codeql nor --semgrep")
    if not args.plant and not (args.codeql and args.semgrep):
        parser.error("give both --codeql and --semgrep, or --plant")

    report = {"time": args.now or dt.datetime.now(dt.timezone.utc).isoformat(), "triage": str(args.triage),
              "plant": args.plant}
    try:
        # A Windows console cannot print every character a reason or a message may hold.
        sys.stdout.reconfigure(errors="backslashreplace")
        args.out.mkdir(parents=True, exist_ok=True)
        try:
            report["exit_status"] = decide(args, report)
        except Exception as error:
            report["cannot_judge"] = f"{type(error).__name__}: {error}"
            raise
        finally:
            (args.out / "gate.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except Exception as error:
        # Python exits 1 on an error nobody caught, and 1 is also how the gate says
        # refused. A failed import still exits 1, so the job reads gate.json as well.
        with contextlib.suppress(Exception):
            print(f"The gate could not judge.\n{type(error).__name__}: {error}")
        return 2
    return report["exit_status"]


def decide(args, report):
    """Judge the findings, print the result, fill in the report and return the exit status."""
    findings, statements = gather(args, report)
    verdicts = judge(findings, statements, parse_time(report["time"], "--now"))
    report["verdicts"] = [
        {"tool": v.finding.tool, "rule": v.finding.rule, "file": v.finding.file, "line": v.finding.line,
         "fingerprint": v.finding.fingerprint, "message": v.finding.message, "text": v.finding.text,
         "suppressed": v.finding.suppressed, "outcome": v.outcome, "passed": v.passed, "detail": v.detail,
         "statement": (v.statement or {}).get("id")}
        for v in verdicts
    ]
    report["unused_statements"] = unused_statements(statements, findings)
    report["gate_passed"] = all(v.passed for v in verdicts)
    print(f"{len(verdicts)} findings against {len(statements)} statements.")
    for verdict in verdicts:
        print(describe(verdict))
    for identifier in report["unused_statements"]:
        print(f"note  {identifier} covers no finding")
    if not args.plant:
        print("The gate passed." if report["gate_passed"] else "The gate refused.")
        return 0 if report["gate_passed"] else 1

    problems = plant_problems(PLANTS[args.plant], verdicts)
    report["plant_refused"] = not problems
    report["plant_problems"] = problems
    print("\n".join(["The planted defect got through.", *problems]) if problems
          else "The gate refused the planted defect.")
    return 0 if problems else 1


if __name__ == "__main__":
    sys.exit(main())
