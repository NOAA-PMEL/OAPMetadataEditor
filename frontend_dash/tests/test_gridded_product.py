"""Regression tests for the Gridded Product store-ownership move.

`<gridded_product>` is one of dataset_metadata.xsd's four root-level mutually
exclusive specialized dataset sections, so the Special Sections values store is
its only owner. These tests pin that ownership at every layer it crosses:
descriptors, importer, exclusivity guard, validator and serializer.

Pure only: descriptors, models, the parser, the validator and the serializer.
Nothing here imports `dash` or starts the application.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_gridded_product -v
"""

import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from backend_dash.domain import descriptor_index
from backend_dash.services import import_service, xml_serializer
from backend_dash.descriptors.citation import CITATION_DESCRIPTOR  # noqa: E402
from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR  # noqa: E402
from backend_dash.descriptors.vocab import vocab_options  # noqa: E402
from backend_dash.models import extensions as extensions_model  # noqa: E402
from frontend_dash.shared import form_engine  # noqa: E402
from backend_dash.services import validation  # noqa: E402

GRID_PATHS = (
    "gridded_product.grid_resolution.longitudinal_resolution",
    "gridded_product.grid_resolution.latitudinal_resolution",
    "gridded_product.grid_resolution.vertical_resolution",
    "gridded_product.grid_resolution.temporal_resolution",
)
# The XSD's child order, which the serialized element must reproduce.
GRID_CHILDREN = (
    "longitudinal_resolution",
    "latitudinal_resolution",
    "vertical_resolution",
    "temporal_resolution",
)
NS = "https://ncei.noaa.gov/ocads/v4.9"

# The LQ export is used as a FIELD-COVERAGE fixture: it is the supplied record
# that carries a root-level <gridded_product> with all four resolution children.
# It is not evidence that several exclusive sections are schema-valid together.
LQ_FIXTURE = Path(__file__).resolve().parents[2] / "designref" / "LQ_All_except_variables.xml"

FULL_GRID = {
    "specialized_type": "gridded_product",
    GRID_PATHS[0]: "0.25 degree",
    GRID_PATHS[1]: "0.25 degree",
    GRID_PATHS[2]: "10, 50, 100, 500",
    GRID_PATHS[3]: "Monthly",
}


def _document(special_values=None, citation=None, special_arrays=None):
    """The minimum canonical-document shape the validator and serializer read."""
    return {
        "document_date": "2026-01-01",
        "people": [],
        "cited_authors": [],
        "cited_authors_raw": [],
        "citation": dict(citation or {}),
        "citation_arrays": {},
        "variables": [],
        "special": {"values": dict(special_values or {}), "arrays": dict(special_arrays or {})},
    }


def _special_issues(document):
    result = validation.validate_document(document)
    return [i for i in result["issues"] if i.get("section") == validation.SECTION_SPECIAL]


def _gridded_element(document):
    xml = xml_serializer.serialize_ocads_v49(document)
    root = ET.fromstring(xml)
    return root.findall(f"{{{NS}}}gridded_product")


# ---------------------------------------------------------------------------
# Descriptor ownership
# ---------------------------------------------------------------------------
class DescriptorOwnership(unittest.TestCase):
    def setUp(self):
        self.citation_leaves = descriptor_index.leaf_index(CITATION_DESCRIPTOR)
        self.special_leaves = descriptor_index.leaf_index(SPECIAL_SECTIONS_DESCRIPTOR)

    def test_dataset_information_no_longer_defines_the_paths(self):
        for path in GRID_PATHS:
            self.assertNotIn(path, self.citation_leaves)

    def test_dataset_information_defines_nothing_under_gridded_product(self):
        self.assertEqual(
            [p for p in self.citation_leaves if p.startswith("gridded_product")], []
        )

    def test_special_sections_defines_all_four_exact_paths(self):
        for path in GRID_PATHS:
            self.assertIn(path, self.special_leaves)

    def test_dataset_type_option_is_untouched(self):
        leaf = self.citation_leaves["dataset_type"]
        self.assertEqual(leaf["vocabulary"], "dataset_type")
        labels = [option["label"] for option in vocab_options("dataset_type")]
        self.assertIn("Gridded product", labels)

    def test_leaves_are_required_only_when_gridded_product_is_selected(self):
        for path in GRID_PATHS:
            leaf = self.special_leaves[path]
            self.assertTrue(form_engine.is_required(leaf, FULL_GRID), path)
            self.assertFalse(
                form_engine.is_required(leaf, {"specialized_type": "field_trial"}), path
            )
            self.assertFalse(form_engine.is_required(leaf, {"specialized_type": ""}), path)

    def test_card_is_gated_by_the_shared_selector_and_conflict_condition(self):
        card = next(f for f in SPECIAL_SECTIONS_DESCRIPTOR["fields"] if f.get("anchor") == "gridded")
        self.assertEqual(card["label"], "Gridded Product")
        self.assertEqual(card["name"], "gridded_product")
        self.assertTrue(form_engine.evaluate_condition(card["when"], FULL_GRID.get))
        self.assertFalse(
            form_engine.evaluate_condition(card["when"], {"specialized_type": ""}.get)
        )
        self.assertTrue(
            form_engine.evaluate_condition(card["when"], {"specialized_conflict": True}.get)
        )

    def test_labels_use_the_agreed_wording(self):
        labels = [self.special_leaves[p]["label"] for p in GRID_PATHS]
        self.assertEqual(
            labels,
            [
                "Longitudinal resolution",
                "Latitudinal resolution",
                "Depth levels",
                "Temporal resolution",
            ],
        )


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------
class ImportOwnership(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed = import_service.parse_ocads_document(
            LQ_FIXTURE.read_text(encoding="utf-8")
        )

    def test_fixture_parses(self):
        self.assertIsNotNone(self.parsed, f"{LQ_FIXTURE.name} did not parse")

    def test_all_four_values_land_in_special_sections(self):
        values = self.parsed["special_sections"]["values"]
        for path in GRID_PATHS:
            self.assertIn(path, values)
            self.assertTrue(values[path].strip())

    def test_no_value_lands_in_the_citation_payload(self):
        citation = self.parsed["citation"]
        for path in GRID_PATHS:
            self.assertNotIn(path, citation)
        self.assertEqual([k for k in citation if k.startswith("gridded_product")], [])

    def test_gridded_product_is_selected_when_it_is_the_only_populated_section(self):
        values = {
            path: self.parsed["special_sections"]["values"][path] for path in GRID_PATHS
        }
        populated = xml_serializer.specialized_sections(
            {"special": {"values": values, "arrays": {}}}
        )
        self.assertEqual(populated, ["gridded_product"])

    def test_a_second_exclusive_section_is_preserved_as_a_conflict(self):
        values = {path: "x" for path in GRID_PATHS}
        values["sediment_floor_setting"] = "River"
        populated = xml_serializer.specialized_sections(
            {"special": {"values": values, "arrays": {}}}
        )
        self.assertEqual(sorted(populated), ["gridded_product", "sediment_study"])
        # Nothing is discarded and no winner is guessed.
        for path in GRID_PATHS:
            self.assertEqual(values[path], "x")


# ---------------------------------------------------------------------------
# Exclusivity guard (the pure decision behind the Dash callback)
# ---------------------------------------------------------------------------
class ExclusivityGuard(unittest.TestCase):
    def test_gridded_product_is_in_the_canonical_registry(self):
        self.assertIn("gridded_product", xml_serializer.SPECIALIZED_SECTIONS)

    def test_switching_away_from_empty_gridded_product_is_allowed(self):
        blocked = extensions_model.blocked_type_change(
            "gridded_product", "field_trial", [], xml_serializer.SPECIALIZED_SECTIONS
        )
        self.assertEqual(blocked, "")

    def test_switching_away_from_populated_gridded_product_is_rejected(self):
        blocked = extensions_model.blocked_type_change(
            "gridded_product",
            "field_trial",
            ["gridded_product"],
            xml_serializer.SPECIALIZED_SECTIONS,
        )
        self.assertEqual(blocked, "gridded_product")

    def test_rejection_preserves_every_value(self):
        values = dict(FULL_GRID)
        before = dict(values)
        populated = xml_serializer.specialized_sections(
            {"special": {"values": values, "arrays": {}}}
        )
        extensions_model.blocked_type_change(
            values.get("specialized_type"),
            "sediment_study",
            populated,
            xml_serializer.SPECIALIZED_SECTIONS,
        )
        self.assertEqual(values, before)

    def test_switching_to_gridded_product_from_an_empty_section_is_allowed(self):
        blocked = extensions_model.blocked_type_change(
            "", "gridded_product", [], xml_serializer.SPECIALIZED_SECTIONS
        )
        self.assertEqual(blocked, "")

    def test_reselecting_the_same_type_is_never_blocked(self):
        blocked = extensions_model.blocked_type_change(
            "gridded_product",
            "gridded_product",
            ["gridded_product"],
            xml_serializer.SPECIALIZED_SECTIONS,
        )
        self.assertEqual(blocked, "")


# ---------------------------------------------------------------------------
# Validation and readiness
# ---------------------------------------------------------------------------
class ValidationAndReadiness(unittest.TestCase):
    def test_complete_gridded_product_raises_no_special_sections_issue(self):
        self.assertEqual(_special_issues(_document(FULL_GRID)), [])

    def test_each_missing_resolution_field_is_reported_independently(self):
        for missing in GRID_PATHS:
            values = {k: v for k, v in FULL_GRID.items() if k != missing}
            issues = _special_issues(_document(values))
            self.assertTrue(issues, f"no issue reported for missing {missing}")
            self.assertIn(missing, [i.get("field_path") for i in issues])

    def test_all_four_labels_are_reported_when_only_one_value_is_entered(self):
        values = {"specialized_type": "gridded_product", GRID_PATHS[0]: "0.25 degree"}
        issues = _special_issues(_document(values))
        reported = {i.get("field_path") for i in issues}
        for path in GRID_PATHS[1:]:
            self.assertIn(path, reported)
        labels = {i.get("label") for i in issues}
        self.assertIn("Depth levels", labels)

    def test_an_unselected_gridded_product_creates_no_missing_field_issues(self):
        issues = _special_issues(_document({"specialized_type": ""}))
        self.assertEqual([i for i in issues if "gridded_product" in (i.get("field_path") or "")], [])

    def test_a_conflict_involving_gridded_product_blocks_the_document(self):
        values = dict(FULL_GRID)
        values["specialized_type"] = ""
        values["specialized_conflict"] = True
        values["sediment_floor_setting"] = "River"
        result = validation.validate_document(_document(values))
        self.assertFalse(result["valid"])
        self.assertTrue(
            any(i.get("code") == "ambiguous" for i in result["issues"]),
            "the specialized-section conflict was not reported as blocking",
        )

    def test_incomplete_gridded_product_blocks_the_document(self):
        values = {k: v for k, v in FULL_GRID.items() if k != GRID_PATHS[2]}
        self.assertFalse(validation.validate_document(_document(values))["valid"])

    def test_dataset_information_no_longer_validates_these_paths(self):
        citation = {path: "0.25 degree" for path in GRID_PATHS}
        issues = validation.validate_document(_document({}, citation=citation))["issues"]
        self.assertEqual(
            [i for i in issues if "gridded_product" in (i.get("field_path") or "")], []
        )


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------
class Serialization(unittest.TestCase):
    def test_complete_snapshot_emits_one_correctly_nested_element(self):
        elements = _gridded_element(_document(FULL_GRID))
        self.assertEqual(len(elements), 1)
        resolution = list(elements[0])
        self.assertEqual([el.tag for el in resolution], [f"{{{NS}}}grid_resolution"])

    def test_child_order_follows_the_schema(self):
        el = _gridded_element(_document(FULL_GRID))[0]
        resolution = el.find(f"{{{NS}}}grid_resolution")
        self.assertEqual(
            [child.tag.split("}")[-1] for child in resolution], list(GRID_CHILDREN)
        )

    def test_citation_values_alone_cannot_produce_gridded_product_xml(self):
        citation = {path: "0.25 degree" for path in GRID_PATHS}
        self.assertEqual(_gridded_element(_document({}, citation=citation)), [])

    def test_incomplete_data_keeps_the_section_and_its_entered_values(self):
        """A selected section is never dropped whole over one blank field.

        The four resolutions are required strings, so a partial set writes what
        the user entered and the missing siblings empty, and `validate_document`
        reports each one (see ValidationAndReadiness above). Nothing entered is
        discarded to make the element come out.
        """
        for missing in GRID_PATHS:
            values = {k: v for k, v in FULL_GRID.items() if k != missing}
            elements = _gridded_element(_document(values))
            self.assertEqual(len(elements), 1, f"section dropped when {missing} was blank")
            resolution = elements[0].find(f"{{{NS}}}grid_resolution")
            self.assertEqual(
                [child.tag.split("}")[-1] for child in resolution], list(GRID_CHILDREN)
            )
            for path, child in zip(GRID_PATHS, GRID_CHILDREN):
                written = resolution.find(f"{{{NS}}}{child}").text or ""
                self.assertEqual(written, "" if path == missing else FULL_GRID[path])

    def test_no_data_sources_element_is_emitted(self):
        el = _gridded_element(_document(FULL_GRID))[0]
        self.assertIsNone(el.find(f"{{{NS}}}data_sources"))

    def test_the_element_is_never_duplicated(self):
        xml = xml_serializer.serialize_ocads_v49(_document(FULL_GRID)).decode("utf-8")
        self.assertEqual(xml.count("<gridded_product>"), 1)


# ---------------------------------------------------------------------------
# Round trip
# ---------------------------------------------------------------------------
class RoundTrip(unittest.TestCase):
    def test_values_and_their_ownership_survive_parse_serialize_parse(self):
        parsed = import_service.parse_ocads_document(LQ_FIXTURE.read_text(encoding="utf-8"))
        self.assertIsNotNone(parsed)
        imported = {
            path: parsed["special_sections"]["values"][path] for path in GRID_PATHS
        }

        snapshot = dict(imported)
        snapshot["specialized_type"] = "gridded_product"
        xml = xml_serializer.serialize_ocads_v49(_document(snapshot))

        reparsed = import_service.parse_ocads_document(xml.decode("utf-8"))
        self.assertIsNotNone(reparsed)
        round_tripped = reparsed["special_sections"]["values"]
        for path in GRID_PATHS:
            self.assertEqual(round_tripped[path], imported[path])
            self.assertNotIn(path, reparsed["citation"])


if __name__ == "__main__":
    unittest.main()
