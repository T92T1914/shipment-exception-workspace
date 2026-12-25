"""The static analysis gate judges CodeQL and Semgrep findings against triage statements.

These tests need no network, no database and no scanner. The scanners themselves
run only in the pull request check. These tests feed the gate reports in the
shapes CodeQL 2.27.7 and Semgrep 1.190.0 write, and check each rule that decides
whether a finding passes. The last tests run main() on a small source tree with
the scanners replaced, to show that a run which cannot judge is never a pass and
never counts as a refused plant.
"""

import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sast_gate as gate

NOW = dt.datetime(2026, 12, 25, 12, 0, tzinfo=dt.timezone.utc)
ISSUED = "2026-12-25T06:00:00Z"
QUEUE = "src/shipment_workspace/queue_browsing.py"
SCREEN = "frontend/src/main.tsx"
SQL_RULE = "sql-text-built-from-values"
RULE_IDS = (SQL_RULE, "react-raw-html", "python-shell-command")
# The source archive of a release holds the tests and not the workflows or the triage file.
needs_checkout = pytest.mark.skipif(not (ROOT / ".github").is_dir(), reason="a source archive holds no workflow")


# Reports in the shapes the two scanners write


def location(file, first, last=None):
    region = {"startLine": first, "startColumn": 1, "endColumn": 9}
    if last:
        region["endLine"] = last
    return {"physicalLocation": {"artifactLocation": {"uri": file, "uriBaseId": "%SRCROOT%"}, "region": region}}


def result(rule, file, first, last=None, **extra):
    return {"ruleId": rule, "message": {"text": f"{rule} here"}, "locations": [location(file, first, last)], **extra}


# Written out here, so a rule the gate stops asking for is missed by these tests.
CODEQL_RULES = ["py/sql-injection", "py/log-injection", "js/xss", "js/log-injection"]


def codeql_sarif(files, results=(), rules=CODEQL_RULES, successful=True, notes=(), properties=()):
    """CodeQL names the files it read as notifications and keeps its rules in the driver or in extensions."""
    read = [{"descriptor": {"id": "py/diagnostics/successfully-extracted-files"}, "level": "none",
             "message": {"text": ""}, "locations": [location(file, 1)]} for file in files]
    return {"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "CodeQL", "semanticVersion": "2.27.7"},
                 "extensions": [{"name": "codeql/queries", "rules": [{"id": rule} for rule in rules]}]},
        "invocations": [{"executionSuccessful": successful, "toolExecutionNotifications": [*read, *notes]}],
        "results": list(results), "properties": {"semmle.formatSpecifier": "sarif-latest", **dict(properties)},
    }]}


def semgrep_sarif(results=(), rules=RULE_IDS, successful=True):
    return {"version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "Semgrep OSS", "semanticVersion": "1.190.0",
                            "rules": [{"id": f"tools.{rule}"} for rule in rules]}},
        "invocations": [{"executionSuccessful": successful, "toolExecutionNotifications": []}],
        "results": [dict(each, ruleId=f"tools.{each['ruleId']}") for each in results],
    }]}


def write_json(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")
    return path


@pytest.fixture
def tree(tmp_path):
    """A small source tree with the real queue module, the real screen and three project rules."""
    root = tmp_path / "source"
    for file in (QUEUE, SCREEN):
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / file, root / file)
    (root / "deploy").mkdir()
    (root / "deploy/build.py").write_text("print('build')\n", encoding="utf-8")
    (root / "tools").mkdir()
    (root / "tools/report.py").write_text(
        "def rows(conn, table):\n    return conn.execute(f'SELECT * FROM {table}')\n", encoding="utf-8")
    (root / "tools/semgrep-rules.yml").write_text(
        "rules:\n" + "".join(f"  - id: {rule}\n    languages: [python]\n" for rule in RULE_IDS), encoding="utf-8")
    built = root / "src/shipment_workspace/static/assets"
    built.mkdir(parents=True)
    (built / "index.js").write_text("built()\n", encoding="utf-8")
    (tmp_path / "outside.py").write_text("print('not part of the source')\n", encoding="utf-8")
    return root


PYTHON_FILES = [QUEUE, "deploy/build.py", "tools/report.py"]
ALL_FILES = [*PYTHON_FILES, SCREEN]


class Reports:
    """The report files of one scan, written where the gate reads them."""

    def __init__(self, folder):
        self.codeql = folder / "codeql.sarif"
        self.semgrep = folder / "semgrep.sarif"

    def write_codeql(self, **options):
        write_json(self.codeql, codeql_sarif(options.pop("files", ALL_FILES), **options))

    def write_semgrep(self, results=(), scanned=ALL_FILES, errors=(), **options):
        write_json(self.semgrep, semgrep_sarif(results, **options))
        listed = [{"check_id": f"tools.{each['ruleId']}", "path": place["artifactLocation"]["uri"],
                   "start": {"line": place["region"]["startLine"], "col": place["region"]["startColumn"]},
                   "end": {"line": place["region"].get("endLine", place["region"]["startLine"]),
                           "col": place["region"]["endColumn"]}}
                  for each in results for place in [each["locations"][0]["physicalLocation"]]]
        write_json(self.semgrep.with_suffix(".json"),
                   {"errors": list(errors), "paths": {"scanned": list(scanned)}, "results": listed})


@pytest.fixture
def reports(tmp_path):
    made = Reports(tmp_path / "reports")
    made.write_codeql()
    made.write_semgrep([result(SQL_RULE, "tools/report.py", 2)])
    return made


def semgrep_findings(reports, tree):
    return gate.fingerprinted(gate.semgrep_findings(reports.semgrep, tree))


def codeql_findings(reports, tree, languages=("python", "javascript")):
    return gate.fingerprinted(gate.codeql_findings([reports.codeql], tree, languages))


def statement(finding, status="no_flaw", ident="one", **extra):
    body = {"id": ident, "tool": finding.tool, "rule": finding.rule, "file": finding.file,
            "fingerprint": finding.fingerprint, "status": status, "timestamp": ISSUED, "reason": "The value is fixed."}
    if status == "no_flaw":
        body["code_path"] = "tools/report.py rows, called with a table name from a tuple in the same file"
    if status == "flaw":
        body["action"] = "Pass the value as a parameter."
    body.update(extra)
    return body


def document(*statements, **extra):
    return {"format": gate.TRIAGE_FORMAT, "statements": list(statements), **extra}


def judge_one(finding, *statements, now=NOW):
    (verdict,) = gate.judge([finding], gate.load_triage(document(*statements)), now)
    return verdict


@pytest.fixture
def finding(reports, tree):
    (found,) = semgrep_findings(reports, tree)
    return found


# Reading the reports


def test_findings_carry_the_rule_the_file_and_the_flagged_text(reports, tree):
    reports.write_codeql(results=[result("py/sql-injection", "tools/report.py", 2)])
    (from_codeql,) = codeql_findings(reports, tree)
    (from_semgrep,) = semgrep_findings(reports, tree)
    assert (from_codeql.tool, from_codeql.rule) == ("codeql", "py/sql-injection")
    # Semgrep puts the folder of the rules file in front of the rule. The statement names the rule alone.
    assert (from_semgrep.tool, from_semgrep.rule) == ("semgrep", SQL_RULE)
    for found in (from_codeql, from_semgrep):
        assert (found.file, found.line) == ("tools/report.py", 2)
        assert found.text == "return conn.execute(f'SELECT * FROM {table}')"


def test_a_windows_path_in_a_report_names_the_same_file(reports, tree):
    reports.write_semgrep([result(SQL_RULE, "tools\\report.py", 2)], scanned=[f.replace("/", "\\") for f in ALL_FILES])
    (found,) = semgrep_findings(reports, tree)
    assert found.file == "tools/report.py"


def test_an_inline_suppression_does_not_hide_a_finding(reports, tree):
    quiet = result(SQL_RULE, "tools/report.py", 2, suppressions=[{"kind": "inSource"}])
    reports.write_semgrep([quiet])
    (found,) = semgrep_findings(reports, tree)
    assert found.suppressed
    assert judge_one(found).outcome == "untriaged"


def test_a_result_reported_twice_at_one_place_is_one_finding(reports, tree):
    same = result(SQL_RULE, "tools/report.py", 2)
    reports.write_semgrep([same, same])
    assert len(semgrep_findings(reports, tree)) == 1


@pytest.mark.parametrize(
    "options, message",
    [
        ({"successful": False}, "did not finish"),
        ({"files": [*PYTHON_FILES]}, "did not read 1 source file.*main.tsx"),
        ({"files": [SCREEN, QUEUE, "tools/report.py"]}, "did not read 1 source file.*deploy/build.py"),
        *[({"rules": [r for r in CODEQL_RULES if r != left_out]}, f"did not run {left_out}") for left_out in CODEQL_RULES],
        # The action writes this on a pull request, where it reports only on the changed lines by default.
        ({"properties": {"incrementalMode": "diff-informed"}}, "only part of the source.*diff-informed"),
        ({"properties": {"incrementalMode": "diff-informed,overlay"}}, "only part of the source"),
        ({"results": [{"ruleId": "py/sql-injection", "message": {"text": "nowhere"}}]}, "names no place"),
        ({"results": [result("py/sql-injection", "tools/report.py", 99)]}, "line 99"),
        ({"results": [result("py/sql-injection", "../outside.py", 1)]}, "outside the source"),
        ({"results": [result("py/sql-injection", "file:///C:/elsewhere/x.py", 1)]}, "outside the source"),
        ({"notes": [{"descriptor": {"id": "js/diagnostics/extraction-errors"}, "level": "error",
                     "message": {"text": "Could not parse"}, "locations": [location(SCREEN, 1)]}]},
         "could not read all of the source"),
        # CodeQL gave a file it could not parse this note, with no level, and still listed the file as read.
        # SARIF 2.1.0 gives a notification without a level the level warning.
        ({"notes": [{"descriptor": {"id": "py/diagnostics/syntax-error"}, "message": {"text": "A parse error occurred"},
                     "locations": [location(QUEUE, 1)]}]}, "could not read all of the source"),
    ],
)
def test_a_codeql_report_the_gate_cannot_rely_on(reports, tree, options, message):
    reports.write_codeql(**options)
    with pytest.raises(gate.CannotJudge, match=message):
        codeql_findings(reports, tree)


@pytest.mark.parametrize(
    "options, message",
    [
        ({"successful": False}, "did not finish"),
        ({"scanned": PYTHON_FILES}, "did not read 1 source file.*main.tsx"),
        ({"rules": (SQL_RULE, "react-raw-html")}, "did not run python-shell-command"),
        ({"errors": [{"level": "warn", "type": "PartialParsing", "message": "Syntax error at tools/report.py"}]},
         "could not read all of the source"),
    ],
)
def test_a_semgrep_report_the_gate_cannot_rely_on(reports, tree, options, message):
    reports.write_semgrep(**options)
    with pytest.raises(gate.CannotJudge, match=message):
        semgrep_findings(reports, tree)


@pytest.mark.parametrize("change, message", [
    (lambda run: run.pop("results"), "no list of results"),
    (lambda run: run["results"].clear(), "lists findings that semgrep.sarif does not"),
    # Another finding on the same line does not stand in for the lost one.
    *[(lambda run, moved=moved: run["results"][0]["locations"][0]["physicalLocation"]["region"].update(moved),
       "lists findings that semgrep.sarif does not") for moved in ({"startColumn": 5}, {"endColumn": 12})],
    (lambda run: run["invocations"][0].update(toolConfigurationNotifications=[
        {"descriptor": {"id": "config"}, "level": "error", "message": {"text": "a rule was skipped"}}]),
     "a rule was skipped"),
])
def test_a_semgrep_report_that_lost_its_findings(reports, tree, change, message):
    body = json.loads(reports.semgrep.read_text(encoding="utf-8"))
    change(body["runs"][0])
    write_json(reports.semgrep, body)
    with pytest.raises(gate.CannotJudge, match=message):
        semgrep_findings(reports, tree)


def test_semgrep_must_leave_the_list_of_files_it_read(reports, tree):
    reports.semgrep.with_suffix(".json").unlink()
    with pytest.raises(gate.CannotJudge, match="semgrep.json"):
        semgrep_findings(reports, tree)


def test_a_report_from_the_wrong_tool_or_with_no_run_is_not_read(reports, tree):
    with pytest.raises(gate.CannotJudge, match="not a CodeQL report"):
        gate.codeql_findings([reports.semgrep], tree, ("python",))
    write_json(reports.semgrep, {"version": "2.1.0", "runs": []})
    with pytest.raises(gate.CannotJudge, match="holds no run"):
        semgrep_findings(reports, tree)


def test_built_output_is_not_source(tree):
    assert gate.source_files(tree, (".js",)) == []
    assert set(gate.source_files(tree, (".py", ".tsx"))) == set(ALL_FILES)


# Fingerprints


def rewrite(tree, body):
    (tree / "tools/report.py").write_text(body, encoding="utf-8")


def test_a_fingerprint_survives_a_move_but_not_a_new_text(reports, tree, finding):
    rewrite(tree, "import os\n\nclass Store:\n    def rows(conn, table):\n"
                  "        return conn.execute(f'SELECT * FROM {table}')\n")
    reports.write_semgrep([result(SQL_RULE, "tools/report.py", 5)])
    (moved,) = semgrep_findings(reports, tree)
    assert moved.line != finding.line and moved.fingerprint == finding.fingerprint
    rewrite(tree, "def rows(conn, table):\n    return conn.execute(f'SELECT id FROM {table}')\n")
    reports.write_semgrep([result(SQL_RULE, "tools/report.py", 2)])
    (edited,) = semgrep_findings(reports, tree)
    assert edited.fingerprint != finding.fingerprint


def test_a_fingerprint_covers_every_flagged_line(reports, tree):
    def scan(second_line):
        rewrite(tree, f"def rows(conn, table):\n    return conn.execute(f'SELECT * FROM {{table}}' +\n        {second_line})\n")
        reports.write_semgrep([result(SQL_RULE, "tools/report.py", 2, 3)])
        (found,) = semgrep_findings(reports, tree)
        return found.fingerprint

    assert scan("' ORDER BY id'") != scan("order")


def test_a_fingerprint_covers_the_function_around_the_finding_and_no_more(reports, tree):
    def scan(before, inside):
        rewrite(tree, f"{before}\ndef outer(conn):\n    x = 1\n    def rows():\n        table = {inside}\n"
                      "        conn.execute(f'{table}')\n    return rows\n")
        reports.write_semgrep([result(SQL_RULE, "tools/report.py", 6)])
        (found,) = semgrep_findings(reports, tree)
        assert found.text == "conn.execute(f'{table}')"
        assert found.function.startswith("def rows():\n    table =")
        return found.fingerprint

    assert scan("a = 1", "'users'") == scan("a = 2", "'users'")
    assert scan("a = 1", "'users'") != scan("a = 1", "input()")


@pytest.mark.parametrize("before, after", [
    # The same words, and the check no longer guards the query.
    ("def rows(conn, table):\n    if table in KNOWN:\n        log()\n        conn.execute(f'{table}')\n",
     "def rows(conn, table):\n    if table in KNOWN:\n        log()\n    conn.execute(f'{table}')\n"),
    # The same words, and the check is now part of the comment.
    ("def rows(conn, table):\n    # known tables only\n    table = known(table)\n    conn.execute(f'{table}')\n",
     "def rows(conn, table):\n    # known tables only table = known(table)\n\n    conn.execute(f'{table}')\n"),
    ("@route(guard=signed_in)\n\ndef rows(conn, table):\n    conn.execute(f'{table}')\n",
     "@route(guard=None)\n\ndef rows(conn, table):\n    conn.execute(f'{table}')\n"),
])
def test_a_removed_check_in_the_same_function_reopens_the_finding(reports, tree, before, after):
    def scan(body):
        rewrite(tree, body)
        reports.write_semgrep([result(SQL_RULE, "tools/report.py", 4)])
        (found,) = semgrep_findings(reports, tree)
        assert found.text == "conn.execute(f'{table}')"
        return found.fingerprint

    assert scan(before) != scan(after)


def copies(*names):
    """Module level lines that read the same, each after a line that names it."""
    return "".join(f"table = {name}\nconn.execute(f'SELECT * FROM {{table}}')\n" for name in names)


def test_adding_or_removing_a_copy_of_a_triaged_line_reopens_it(reports, tree):
    def scan(*names):
        rewrite(tree, copies(*names))
        reports.write_semgrep([result(SQL_RULE, "tools/report.py", 2 * (i + 1)) for i in reversed(range(len(names)))])
        return semgrep_findings(reports, tree)

    (alone,) = scan("'users'")
    pair = scan("'users'", "input()")
    assert [f.line for f in pair] == [2, 4]
    assert len({alone.fingerprint, *(f.fingerprint for f in pair)}) == 3
    # The safe copy goes and the flaw stays. It must not move onto the statement of the safe one.
    judged = gate.load_triage(document(statement(alone, ident="alone"), statement(pair[0], ident="safe"),
                                       statement(pair[1], "flaw", ident="unsafe")))
    assert [v.outcome for v in gate.judge(pair, judged, NOW)] == ["no_flaw", "flaw"]
    without_alone = [s for s in judged if s["id"] != "alone"]
    assert [v.outcome for v in gate.judge(scan("input()"), without_alone, NOW)] == ["untriaged"]


def test_a_new_source_for_a_triaged_sink_is_a_new_finding(reports, tree):
    def scan(*sources):
        related = [dict(location("tools/report.py", line), id=1) for line in sources]
        reports.write_codeql(results=[result("py/sql-injection", "tools/report.py", 2, relatedLocations=related)])
        (found,) = codeql_findings(reports, tree)
        return found.fingerprint

    rewrite(tree, "def rows(conn, table):\n    return conn.execute(f'{table}')\n# a list\n# a request\n# a request\n")
    assert scan(3) == scan(3, 3)
    # Lines 4 and 5 read the same. A second source is still one more source.
    assert len({scan(), scan(3), scan(4), scan(3, 4), scan(4, 5)}) == 5


def test_the_fingerprint_does_not_hold_the_rule(reports, tree, finding):
    # Otherwise a statement for the wrong rule would miss for two reasons, and the
    # run that plants one could not show that the rule is compared.
    reports.write_semgrep([result("python-shell-command", "tools/report.py", 2)])
    (other,) = semgrep_findings(reports, tree)
    assert other.fingerprint == finding.fingerprint


# The triage file


@needs_checkout
def test_the_committed_triage_file_is_valid_and_names_files_that_exist():
    committed = gate.load_triage(json.loads((ROOT / "docs/sast-triage.json").read_text(encoding="utf-8")))
    for each in committed:
        assert (ROOT / each["file"]).is_file(), each["id"]


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda d: d.update(format=2), "format"),
        (lambda d: d.update(statements={}), "list of statements"),
        (lambda d: d["statements"].append("one"), "is not an object"),
        (lambda d: d["statements"].append(dict(d["statements"][0])), "repeats the id"),
        (lambda d: d["statements"][0].pop("id"), "has no id"),
        (lambda d: d["statements"][0].update(tool="eslint"), "tool 'eslint'"),
        (lambda d: d["statements"][0].pop("rule"), "has no rule"),
        (lambda d: d["statements"][0].update(file=" "), "has no file"),
        (lambda d: d["statements"][0].update(fingerprint=7), "has no fingerprint"),
        (lambda d: d["statements"][0].update(status="fine"), "status 'fine'"),
        (lambda d: d["statements"][0].pop("reason"), "has no reason"),
        (lambda d: d["statements"][0].pop("code_path"), "has no code_path"),
        (lambda d: d["statements"][0].update(status="flaw"), "has no action"),
        (lambda d: d["statements"][0].pop("timestamp"), "has no timestamp"),
        (lambda d: d["statements"][0].update(timestamp="2026-12-25T06:00:00"), "without a time zone"),
        (lambda d: d["statements"][0].update(expires="never"), "unknown field expires"),
    ],
)
def test_an_invalid_triage_file_leaves_the_gate_unable_to_judge(finding, change, message):
    broken = document(statement(finding))
    change(broken)
    with pytest.raises(gate.CannotJudge, match=message):
        gate.load_triage(broken)


# Judging


def test_only_a_statement_for_the_same_tool_rule_file_and_fingerprint_covers_a_finding(finding):
    assert judge_one(finding, statement(finding)).passed
    for wrong in ({"tool": "codeql"}, {"rule": "react-raw-html"}, {"file": QUEUE}, {"fingerprint": "0" * 16 + ":1/1"}):
        verdict = judge_one(finding, statement(finding, **wrong))
        assert (verdict.outcome, verdict.passed) == ("untriaged", False), wrong


def test_a_flaw_is_refused_until_the_code_changes(finding):
    verdict = judge_one(finding, statement(finding, "flaw"))
    assert (verdict.outcome, verdict.passed) == ("flaw", False)


def test_an_investigation_follows_the_thirty_day_rule_of_the_vulnerability_gate(finding):
    import vulnerability_gate

    assert gate.INVESTIGATION_DAYS is vulnerability_gate.INVESTIGATION_DAYS
    open_one = statement(finding, "under_investigation")
    issued = dt.datetime(2026, 12, 25, 6, 0, tzinfo=dt.timezone.utc)
    due = issued + dt.timedelta(days=30)
    assert judge_one(finding, open_one, now=due - dt.timedelta(seconds=1)).passed
    overdue = judge_one(finding, open_one, now=due)
    assert (overdue.outcome, overdue.passed) == ("investigation_overdue", False)
    early = judge_one(finding, open_one, now=issued - dt.timedelta(seconds=1))
    assert (early.outcome, early.passed) == ("investigation_from_the_future", False)


def test_two_statements_for_one_finding_conflict(finding):
    verdict = judge_one(finding, statement(finding), statement(finding, "under_investigation", ident="two"))
    assert (verdict.outcome, verdict.passed) == ("conflicting", False)


def test_a_statement_that_covers_no_finding_is_listed(finding):
    statements = gate.load_triage(document(statement(finding), statement(finding, ident="old", file=QUEUE)))
    assert gate.unused_statements(statements, [finding]) == ["old"]


# The plants


@pytest.mark.parametrize("name", sorted(gate.PLANTS))
def test_each_plant_changes_the_copy_and_leaves_the_real_source_alone(tmp_path, name):
    before = {file: (ROOT / file).read_bytes() for file in (QUEUE, SCREEN)}
    copy = tmp_path / "copy"
    gate.copy_source(ROOT, copy)
    for file in gate.source_files(ROOT, (".py", ".ts", ".tsx", ".cjs")):
        assert (copy / file).is_file()
    gate.apply_plant(gate.PLANTS[name], copy)
    changed = {file for file in before if (copy / file).read_bytes() != before[file]}
    assert changed == {edit.file for edit in gate.PLANTS[name].edits}
    assert {file: (ROOT / file).read_bytes() for file in before} == before
    # Each expected finding names text that is in the copy and not in the real source.
    for expected in gate.PLANTS[name].expected:
        flat = " ".join((copy / expected.file).read_text(encoding="utf-8").split())
        assert expected.text in flat
        assert expected.text not in " ".join((ROOT / expected.file).read_text(encoding="utf-8").split())
    if name != "react-html":
        compile((copy / QUEUE).read_text(encoding="utf-8"), QUEUE, "exec")


def test_a_plant_whose_place_is_gone_cannot_be_judged(tree):
    (tree / QUEUE).write_text("def page_for():\n    pass\n", encoding="utf-8")
    with pytest.raises(gate.CannotJudge, match="0 places"):
        gate.apply_plant(gate.PLANTS["sql-format"], tree)


def test_every_scanner_and_language_has_a_plant_of_its_own():
    # A silent scanner would otherwise hide behind the other one.
    caught = {(e.tool, e.file.rsplit(".", 1)[-1]) for p in gate.PLANTS.values() for e in p.expected}
    assert caught == {("semgrep", "py"), ("semgrep", "tsx"), ("codeql", "py"), ("codeql", "tsx")}


# main() with the scanners replaced


def line_of(path, text):
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1):
        if text in line:
            return number
    return None


@pytest.fixture
def offline(monkeypatch, tmp_path, tree, reports):
    """The small tree, its reports and stand in scanners that find a planted line by its text."""
    state = {"tree": tree, "reports": reports, "blind": set(), "error": None, "semgrep_only": False}

    def results(tool, source):
        # Like the real scanners, report every planted line that is in the scanned copy.
        expected = {(e.rule, e.file, e.text) for p in gate.PLANTS.values() for e in p.expected if e.tool == tool}
        for rule, file, text in sorted(expected):
            line = line_of(source / file, text)
            if line and tool not in state["blind"]:
                yield result(rule, file, line)

    def run_semgrep(_cli, source, output):
        if state["error"]:
            raise state["error"]
        made = Reports(output.parent)
        made.semgrep = output
        made.write_semgrep([result(SQL_RULE, "tools/report.py", 2), *results("semgrep", source)])

    def run_codeql(_cli, source, language, output, _threads):
        if state["semgrep_only"]:
            raise AssertionError("this plant needs no CodeQL run")
        write_json(output, codeql_sarif(PYTHON_FILES if language == "python" else [SCREEN], results("codeql", source)))

    monkeypatch.setattr(gate, "run_semgrep", run_semgrep)
    monkeypatch.setattr(gate, "run_codeql", run_codeql)
    (real,) = semgrep_findings(reports, tree)
    state["real"] = real
    state["triage"] = write_json(tmp_path / "triage.json", document(statement(real)))
    state["out"] = tmp_path / "out"
    state["common"] = ["--source", str(tree), "--triage", str(state["triage"]), "--now", NOW.isoformat(),
                       "--out", str(state["out"])]
    state["scan"] = state["common"] + ["--codeql", str(reports.codeql), "--semgrep", str(reports.semgrep)]
    return state


def written(state):
    return json.loads((state["out"] / "gate.json").read_text(encoding="utf-8"))


def test_main_passes_when_every_finding_has_a_statement(offline):
    assert gate.main(offline["scan"]) == 0
    report = written(offline)
    assert report["gate_passed"] is True
    assert [v["outcome"] for v in report["verdicts"]] == ["no_flaw"]


def test_main_refuses_an_untriaged_finding_and_prints_what_a_statement_needs(offline, capsys):
    write_json(offline["triage"], document())
    assert gate.main(offline["scan"]) == 1
    assert written(offline)["gate_passed"] is False
    printed = capsys.readouterr().out
    for value in (SQL_RULE, "tools/report.py", offline["real"].fingerprint):
        assert value in printed


@pytest.mark.parametrize("name", sorted(gate.PLANTS))
def test_main_exits_1_when_the_plant_is_refused(offline, name):
    assert gate.main(offline["common"] + ["--plant", name]) == 1
    report = written(offline)
    assert (report["plant"], report["plant_refused"]) == (name, True)
    # The finding that was there before the plant still has its statement.
    assert [v["passed"] for v in report["verdicts"] if v["file"] == "tools/report.py"] == [True]


@pytest.mark.parametrize("name, tool", [("sql-format", "codeql"), ("sql-format", "semgrep"), ("react-html", "codeql"),
                                        ("react-html", "semgrep"), ("wrong-rule-triage", "semgrep")])
def test_main_exits_0_when_a_scanner_misses_the_plant(offline, capsys, name, tool):
    # Exit status 0 means the defect got through, and the job fails on it.
    offline["blind"].add(tool)
    assert gate.main(offline["common"] + ["--plant", name]) == 0
    assert written(offline)["plant_refused"] is False
    assert f"{tool} did not report" in capsys.readouterr().out


def test_main_exits_0_when_a_statement_lets_the_plant_through(offline, tmp_path):
    first = offline["common"] + ["--plant", "react-html"]
    assert gate.main(first) == 1
    covering = [dict(statement(offline["real"], ident=str(i)),
                     **{k: v[k] for k in ("tool", "rule", "file", "fingerprint")})
                for i, v in enumerate(written(offline)["verdicts"])]
    write_json(offline["triage"], document(*covering))
    first[first.index("--out") + 1] = str(tmp_path / "second")
    assert gate.main(first) == 0


def test_the_wrong_rule_run_needs_no_codeql_and_fails_when_rules_are_not_compared(offline, monkeypatch, tmp_path):
    offline["semgrep_only"] = True
    args = offline["common"] + ["--plant", "wrong-rule-triage"]
    assert gate.main(args) == 1
    careless = ("tool", "file", "fingerprint")
    monkeypatch.setattr(gate, "statement_matches", lambda s, f: all(s[k] == getattr(f, k) for k in careless))
    args[args.index("--out") + 1] = str(tmp_path / "careless")
    assert gate.main(args) == 0


def test_the_wrong_rule_run_cannot_judge_when_the_right_rule_would_not_pass_either(offline, monkeypatch):
    real = offline["real"]
    monkeypatch.setattr(gate, "statement_matches", lambda s, f: f.file == real.file and s["file"] == real.file)
    assert gate.main(offline["common"] + ["--plant", "wrong-rule-triage"]) == 2


@pytest.mark.parametrize("error", [gate.CannotJudge("semgrep exited 7"), FileNotFoundError("semgrep"),
                                   subprocess.TimeoutExpired("semgrep", 600), RuntimeError("anything else")])
def test_main_exits_2_when_a_scanner_fails_in_a_planted_run(offline, error):
    # Python itself exits 1 on an error nobody caught, which would read as a refusal.
    offline["error"] = error
    assert gate.main(offline["common"] + ["--plant", "sql-format"]) == 2
    assert "cannot_judge" in written(offline)


def test_main_exits_2_on_a_missing_report_or_triage_file(offline):
    missing = list(offline["scan"])
    missing[missing.index("--codeql") + 1] = "no-such-report.sarif"
    assert gate.main(missing) == 2
    offline["triage"].unlink()
    assert gate.main(offline["scan"]) == 2


def test_main_exits_2_when_the_output_folder_is_a_file(offline):
    offline["out"].write_text("in the way", encoding="utf-8")
    assert gate.main(offline["scan"]) == 2


def test_main_exits_2_when_there_is_nowhere_to_print(offline, monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    assert gate.main(offline["scan"]) == 2


def test_main_exits_2_when_the_reader_of_its_output_is_gone(offline, monkeypatch):
    def gone(*_args, **_options):
        raise BrokenPipeError("nobody reads this")

    monkeypatch.setattr("builtins.print", gone)
    assert gate.main(offline["scan"]) == 2


def test_a_reason_the_console_cannot_print_does_not_change_the_exit_status(offline):
    write_json(offline["triage"], document(statement(offline["real"], reason="Fixed list \u2192 no input reaches it.")))
    done = subprocess.run([sys.executable, str(ROOT / "tools/sast_gate.py"), *offline["scan"]], capture_output=True,
                          env=dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0"))
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_planted_run_does_not_reuse_an_older_copy(offline):
    args = offline["common"] + ["--plant", "sql-format"]
    assert gate.main(args) == 1
    assert gate.main(args) == 2
    assert "planted-source" in written(offline)["cannot_judge"]


@pytest.mark.parametrize("arguments", [[], ["--codeql", "a.sarif"], ["--semgrep", "a.sarif"],
                                       ["--plant", "sql-format", "--semgrep", "a.sarif"], ["--plant", "nothing"]])
def test_a_run_judges_two_reports_or_one_plant(offline, arguments):
    with pytest.raises(SystemExit) as stopped:
        gate.main(offline["common"] + arguments)
    assert stopped.value.code == 2


# The scanner wrappers


def fake_run(monkeypatch, returncode, calls):
    def run(command, **options):
        calls.append([str(part) for part in command])
        return subprocess.CompletedProcess(command, returncode, "", "it went wrong")
    monkeypatch.setattr(gate.subprocess, "run", run)


def test_a_scanner_that_fails_cannot_be_judged_from_an_older_report(monkeypatch, tmp_path):
    stale = write_json(tmp_path / "semgrep.sarif", semgrep_sarif())
    write_json(tmp_path / "semgrep.json", {})
    fake_run(monkeypatch, 2, [])
    with pytest.raises(gate.CannotJudge, match="semgrep exited 2.*it went wrong"):
        gate.run_semgrep("semgrep", tmp_path, stale)
    with pytest.raises(gate.CannotJudge, match="codeql exited 2"):
        gate.run_codeql("codeql", tmp_path, "python", write_json(tmp_path / "python.sarif", {}), 2)
    assert not [p for p in tmp_path.iterdir() if p.suffix in (".sarif", ".json")]


# The job that runs all of it


@pytest.fixture
def job():
    workflow = (ROOT / ".github/workflows/verify.yml").read_text(encoding="utf-8")
    return re.search(r"^  sast-gate:\n(.*?)(?=^  \S|\Z)", workflow, re.M | re.S).group(1)


@needs_checkout
def test_the_planted_runs_scan_the_way_the_job_scans(job, monkeypatch, tmp_path):
    calls = []
    fake_run(monkeypatch, 0, calls)
    gate.run_semgrep("semgrep", tmp_path, tmp_path / "semgrep.sarif")
    gate.run_codeql("codeql", tmp_path, "python", tmp_path / "python.sarif", 2)
    (semgrep, create, analyze) = calls
    step = next(line for line in job.splitlines() if "bin/semgrep" in line).split()
    outputs = ("--sarif-output", "--json-output")

    def without_outputs(words):
        kept = [w for i, w in enumerate(words) if w not in outputs and (i == 0 or words[i - 1] not in outputs)]
        return kept[1:]

    assert without_outputs(step) == without_outputs(semgrep)
    assert all(option in step for option in outputs)
    # Both take the queries and the threat model from the committed settings and from nowhere else.
    assert f"--codescanning-config={tmp_path / gate.CODEQL_CONFIG}" in create
    assert f"config-file: ./{gate.CODEQL_CONFIG}" in job and "queries:" not in job and "config:" not in job
    assert not [word for word in analyze if word.endswith(".qls") or "threat" in word]


@needs_checkout
def test_the_job_asks_for_the_whole_analysis_on_a_pull_request(job):
    settings = job[:job.index("steps:")]
    assert "CODEQL_ACTION_DIFF_INFORMED_QUERIES: 'false'" in settings


@needs_checkout
def test_the_job_runs_the_gate_and_requires_exit_status_1_of_every_plant(job):
    assert 'python tools/sast_gate.py --codeql' in job and "--triage docs/sast-triage.json" in job
    for name in gate.PLANTS:
        assert name in job
    assert 'test "$status" -eq 1' in job
    assert ".plant_refused == true" in job
    assert "continue-on-error" not in job and "|| true" not in job


@needs_checkout
def test_the_codeql_settings_hold_nothing_that_narrows_the_reports():
    # The gate judges the reports it is given. It cannot tell that a setting kept a finding out of one.
    text = (ROOT / gate.CODEQL_CONFIG).read_text(encoding="utf-8")
    settings = [line for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert settings == ["name: sast-gate", "queries:", "  - uses: security-extended", "threat-models:", "  - response"]


@needs_checkout
def test_no_semgrep_rule_leaves_a_path_out():
    assert not re.search(r"""\bpaths["']?\s*:""", (ROOT / gate.RULES_FILE).read_text(encoding="utf-8"))


@needs_checkout
def test_the_job_passes_semgrep_no_option_that_drops_findings(job):
    (step,) = [line.split() for line in job.splitlines() if "bin/semgrep\" scan" in line]
    options = [word for word in step if word.startswith("-")]
    assert options == ["--metrics=off", "--disable-version-check", "--disable-nosem", "--config",
                       "--sarif-output", "--json-output"]
    assert step[-4:] == ["src", "deploy", "tools", "frontend/src"]
    assert "SEMGREP_BASELINE" not in job
