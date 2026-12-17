"""The facts behind the VEX statement for GHSA-p4f5-76q4-ffq7 in vite 8.3.5.

The advisory concerns the Vite development server, and only when it is exposed
to a network. These tests need no network and no database. They check the
conditions that docs/vex.openvex.json names, so a change that makes the
statement untrue fails here before the statement is read:

1. Vite is a development dependency and the lock holds the version the
   statement covers.
2. The only way this repository runs Vite is the build command.
3. The Vite configuration sets no server option.
4. No workflow, script or document starts Vite in a server mode, and the
   Playwright configuration starts no web server.
"""

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))
SERVER_MODE = re.compile(r"(\b(npx|pnpx|bunx)\s+vite\b(?!\s+build\b)|\b(npm|pnpm)\s+exec\s+vite\b(?!\s+build\b)|(^|[\s;&|])vite\s+(dev|serve|preview|--|-\w)|^\s*vite\s*$|server\.host|\b(npm|pnpm)\s+run\s+(dev|preview|serve)\b)")


def tracked_text_files():
    names = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    skip = ("frontend/package-lock.json", "tests/test_vex_vite.py", "docs/vex.openvex.json", "docs/vulnerability-gate.md")
    for name in names:
        if name in skip or name.endswith((".png", ".gif", ".webm", ".mp4", ".whl", ".woff2", ".svg")):
            continue
        path = ROOT / name
        try:
            yield name, path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue


def test_vite_is_a_development_dependency_and_the_lock_holds_the_covered_version():
    assert "vite" in PACKAGE["devDependencies"]
    assert "vite" not in PACKAGE.get("dependencies", {})
    statements = json.loads((ROOT / "docs/vex.openvex.json").read_text(encoding="utf-8"))["statements"]
    purls = [s["products"][0]["subcomponents"][0]["@id"] for s in statements]
    covered = [p for p in purls if p.startswith("pkg:npm/vite@")]
    assert len(covered) == 1
    lock = json.loads((ROOT / "frontend/package-lock.json").read_text(encoding="utf-8"))
    assert "pkg:npm/vite@" + lock["packages"]["node_modules/vite"]["version"] == covered[0]


def test_the_only_script_that_runs_vite_builds():
    runs = {name: command for name, command in PACKAGE["scripts"].items() if re.search(r"\bvite\b", command)}
    assert runs == {"build": "tsc --noEmit && vite build"}


def test_the_vite_configuration_sets_no_server_option():
    config = (ROOT / "frontend/vite.config.ts").read_text(encoding="utf-8")
    assert not re.search(r"\b(server|preview)\s*:", config)


def test_the_playwright_configuration_starts_no_web_server():
    config = (ROOT / "frontend/playwright.config.ts").read_text(encoding="utf-8")
    assert "webServer" not in config


def test_nothing_else_in_the_repository_starts_vite_in_a_server_mode():
    found = []
    for name, text in tracked_text_files():
        for number, line in enumerate(text.splitlines(), 1):
            if SERVER_MODE.search(line):
                found.append(f"{name}:{number}: {line.strip()[:80]}")
    assert found == []


def test_the_pattern_catches_the_server_modes_it_is_meant_to_catch():
    """Positive control. Without it the scan above could pass because the pattern matches nothing."""
    for line in ("npx vite", "vite --host", "npm exec vite dev", "vite preview --port 1", "server.host = true", "npm run dev", "  vite"):
        assert SERVER_MODE.search(line), line
    for line in ("vite build", "tsc --noEmit && vite build", "@vitejs/plugin-react"):
        assert not SERVER_MODE.search(line), line
