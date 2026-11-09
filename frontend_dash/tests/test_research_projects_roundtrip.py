"""Research-project round trip, unpreservable-metadata reporting, and the accession set.

Pins:

- `<research_projects><project>` title, description and url survive import ->
  export -> re-import in source order, a title-only project stays title-only, and
  a cleared value is not exported;
- a project `<organization>` reference is REJECTED at import, with a readable
  location, instead of being silently dropped;
- the bundled submission example (whose person references point at ids no
  `<person>` defines) is rejected with problems that name the location and id;
- a populated Model Output block blocks the export with the XSD-slot explanation,
  while the ordinary "Model Output" classification alone does not;
- the seven known accession examples import, export, pass the XSD, and keep
  their cited-author order, provenance presence and project rows.

Pure only; no `dash`, network or database. Run from the repository root:

    python -m unittest frontend_dash.tests.test_research_projects_roundtrip -v
"""

import unittest
import xml.etree.ElementTree as ET

from backend_dash.domain import dataset_codec
from backend_dash.services import document_assembler, import_service, schema_validation
from backend_dash.services import validation, xml_serializer
from frontend_dash.sections.upload import upload
from frontend_dash.shared import dataset_state
from frontend_dash.tests.test_pass3_preservation import (
    FIXTURE,
    NS,
    NSMAP,
    _blank_document,
    _blocking,
    _snapshot,
)

EXAMPLES = FIXTURE.parent
ACCESSIONS = (
    "0000183",
    "0080979",
    "0293516",
    "0100072",
    "0000193",
    "0112287",
    "0108101",
)
SUBMISSION_EXAMPLE = EXAMPLES.parent / "OCADS_XML_Schema_v4.9-submission.xml"

PROJECTS_XML = f"""<research_projects xmlns="{NS}">
  <project><title>Alpha</title><description>First project</description><url>https://example.org/a</url></project>
  <project><title>Beta only</title></project>
  <project><title>Gamma</title><url>https://example.org/g</url></project>
</research_projects>"""

EXPECTED_PROJECTS = [
    {"title": "Alpha", "description": "First project", "url": "https://example.org/a"},
    {"title": "Beta only", "description": "", "url": ""},
    {"title": "Gamma", "description": "", "url": "https://example.org/g"},
]


def _source_text(accession: str = "0000183") -> str:
    return (EXAMPLES / f"{accession}.xml").read_text(encoding="utf-8")


def _with_projects(text: str, projects_xml: str) -> str:
    """The accession text with its research projects replaced by `projects_xml`."""
    import re

    text = re.sub(r"<research_projects\b.*?</research_projects>", "", text, flags=re.S)
    return text.replace("</dataset_metadata>", projects_xml + "\n</dataset_metadata>")


def _source_projects(root: ET.Element) -> list:
    rows = []
    for tag in ("project", "research_project"):
        for el in root.findall(f"o:research_projects/o:{tag}", NSMAP):
            rows.append(
                {
                    "title": (el.findtext("o:title", default="", namespaces=NSMAP) or "").strip(),
                    "description": (el.findtext("o:description", default="", namespaces=NSMAP) or "").strip(),
                    "url": (el.findtext("o:url", default="", namespaces=NSMAP) or "").strip(),
                }
            )
        if rows:
            break
    return rows


def _import(text: str):
    normalized = import_service.import_metadata_from_xml(text)
    assert normalized.ok, normalized.summary()
    return normalized.document


def _export_bytes(document: dict) -> bytes:
    return xml_serializer.serialize_ocads_v49(_snapshot(document))


def _reopened_export_bytes(document: dict) -> bytes:
    """Import document -> browser committed stores -> codec encode/decode ->
    reopened snapshot -> export through the app's own assembly path."""
    snapshot = upload.stage_import_snapshot(document, None, None, dataset_file="x.xml")
    content = dataset_codec.encode_committed(dataset_state.committed_part(snapshot))
    reopened = dataset_state.snapshot_from_committed(dataset_codec.decode_content(content))
    effective = document_assembler.assemble_effective_document(
        document_date="2026-09-07", **dataset_state.document_inputs(reopened)
    )
    return xml_serializer.serialize_ocads_v49(effective)


def _editor_projects(document: dict) -> list:
    citation = document["citation"]
    rows, i = [], 0
    while any(f"research_projects.{i}.{k}" in citation for k in ("title", "description", "url")):
        rows.append(
            {k: citation.get(f"research_projects.{i}.{k}", "") for k in ("title", "description", "url")}
        )
        i += 1
    return rows


class ResearchProjectRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document = _import(_with_projects(_source_text(), PROJECTS_XML))
        cls.exported = _export_bytes(cls.document)
        cls.root = ET.fromstring(cls.exported)

    def test_import_maps_every_project_leaf_in_order(self):
        self.assertEqual(_editor_projects(self.document), EXPECTED_PROJECTS)

    def test_export_writes_the_same_rows_in_order(self):
        self.assertEqual(_source_projects(self.root), EXPECTED_PROJECTS)

    def test_children_follow_schema_order_and_empty_ones_are_absent(self):
        projects = self.root.findall("o:research_projects/o:project", NSMAP)
        tags = [[child.tag.split("}")[1] for child in p] for p in projects]
        self.assertEqual(tags, [["title", "description", "url"], ["title"], ["title", "url"]])

    def test_export_is_xsd_valid_and_reimport_is_stable(self):
        self.assertEqual(schema_validation.validate_xml_bytes(self.exported)["status"], "valid")
        again = _import(self.exported.decode("utf-8"))
        self.assertEqual(_editor_projects(again), EXPECTED_PROJECTS)

    def test_persist_and_reopen_keeps_projects_in_order(self):
        reopened = _reopened_export_bytes(self.document)
        self.assertEqual(_source_projects(ET.fromstring(reopened)), EXPECTED_PROJECTS)
        again = _import(reopened.decode("utf-8"))
        self.assertEqual(_editor_projects(again), EXPECTED_PROJECTS)

    def test_a_cleared_value_is_not_exported(self):
        document = {**self.document, "citation": dict(self.document["citation"])}
        document["citation"]["research_projects.0.description"] = ""
        root = ET.fromstring(_export_bytes(document))
        first = root.find("o:research_projects/o:project", NSMAP)
        self.assertIsNone(first.find("o:description", NSMAP))
        self.assertEqual(first.findtext("o:url", namespaces=NSMAP), "https://example.org/a")

    def test_a_title_only_legacy_row_still_exports(self):
        document = _import(
            _with_projects(
                _source_text(), f'<research_projects xmlns="{NS}"><project><title>Solo</title></project></research_projects>'
            )
        )
        self.assertEqual(_source_projects(ET.fromstring(_export_bytes(document))), [
            {"title": "Solo", "description": "", "url": ""}
        ])


class ProjectOrganizationIsRejected(unittest.TestCase):
    def test_a_populated_project_organization_reference_fails_the_import(self):
        xml = f"""<research_projects xmlns="{NS}">
  <project><title>One</title></project>
  <project><title>Two</title><organization object_id="ORG1" object_class="Organization"/></project>
</research_projects>"""
        normalized = import_service.import_metadata_from_xml(_with_projects(_source_text(), xml))
        self.assertFalse(normalized.ok)
        self.assertIsNone(normalized.document)
        paths = [p.path for p in normalized.problems]
        self.assertIn("research_projects/project[2]/organization", paths)
        self.assertIn("cannot be preserved", normalized.summary())


class SubmissionExampleReferences(unittest.TestCase):
    """The submission example says itself that its references point at nothing."""

    def test_unresolved_person_references_are_named_not_guessed(self):
        text = SUBMISSION_EXAMPLE.read_text(encoding="utf-8")
        normalized = import_service.import_metadata_from_xml(text)
        self.assertFalse(normalized.ok)
        self.assertIsNone(normalized.document)
        self.assertTrue(normalized.problems)
        summary = normalized.summary()
        # Each problem carries a readable location and the source id.
        for problem in normalized.problems:
            self.assertTrue(problem.path)
        self.assertTrue(any(p.old_id.startswith("ID0") for p in normalized.problems), summary)
        self.assertIn("never defines", summary)


class ModelOutputBlocker(unittest.TestCase):
    def test_the_classification_alone_does_not_block(self):
        document = _blank_document(citation={"dataset_data_type": "Model Output"})
        self.assertFalse(
            [i for i in _blocking(document) if i.get("field_path") == validation.MODEL_OUTPUT_PATH]
        )

    def test_populated_details_block_with_the_slot_explanation(self):
        document = _blank_document(
            special={"values": {"model_name": "ROMS"}, "arrays": {}},
            citation={"dataset_data_type": "Model Output"},
        )
        issues = [i for i in _blocking(document) if i.get("field_path") == validation.MODEL_OUTPUT_PATH]
        self.assertEqual(len(issues), 1)
        self.assertIn("no active slot", issues[0]["message"])
        self.assertIn("workbook", issues[0]["message"])


class AccessionSet(unittest.TestCase):
    def test_each_accession_round_trips(self):
        for accession in ACCESSIONS:
            with self.subTest(accession=accession):
                text = _source_text(accession)
                source = ET.fromstring(text.encode("utf-8"))
                normalized = import_service.import_metadata_from_xml(text)
                self.assertTrue(normalized.ok, normalized.summary())
                document = normalized.document
                source_status = schema_validation.validate_xml_bytes(text.encode("utf-8"))["status"]
                direct = _export_bytes(document)
                # The export under test is the one from the persisted + reopened
                # snapshot; the direct export must agree with it on projects.
                exported = _reopened_export_bytes(document)
                root = ET.fromstring(exported)
                self.assertEqual(_source_projects(ET.fromstring(direct)), _source_projects(root))

                # XSD validity is checked separately from content: a source that
                # validated must still validate after the round trip.
                if source_status == "valid":
                    self.assertEqual(
                        schema_validation.validate_xml_bytes(exported)["status"], "valid"
                    )

                # Project rows and order come from the SOURCE.
                self.assertEqual(_source_projects(root), _source_projects(source))

                # Cited-author order: exported authors resolve to the same people
                # (by last name) in the source order.
                def authors(tree):
                    people = {
                        p.get("object_id"): p.findtext("o:name/o:last", namespaces=NSMAP)
                        for p in tree.findall("o:people/o:person", NSMAP)
                    }
                    return [
                        people.get(a.get("object_id"))
                        for a in tree.findall("o:cited_authors/o:author", NSMAP)
                    ]

                self.assertEqual(authors(root), authors(source))

                # Provenance presence follows the source.
                for tag in ("archival_info", "archive_specific_content"):
                    self.assertEqual(
                        root.find(f"o:{tag}", NSMAP) is not None,
                        source.find(f"o:{tag}", NSMAP) is not None,
                        tag,
                    )

                # Re-import of the export keeps the projects.
                again = import_service.import_metadata_from_xml(exported.decode("utf-8"))
                self.assertTrue(again.ok, again.summary())
                self.assertEqual(_editor_projects(again.document), _editor_projects(document))


if __name__ == "__main__":
    unittest.main()
