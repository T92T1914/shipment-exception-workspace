"""Report which CISA 2026 minimum elements a CycloneDX JSON document fills.

The report counts what the document contains. It does not judge whether a value
is correct, and it does not fail on a missing element, because docs/SBOM.md
states that some elements cannot be filled from a lock file.
"""

import argparse
import json
import sys
from pathlib import Path

DOCUMENT_ELEMENTS = (
    "SBOM Author",
    "SBOM Author Signature",
    "SBOM Data Format Name",
    "SBOM Data Format Version",
    "SBOM Generation Context",
    "SBOM Timestamp",
    "SBOM Tool Name",
    "SBOM Tool Version",
    "SBOM Version",
)
COMPONENT_ELEMENTS = (
    "Component Producer",
    "Component Dependency Relationship",
    "Component Hash Value",
    "Component Hash Algorithm",
    "Component Identifiers",
    "Component License",
    "Component Name",
    "Component Version",
)


def _tool_components(metadata):
    tools = metadata.get("tools") or {}
    if isinstance(tools, dict):
        return tools.get("components") or []
    return tools


def _hashes(component):
    found = list(component.get("hashes") or [])
    for reference in component.get("externalReferences") or []:
        found.extend(reference.get("hashes") or [])
    return found


def report(bom):
    """Return {element: (count, total)}. Document elements count 1 of 1 or 0 of 1."""
    metadata = bom.get("metadata") or {}
    tools = _tool_components(metadata)
    components = bom.get("components") or []
    result = {}
    result["SBOM Author"] = (1 if metadata.get("authors") else 0, 1)
    result["SBOM Author Signature"] = (1 if bom.get("signature") else 0, 1)
    result["SBOM Data Format Name"] = (1 if bom.get("bomFormat") else 0, 1)
    result["SBOM Data Format Version"] = (1 if bom.get("specVersion") else 0, 1)
    result["SBOM Generation Context"] = (1 if metadata.get("lifecycles") else 0, 1)
    result["SBOM Timestamp"] = (1 if metadata.get("timestamp") else 0, 1)
    result["SBOM Tool Name"] = (1 if any(t.get("name") for t in tools) else 0, 1)
    result["SBOM Tool Version"] = (1 if any(t.get("version") for t in tools) else 0, 1)
    result["SBOM Version"] = (1 if bom.get("version") is not None else 0, 1)

    total = len(components)
    result["Component Producer"] = (
        sum(1 for c in components if c.get("supplier") or c.get("manufacturer") or c.get("publisher")),
        total,
    )
    # Only an edge between two listed components is a relationship. A bare ref is a listing,
    # and an edge from the root component to a package only says the package is direct.
    refs = {c.get("bom-ref") for c in components if c.get("bom-ref")}
    related = set()
    for entry in bom.get("dependencies") or []:
        if entry.get("ref") not in refs:
            continue
        for target in entry.get("dependsOn") or []:
            if target in refs:
                related.update((entry["ref"], target))
    result["Component Dependency Relationship"] = (
        sum(1 for c in components if c.get("bom-ref") in related),
        total,
    )
    result["Component Hash Value"] = (sum(1 for c in components if any(h.get("content") for h in _hashes(c))), total)
    result["Component Hash Algorithm"] = (sum(1 for c in components if any(h.get("alg") for h in _hashes(c))), total)
    result["Component Identifiers"] = (sum(1 for c in components if c.get("purl") or c.get("cpe")), total)
    result["Component License"] = (sum(1 for c in components if c.get("licenses")), total)
    result["Component Name"] = (sum(1 for c in components if c.get("name")), total)
    result["Component Version"] = (sum(1 for c in components if c.get("version")), total)
    return result


def render(name, bom):
    lines = [f"{name}: {len(bom.get('components') or [])} components"]
    values = report(bom)
    for element in DOCUMENT_ELEMENTS + COMPONENT_ELEMENTS:
        count, total = values[element]
        state = "none" if count == 0 else "all" if count == total else "some"
        lines.append(f"  {element}: {state} ({count} of {total})")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("documents", nargs="+", type=Path)
    args = parser.parse_args(argv)
    for path in args.documents:
        print(render(path.name, json.loads(path.read_text(encoding="utf-8"))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
