"""The documents that offer or install the current release name the version in pyproject.toml.

Older releases stay named where the text is history, so each rule below picks out
only a place that speaks about the current one. No application or database.
"""
from pathlib import Path
import re
import shutil
import tomllib

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = ("pyproject.toml", "README.md", "SECURITY.md", "docs/install.md", "site/index.html")
VERSION = r"(\d+\.\d+\.\d+)"

# Every match of every rule has to be the current version, and a rule that matches
# nothing is reported too, so rewording a sentence cannot quietly drop its check.
RULES = {
    "README.md": (
        rf"shipment_exception_workspace-{VERSION}",
        rf"\A(?s:.*?)\[v{VERSION} Release\]",
        rf"\A(?s:.*?)releases/tag/v{VERSION}",
        rf"Version {VERSION} continues",
        rf"Build the v{VERSION} wheel",
    ),
    "SECURITY.md": (rf"Version {VERSION} retains schema",),
    "docs/install.md": (
        rf"shipment_exception_workspace-{VERSION}",
        rf"releases/tag/v{VERSION}",
        rf"installed v{VERSION} application",
        rf"shipment-v{VERSION}",
        rf"Version {VERSION} continues",
    ),
    "site/index.html": (
        rf"releases/tag/v{VERSION}",
        rf"The v{VERSION} download",
        rf"Download v{VERSION}",
        rf"v{VERSION} installation guide",
        rf"v{VERSION} source code",
    ),
}


def mismatches(root):
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    current = project["project"]["version"]
    found = []
    for name, patterns in RULES.items():
        text = (root / name).read_text(encoding="utf-8")
        for pattern in patterns:
            named = re.findall(pattern, text)
            if not named:
                found.append(f"{name}: nothing matches {pattern}")
            found.extend(f"{name}: names {version}, not {current}, at {pattern}"
                         for version in named if version != current)
    # The upgrade commands name their new environment after the version without dots.
    environments = re.findall(r"consumer-env-v(\d+)", (root / "README.md").read_text(encoding="utf-8"))
    if environments != [current.replace(".", "")]:
        found.append(f"README.md: upgrade environment is named {environments}, not for {current}")
    return found


def test_documents_name_the_packaged_version():
    assert mismatches(ROOT) == []


@pytest.mark.parametrize("name, before", [
    ("README.md", "shipment_exception_workspace-{}"),
    ("README.md", "[v{} Release]"),
    ("SECURITY.md", "Version {} retains schema"),
    ("docs/install.md", "releases/tag/v{}"),
    ("site/index.html", "Download v{}"),
])
def test_a_planted_old_version_is_reported(tmp_path, name, before):
    for source in FILES:
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / source, target)
    current = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    page = tmp_path / name
    text = page.read_text(encoding="utf-8")
    assert before.format(current) in text
    page.write_text(text.replace(before.format(current), before.format("0.0.1"), 1), encoding="utf-8")
    assert any(entry.startswith(f"{name}: names 0.0.1") for entry in mismatches(tmp_path))
