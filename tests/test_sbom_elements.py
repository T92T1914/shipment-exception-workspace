"""The element report counts what a CycloneDX document holds. No application or DB fixture."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("shipment_sbom_elements", ROOT / "tools/sbom_elements.py")
elements = importlib.util.module_from_spec(spec)
spec.loader.exec_module(elements)

FULL = {
    "bomFormat": "CycloneDX",
    "specVersion": "1.6",
    "version": 1,
    "metadata": {
        "timestamp": "2026-12-03T00:00:00Z",
        "tools": {"components": [{"name": "tool", "version": "1.0"}]},
    },
    "components": [
        {
            "bom-ref": "a",
            "name": "a",
            "version": "1",
            "purl": "pkg:pypi/a@1",
            "licenses": [{"license": {"id": "MIT"}}],
            "supplier": {"name": "A"},
            "externalReferences": [{"type": "distribution", "hashes": [{"alg": "SHA-512", "content": "00"}]}],
        },
        {"bom-ref": "b", "name": "b", "version": "2"},
    ],
    "dependencies": [{"ref": "a", "dependsOn": ["b"]}, {"ref": "b"}],
}


class SbomElementTests(unittest.TestCase):
    def test_counts_each_element_it_finds(self):
        got = elements.report(FULL)
        self.assertEqual(got["SBOM Data Format Name"], (1, 1))
        self.assertEqual(got["SBOM Tool Version"], (1, 1))
        self.assertEqual(got["Component Name"], (2, 2))
        self.assertEqual(got["Component Identifiers"], (1, 2))
        self.assertEqual(got["Component License"], (1, 2))
        self.assertEqual(got["Component Producer"], (1, 2))
        self.assertEqual(got["Component Hash Value"], (1, 2))
        self.assertEqual(got["Component Hash Algorithm"], (1, 2))

    def test_reports_the_elements_a_document_leaves_out(self):
        got = elements.report(FULL)
        for name in ("SBOM Author", "SBOM Author Signature", "SBOM Generation Context"):
            self.assertEqual(got[name], (0, 1))

    def test_a_bare_dependency_entry_is_not_a_relationship(self):
        bare = {"components": [{"bom-ref": "a", "name": "a"}], "dependencies": [{"ref": "a"}]}
        self.assertEqual(elements.report(bare)["Component Dependency Relationship"], (0, 1))
        self.assertEqual(elements.report(FULL)["Component Dependency Relationship"], (2, 2))

    def test_an_edge_from_the_root_alone_is_not_a_relationship(self):
        root_only = {
            "metadata": {"component": {"bom-ref": "root"}},
            "components": [{"bom-ref": "a", "name": "a"}],
            "dependencies": [{"ref": "root", "dependsOn": ["a"]}],
        }
        self.assertEqual(elements.report(root_only)["Component Dependency Relationship"], (0, 1))

    def test_counts_every_document_element_when_present(self):
        bom = dict(FULL, signature={"algorithm": "RS256"})
        bom["metadata"] = dict(
            FULL["metadata"], authors=[{"name": "x"}], lifecycles=[{"phase": "pre-build"}]
        )
        bom["components"] = [dict(FULL["components"][0], hashes=[{"alg": "SHA-256", "content": "ff"}])]
        got = elements.report(bom)
        for name in elements.DOCUMENT_ELEMENTS:
            self.assertEqual(got[name], (1, 1), name)
        self.assertEqual(got["Component Hash Algorithm"], (1, 1))

    def test_reads_the_older_list_form_of_tools(self):
        bom = {"metadata": {"tools": [{"name": "t", "version": "2"}]}}
        got = elements.report(bom)
        self.assertEqual((got["SBOM Tool Name"], got["SBOM Tool Version"]), ((1, 1), (1, 1)))

    def test_every_element_is_reported(self):
        self.assertEqual(
            set(elements.report({})),
            set(elements.DOCUMENT_ELEMENTS) | set(elements.COMPONENT_ELEMENTS),
        )


if __name__ == "__main__":
    unittest.main()
