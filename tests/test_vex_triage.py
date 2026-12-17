"""The facts behind the VEX statement for GHSA-mf5v-w3w3-f6cg in opentelemetry-api 1.45.1.

The advisory describes a slow regular expression in the trace context
propagator. It runs only on a value that holds an embedded newline. These tests
need no network and no database. They check the three conditions that
docs/vex.openvex.json names, so a change that makes the statement untrue fails
here before the statement is read:

1. The application and its tools import no OpenTelemetry and add no
   OpenTelemetry middleware.
2. FastAPI does not call the propagator while no tracer provider is set, and
   no package that could set one is locked.
3. The HTTP parser the server runs on never hands a request header value with a
   newline in it to the application.
"""

import ast
import json
import re
from pathlib import Path

import h11
from fastapi import FastAPI
from fastapi.testclient import TestClient
from opentelemetry import propagate

ROOT = Path(__file__).resolve().parents[1]
LOCK = (ROOT / "requirements-lock.txt").read_text(encoding="utf-8")
TRACEPARENT = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"


def python_files():
    for folder in ("src", "tools", "tests"):
        for path in (ROOT / folder).rglob("*.py"):
            if path.name != Path(__file__).name:
                yield path


def test_nothing_in_the_repository_imports_opentelemetry():
    found = []
    for path in python_files():
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                names = [node.module or ""]
            found += [f"{path.relative_to(ROOT)}: {name}" for name in names if name.split(".")[0] == "opentelemetry"]
    assert found == []


def test_the_application_adds_only_its_own_middleware():
    source = (ROOT / "src/shipment_workspace/app.py").read_text(encoding="utf-8")
    added = re.findall(r"add_middleware\(\s*([A-Za-z_][\w.]*)", source)
    assert sorted(added) == ["BodyLimit", "PublicBoundary"]
    assert not re.search(r"\bmiddleware\s*=|user_middleware", source), "middleware must be added only through add_middleware"


def test_no_package_that_could_set_a_tracer_provider_is_locked():
    locked = {m.group(1).lower() for m in re.finditer(r"^([A-Za-z0-9_.-]+)==", LOCK, re.MULTILINE)}
    assert "opentelemetry-api" in locked, "the statement is about a locked version, so the lock must still hold it"
    assert not {name for name in locked if name.startswith("opentelemetry") and name != "opentelemetry-api"}


def test_uvicorn_parses_requests_with_h11_because_httptools_is_not_locked():
    locked = {m.group(1).lower() for m in re.finditer(r"^([A-Za-z0-9_.-]+)==", LOCK, re.MULTILINE)}
    assert "h11" in locked and "httptools" not in locked


def test_the_locked_version_is_the_one_the_statement_covers():
    statement = json.loads((ROOT / "docs/vex.openvex.json").read_text(encoding="utf-8"))["statements"][0]
    purl = statement["products"][0]["subcomponents"][0]["@id"]
    version = purl.rsplit("@", 1)[1]
    assert re.search(rf"^opentelemetry-api=={re.escape(version)}\b", LOCK, re.MULTILINE)


def test_fastapi_does_not_extract_trace_context_while_no_tracer_provider_is_set(monkeypatch):
    calls = []
    real = propagate.extract
    monkeypatch.setattr(propagate, "extract", lambda *a, **k: calls.append(a) or real(*a, **k))
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    response = TestClient(app).get("/ping", headers={"traceparent": TRACEPARENT})
    assert response.status_code == 200
    assert calls == []


def test_the_same_spy_sees_fastapi_call_extract_once_a_tracer_provider_is_set(monkeypatch):
    """Positive control. Without it the test above could pass because the spy is not wired in."""
    from opentelemetry import trace

    class Provider(trace.TracerProvider):
        def get_tracer(self, *args, **kwargs):
            return trace.NoOpTracer()

    calls = []
    real = propagate.extract
    monkeypatch.setattr(propagate, "extract", lambda *a, **k: calls.append(a) or real(*a, **k))
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"ok": True}

    monkeypatch.setattr(trace, "get_tracer_provider", lambda: Provider())
    response = TestClient(app).get("/ping", headers={"traceparent": TRACEPARENT})
    assert response.status_code == 200
    assert len(calls) == 1


def test_http_parser_never_passes_a_newline_in_a_header_value():
    padding = b" " * 40
    attempts = [
        b"traceparent: 00-x" + padding + b"\nbb\r\n",
        b"traceparent: 00-x" + padding + b"\rbb\r\n",
        b"traceparent: 00-x" + padding + b"\x0bbb\r\n",
        b"traceparent: 00-x" + padding + b"\r\n bb\r\n",
        b"traceparent: 00-x" + padding + b"\r\n\tbb\r\n",
    ]
    for header in attempts:
        connection = h11.Connection(h11.SERVER)
        connection.receive_data(b"GET / HTTP/1.1\r\nHost: example.invalid\r\n" + header + b"\r\n")
        try:
            event = connection.next_event()
        except h11.RemoteProtocolError:
            continue
        values = [value for name, value in event.headers if name == b"traceparent"]
        assert values and all(b"\n" not in v and b"\r" not in v for v in values), header
