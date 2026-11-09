"""Regression tests for the Pass 3 preservation, identity and section-guard work.

What this pins:

- dataset-level `<dataset_observation_types>`, `<related_variables>`, and the
  person-level `<url>` / `<link>` / `contact_info/link` / `address/@type`
  metadata survive import, an unrelated edit, Save, and the export;
- one NCName-compatible XML-id predicate, and consistent repair/remapping when a
  source id is malformed, duplicated, or ambiguous;
- one collision-safe id allocator per exported document;
- one indexed reference-integrity check, with the expected class coming from the
  referencing field;
- one shared specialized-section resolution rule across the selector, the
  populated content, the validator and the writer;
- the explicit blocker for populated but unrepresentable Model Output content.

Pure only: descriptors, models, the parser, the identity layer, the validator and
the serializer. Nothing here imports `dash` or starts the application.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_pass3_preservation -v
"""

import copy
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from backend_dash.services import import_identity, import_service, validation, xml_serializer
from backend_dash.models import investigators as investigators_model  # noqa: E402
from backend_dash.services import document_assembler  # noqa: E402
from backend_dash.domain import organization_fields  # noqa: E402
from backend_dash.domain import reference_integrity  # noqa: E402
from backend_dash.domain.mock_data import empty_person  # noqa: E402

NS = "https://ncei.noaa.gov/ocads/v4.9"
NSMAP = {"o": NS}

# The supplied accession export. Read for its people, its two related-variable
# entries and its dataset observation type; nothing else in the example
# collection is used.
FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "designref"
    / "xmlxsdfiles"
    / "examplexml"
    / "0000183.xml"
)

# The source person-level metadata the export has to give back, by source id.
# Alex Kozyr carries BOTH a <link> and a <url> with the same URI: two different
# structures that say different things, so neither may absorb the other.
ALEX_URI = (
    "https://www.ncei.noaa.gov/archive/archive-management-system/OAS/bin/prd/"
    "jquery/person/details/2220"
)
FEELY_URI = (
    "https://www.ncei.noaa.gov/archive/archive-management-system/OAS/bin/prd/"
    "jquery/person/details/970"
)

# The smoke-test marker, carrying the XML-sensitive characters an export has to
# survive. Only the PARSED text is asserted: escaping choices and prefixes are
# the serializer's business.
MARKER = "[Measured field] Calculated | PASS2-CHECK-183 & <roundtrip>"


# ---------------------------------------------------------------------------
# Shared fixture helpers
# ---------------------------------------------------------------------------
def _normalized_fixture():
    parsed = import_service.parse_ocads_document(FIXTURE.read_text(encoding="utf-8"))
    return parsed, import_identity.normalize_document(parsed)


def _selector(special: dict) -> dict:
    """The Special Sections values plus the tab's own selector, derived through
    the SAME shared rule the importer and the export gate use."""
    values = dict(special.get("values") or {})
    arrays = special.get("arrays") or {}
    populated = xml_serializer.specialized_sections(
        {"special": {"values": values, "arrays": arrays}}
    )
    values["specialized_type"] = populated[0] if len(populated) == 1 else ""
    values["specialized_conflict"] = len(populated) > 1
    return values


def _snapshot(document: dict) -> dict:
    """The canonical effective document, assembled from store payloads exactly as
    the running app does (so drafts, row structure and the committed/draft rules
    are the real ones, not a shortcut)."""
    special = document.get("special_sections") or {}
    return document_assembler.assemble_effective_document(
        people_data={"people": document["people"], "next_seq": document["next_seq"]},
        cited={"authors": document.get("cited_authors") or []},
        citation_values=document.get("citation") or {},
        citation_arrays={},
        variables_data=(document.get("variables") or {}).get("store"),
        variable_values=(document.get("variables") or {}).get("values"),
        special_values=_selector(special),
        special_arrays=special.get("arrays") or {},
        document_date="2026-09-07",
        # The imported archive history travels with the document: without it the
        # snapshot is not what the running app exports, and every preserved
        # fragment and frozen definition silently disappears from these tests.
        provenance=document.get("provenance"),
    )


def _export(snapshot: dict) -> ET.Element:
    return ET.fromstring(xml_serializer.serialize_ocads_v49(snapshot))


def _person_by_name(root: ET.Element, last: str) -> ET.Element:
    for person in root.findall("o:people/o:person", NSMAP):
        if person.findtext("o:name/o:last", namespaces=NSMAP) == last:
            return person
    raise AssertionError(f"no exported person named {last!r}")


def _variable_by_name(root: ET.Element, dataset_variable_name: str) -> ET.Element:
    for variable in root.findall("o:variables/o:variable", NSMAP):
        if variable.findtext("o:dataset_variable_name", namespaces=NSMAP) == (
            dataset_variable_name
        ):
            return variable
    raise AssertionError(f"no exported variable named {dataset_variable_name!r}")


def _related_names(root: ET.Element, dataset_variable_name: str) -> list:
    variable = _variable_by_name(root, dataset_variable_name)
    return [
        el.get("name")
        for el in variable.findall("o:related_variables/o:variable", NSMAP)
    ]


def _organization_by_id(root: ET.Element, object_id: str) -> ET.Element:
    for organization in root.findall("o:organizations/o:organization", NSMAP):
        if organization.get("object_id") == object_id:
            return organization
    raise AssertionError(f"no exported organization with id {object_id!r}")


def _affiliation_names(root: ET.Element, person: ET.Element) -> list:
    """The organization NAMES a person's affiliation references resolve to.

    Generated organization ids are renumbered from the People order and are never
    compared literally; what has to hold is that each reference still lands on
    the right organization.
    """
    names = []
    for reference in person.findall("o:organization", NSMAP):
        organization = _organization_by_id(root, reference.get("object_id"))
        names.append(organization.findtext("o:name", namespaces=NSMAP))
    return names


def _blank_document(**overrides) -> dict:
    """The minimum canonical-document shape the validator and serializer read."""
    document = {
        "document_date": "2026-01-01",
        "people": [],
        "cited_authors": [],
        "cited_authors_raw": [],
        "citation": {},
        "citation_arrays": {},
        "variables": [],
        "special": {"values": {}, "arrays": {}},
    }
    document.update(overrides)
    return document


def _blocking(document: dict) -> list:
    return [
        issue
        for issue in validation.validate_document(document)["issues"]
        if issue.get("blocks_export")
    ]


# ---------------------------------------------------------------------------
# 1. The supplied accession, imported and exported again
# ---------------------------------------------------------------------------
class FixtureRoundTrip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parsed, cls.normalized = _normalized_fixture()
        assert cls.normalized.ok, cls.normalized.summary()
        cls.document = cls.normalized.document
        cls.root = _export(_snapshot(cls.document))

    def test_the_fixture_imports_cleanly(self):
        self.assertIsNotNone(self.parsed)
        self.assertEqual(self.normalized.problems, ())

    def test_dataset_observation_type_is_preserved_verbatim(self):
        self.assertEqual(
            self.root.findtext(
                "o:dataset_observation_types/o:observation_type", namespaces=NSMAP
            ),
            "profile",
        )

    def test_dataset_observation_types_sit_between_data_type_and_mcdr(self):
        names = [child.tag.split("}")[-1] for child in self.root]
        self.assertLess(
            names.index("dataset_data_type"), names.index("dataset_observation_types")
        )
        self.assertLess(names.index("dataset_observation_types"), names.index("mcdr"))

    def test_dataset_observation_types_are_not_derived_from_the_variables(self):
        """The dataset field is independent of every variable's own
        `<observation_type>`, which the fixture writes as "Profile"."""
        entries = self.root.findall(
            "o:dataset_observation_types/o:observation_type", namespaces=NSMAP
        )
        self.assertEqual([el.text for el in entries], ["profile"])

    def test_both_related_variable_relationships_survive(self):
        self.assertEqual(_related_names(self.root, "DELHE3"), ["DELHER"])
        self.assertEqual(_related_names(self.root, "DELHER"), ["DELHE3"])

    def test_related_variables_precede_observation_type(self):
        variable = _variable_by_name(self.root, "DELHE3")
        names = [child.tag.split("}")[-1] for child in variable]
        self.assertLess(names.index("related_variables"), names.index("observation_type"))

    def test_a_related_variable_name_is_an_attribute_not_a_reference(self):
        variable = _variable_by_name(self.root, "DELHE3")
        item = variable.find("o:related_variables/o:variable", NSMAP)
        self.assertEqual(item.get("name"), "DELHER")
        # It is a descriptive name, never routed through id remapping.
        self.assertIsNone(item.get("object_id"))

    def test_every_variable_still_exports(self):
        source = ET.fromstring(FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(
            len(self.root.findall("o:variables/o:variable", NSMAP)),
            len(source.findall("o:variables/o:variable", NSMAP)),
        )

    def test_alex_keeps_both_the_structured_link_and_the_plain_url(self):
        alex = _person_by_name(self.root, "Kozyr")
        self.assertEqual([el.text for el in alex.findall("o:url", NSMAP)], [ALEX_URI])
        links = alex.findall("o:link", NSMAP)
        self.assertEqual(len(links), 1)
        self.assertEqual(links[0].findtext("o:uri", namespaces=NSMAP), ALEX_URI)
        self.assertEqual(
            links[0].findtext("o:description", namespaces=NSMAP), "NCEI persons database"
        )

    def test_feely_keeps_his_url(self):
        feely = _person_by_name(self.root, "Feely")
        self.assertEqual([el.text for el in feely.findall("o:url", NSMAP)], [FEELY_URI])

    def test_alex_keeps_the_address_type_attribute(self):
        alex = _person_by_name(self.root, "Kozyr")
        self.assertEqual(alex.find("o:contact_info/o:address", NSMAP).get("type"), "office")

    def test_no_address_type_is_invented_for_a_record_without_one(self):
        feely = _person_by_name(self.root, "Feely")
        self.assertIsNone(feely.find("o:contact_info/o:address", NSMAP).get("type"))

    def test_address_children_keep_the_schema_order(self):
        feely = _person_by_name(self.root, "Feely")
        address = feely.find("o:contact_info/o:address", NSMAP)
        self.assertEqual(
            [child.tag.split("}")[-1] for child in address],
            ["delivery_address", "city", "administrative_area", "postal_code", "country"],
        )

    def test_url_and_link_follow_contact_info(self):
        alex = _person_by_name(self.root, "Kozyr")
        names = [child.tag.split("}")[-1] for child in alex]
        self.assertLess(names.index("contact_info"), names.index("link"))
        self.assertLess(names.index("contact_info"), names.index("url"))

    def test_affiliations_still_resolve_to_the_right_organizations(self):
        # Ids are renumbered from People order; the RESOLVED organization is what
        # has to be right.
        self.assertEqual(
            _affiliation_names(self.root, _person_by_name(self.root, "Kozyr")),
            ["Cooperative Institute for Satellite Earth System Studies (CISESS)"],
        )
        self.assertEqual(
            _affiliation_names(self.root, _person_by_name(self.root, "Feely")),
            ["NOAA Pacific Marine Environmental Laboratory (PMEL)"],
        )

    def test_cited_author_order_is_the_citation_list_zero_based(self):
        authors = self.root.findall("o:cited_authors/o:author", NSMAP)
        self.assertEqual([el.get("index") for el in authors], ["0", "1"])
        feely = _person_by_name(self.root, "Feely").get("object_id")
        self.assertEqual(authors[0].get("object_id"), feely)

    def test_generated_ids_never_collide_with_a_retained_person_id(self):
        retained = {
            person.get("object_id") for person in self.root.findall("o:people/o:person", NSMAP)
        }
        generated = [
            el.get("object_id")
            for el in self.root.iter()
            if el.get("object_id") and el.tag.split("}")[-1] in ("organization", "variable")
        ]
        # `<organization>` matches both definitions and references; either way
        # none of them may reuse a person's id.
        self.assertEqual([oid for oid in generated if oid in retained], [])

    def test_export_does_not_mutate_the_imported_document(self):
        before = copy.deepcopy(self.document)
        _export(_snapshot(self.document))
        self.assertEqual(self.document, before)


# ---------------------------------------------------------------------------
# 2. Preservation through ordinary editing
# ---------------------------------------------------------------------------
def _phone_snapshot(phone: str) -> tuple:
    """The Investigators editor's pattern-matching State bundle with ONLY the
    phone input on screen: the shape `person_from_snapshot` consumes."""
    return ([phone], [{"field": "phone"}], [], [], [], [], [], [], [])


class EditingPreservesRestoredMetadata(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _parsed, normalized = _normalized_fixture()
        assert normalized.ok, normalized.summary()
        cls.document = normalized.document

    def _people_after(self, phone: str) -> list:
        """The People registry after editing ONLY the phone of the first person
        and committing, through the tab's real patch and commit helpers."""
        document = copy.deepcopy(self.document)
        store = {"people": document["people"], "next_seq": document["next_seq"]}
        alex = investigators_model.find(store["people"], "PERS001")
        edited = investigators_model.person_from_snapshot(alex, _phone_snapshot(phone))
        return investigators_model.commit_person(store, edited)["people"]

    def test_saving_an_unrelated_field_keeps_the_links_and_address_type(self):
        people = self._people_after("555-0000")
        alex = investigators_model.find(people, "PERS001")
        self.assertEqual(alex["phone"], "555-0000")
        self.assertEqual(alex["address_type"], "office")
        self.assertEqual(
            [(row["kind"], row["uri"]) for row in alex["links"]],
            [("link", ALEX_URI), ("url", ALEX_URI)],
        )

    def test_the_saved_record_still_exports_the_preserved_metadata(self):
        document = copy.deepcopy(self.document)
        document["people"] = self._people_after("555-0000")
        root = _export(_snapshot(document))
        alex = _person_by_name(root, "Kozyr")
        self.assertEqual(alex.findtext("o:contact_info/o:phone", namespaces=NSMAP), "555-0000")
        self.assertEqual(alex.find("o:contact_info/o:address", NSMAP).get("type"), "office")
        self.assertEqual(len(alex.findall("o:link", NSMAP)), 1)
        self.assertEqual(len(alex.findall("o:url", NSMAP)), 1)

    def test_an_explicit_deletion_of_an_editable_field_survives_export(self):
        document = copy.deepcopy(self.document)
        document["people"] = self._people_after("")
        root = _export(_snapshot(document))
        alex = _person_by_name(root, "Kozyr")
        self.assertIsNone(alex.find("o:contact_info/o:phone", NSMAP))
        # The cleared field does not come back, and the untouched ones stay.
        self.assertEqual(
            alex.findtext("o:contact_info/o:email", namespaces=NSMAP), "Alex.Kozyr@noaa.gov"
        )

    def test_a_deleted_link_does_not_reappear_from_the_source(self):
        document = copy.deepcopy(self.document)
        for person in document["people"]:
            person["links"] = []
        root = _export(_snapshot(document))
        alex = _person_by_name(root, "Kozyr")
        self.assertEqual(alex.findall("o:url", NSMAP), [])
        self.assertEqual(alex.findall("o:link", NSMAP), [])

    def test_an_edited_marker_reaches_the_export_unsaved_and_saved(self):
        """The same text, once as a working draft and once committed, comes back
        out of the export identically."""
        document = copy.deepcopy(self.document)
        special = document.get("special_sections") or {}
        unsaved = document_assembler.assemble_effective_document(
            people_data={"people": document["people"], "next_seq": document["next_seq"]},
            cited={"authors": document.get("cited_authors") or []},
            citation_values=document.get("citation") or {},
            citation_draft={
                **(document.get("citation") or {}),
                "supplemental_information": MARKER,
            },
            citation_arrays={},
            variables_data=(document.get("variables") or {}).get("store"),
            variable_values=(document.get("variables") or {}).get("values"),
            special_values=_selector(special),
            special_arrays=special.get("arrays") or {},
            document_date="2026-09-07",
        )
        saved_document = copy.deepcopy(document)
        saved_document["citation"]["supplemental_information"] = MARKER

        for label, snapshot in (
            ("unsaved draft", unsaved),
            ("saved", _snapshot(saved_document)),
        ):
            with self.subTest(label):
                root = _export(snapshot)
                self.assertEqual(
                    root.findtext("o:supplemental_information", namespaces=NSMAP),
                    MARKER,
                )


# ---------------------------------------------------------------------------
# 3. XML ids: one predicate, consistent repair, no overwriting
# ---------------------------------------------------------------------------
class XmlIdPredicate(unittest.TestCase):
    def test_accepts_ordinary_and_unicode_ncnames(self):
        for value in ("PERS001", "_person", "研究者1", "a-b.c"):
            self.assertTrue(import_identity.is_valid_xml_id(value), value)

    def test_rejects_values_no_xs_id_can_hold(self):
        for value in ("12345", "ns:id", "{urn:x}p", "two words", "", "-lead", None):
            self.assertFalse(import_identity.is_valid_xml_id(value), repr(value))

    def test_object_id_validity_uses_the_same_predicate(self):
        self.assertTrue(import_identity.is_valid_object_id("  PERS001  "))
        self.assertFalse(import_identity.is_valid_object_id("1PERS"))


class IdentityRepair(unittest.TestCase):
    def _people(self, *object_ids):
        people = []
        for index, object_id in enumerate(object_ids, start=1):
            person = empty_person(object_id)
            person["first_name"], person["last_name"] = "P", str(index)
            people.append(person)
        return people

    def test_a_valid_unicode_id_is_kept(self):
        people, identity, _seq = import_identity.normalize_people(self._people("研究者1"))
        self.assertEqual(people[0]["object_id"], "研究者1")
        self.assertEqual(identity.resolve("研究者1"), ("resolved", "研究者1"))

    def test_a_malformed_id_is_repaired_and_its_reference_follows(self):
        people, identity, _seq = import_identity.normalize_people(self._people("1BAD", "OK"))
        repaired = people[0]["object_id"]
        self.assertNotEqual(repaired, "1BAD")
        self.assertTrue(import_identity.is_valid_xml_id(repaired))
        self.assertEqual(identity.resolve("1BAD"), ("resolved", repaired))
        # An untouched record is never re-sequenced because a sibling was broken.
        self.assertEqual(people[1]["object_id"], "OK")

    def test_a_duplicated_source_id_never_lets_one_record_overwrite_another(self):
        people, identity, _seq = import_identity.normalize_people(self._people("DUP", "DUP"))
        self.assertEqual(len(people), 2)
        self.assertNotEqual(people[0]["object_id"], people[1]["object_id"])
        status, final_id = identity.resolve("DUP")
        self.assertEqual(status, "ambiguous")
        self.assertEqual(final_id, "")

    def test_an_ambiguous_reference_stops_the_whole_import(self):
        document = {
            "people": self._people("DUP", "DUP"),
            "people_references": [
                {"path": "cited_authors.author[1]", "object_id": "DUP", "target": {}}
            ],
        }
        result = import_identity.normalize_document(document)
        self.assertIsNone(result.document)
        self.assertTrue(result.problems)

    def test_two_organizations_sharing_an_id_are_reported_not_collapsed(self):
        result = import_identity.normalize_document(
            {"people": [], "organization_conflicts": ["ORG001"]}
        )
        self.assertIsNone(result.document)
        self.assertEqual([p.old_id for p in result.problems], ["ORG001"])

    def test_the_parser_drops_a_duplicated_organization_from_the_lookup(self):
        xml = f"""<?xml version="1.0"?>
        <dataset_metadata xmlns="{NS}" metadata_version="v4.9">
          <dataset_title>t</dataset_title>
          <people><person object_id="P1"><name><first>A</first><last>B</last></name>
            <organization object_id="ORG001"/><contact_info/></person></people>
          <organizations>
            <organization object_id="ORG001"><name>First</name></organization>
            <organization object_id="ORG001"><name>Second</name></organization>
          </organizations>
        </dataset_metadata>"""
        parsed = import_service.parse_ocads_document(xml)
        self.assertEqual(parsed["organization_conflicts"], ["ORG001"])
        # Neither organization won the reference.
        # The canonical blank row, not the pre-pass-4A `{name, ror_uri}` shape.
        self.assertEqual(
            parsed["people"][0]["affiliations"], [organization_fields.empty_row()]
        )


# ---------------------------------------------------------------------------
# 4. One collision-safe allocator per exported document
# ---------------------------------------------------------------------------
class Allocation(unittest.TestCase):
    def test_a_reserved_id_is_skipped_rather_than_reused(self):
        allocator = xml_serializer.IdAllocator({"ORG001", "ORG002"})
        self.assertEqual(allocator.allocate("ORG"), "ORG003")
        self.assertEqual(allocator.allocate("ORG"), "ORG004")

    def test_prefixes_advance_independently(self):
        allocator = xml_serializer.IdAllocator()
        self.assertEqual(allocator.allocate("ORG"), "ORG001")
        self.assertEqual(allocator.allocate("INST"), "INST001")
        self.assertEqual(allocator.allocate("ORG"), "ORG002")

    def _document_with_retained_instrument_id(self) -> dict:
        person = empty_person("INST001")
        person.update(first_name="A", last_name="B", affiliations=[{"name": "Lab", "ror_uri": ""}])
        return _blank_document(
            people=[person],
            variables=[
                {
                    "instance_id": "v1",
                    "xsi_type": "DIC",
                    "values": {
                        "reporting_method": "measured",
                        "standard_name.term": "DIC",
                        "analysis.analyzing_instrument.manufacturer": "Acme",
                    },
                    "arrays": {},
                }
            ],
        )

    def test_a_generated_instrument_never_takes_a_retained_person_id(self):
        root = _export(self._document_with_retained_instrument_id())
        person = root.find("o:people/o:person", NSMAP)
        self.assertEqual(person.get("object_id"), "INST001")
        instrument = root.find(
            "o:variables/o:variable/o:analysis/o:analyzing_instrument", NSMAP
        )
        self.assertIsNotNone(instrument)
        self.assertNotEqual(instrument.get("object_id"), "INST001")

    def test_serialization_is_deterministic_for_one_snapshot(self):
        document = self._document_with_retained_instrument_id()
        first = xml_serializer.serialize_ocads_v49(document)
        second = xml_serializer.serialize_ocads_v49(copy.deepcopy(document))
        self.assertEqual(first, second)

    def test_two_datasets_may_reuse_the_same_ids_without_leaking(self):
        """Reservation is per document: the second export is unaffected by the
        first, and neither borrows the other's people or organizations."""
        first = self._document_with_retained_instrument_id()
        other = empty_person("INST001")
        other.update(
            first_name="C", last_name="D", affiliations=[{"name": "Other", "ror_uri": ""}]
        )
        second = _blank_document(people=[other])

        first_root = _export(first)
        second_root = _export(second)
        self.assertEqual(
            [p.findtext("o:name/o:last", namespaces=NSMAP)
             for p in second_root.findall("o:people/o:person", NSMAP)],
            ["D"],
        )
        self.assertEqual(
            [o.findtext("o:name", namespaces=NSMAP)
             for o in second_root.findall("o:organizations/o:organization", NSMAP)],
            ["Other"],
        )
        self.assertEqual(
            [o.findtext("o:name", namespaces=NSMAP)
             for o in first_root.findall("o:organizations/o:organization", NSMAP)],
            ["Lab"],
        )

    def test_the_validator_and_the_serializer_agree_on_organization_ids(self):
        document = self._document_with_retained_instrument_id()
        identity = validation.export_identity(document)
        root = _export(document)
        self.assertEqual(
            [entry["object_id"] for entry in identity["organizations"]],
            [
                el.get("object_id")
                for el in root.findall("o:organizations/o:organization", NSMAP)
            ],
        )


# ---------------------------------------------------------------------------
# 5. Indexed reference integrity
# ---------------------------------------------------------------------------
class ReferenceIntegrity(unittest.TestCase):
    def test_index_keeps_duplicates_instead_of_overwriting(self):
        index = reference_integrity.index_definitions(
            [("A", reference_integrity.KIND_PERSON), ("A", reference_integrity.KIND_ORGANIZATION)]
        )
        self.assertEqual(index["A"], ("Person", "Organization"))
        self.assertEqual(reference_integrity.duplicate_definition_ids(index), ["A"])

    def test_resolution_reports_each_outcome_separately(self):
        index = reference_integrity.index_definitions(
            [("P1", reference_integrity.KIND_PERSON), ("O1", reference_integrity.KIND_ORGANIZATION)]
        )
        resolve = reference_integrity.resolve_reference
        self.assertEqual(resolve(index, "P1", "Person"), reference_integrity.RESOLVED)
        self.assertEqual(resolve(index, "", "Person"), reference_integrity.EMPTY)
        self.assertEqual(resolve(index, "P9", "Person"), reference_integrity.MISSING)
        self.assertEqual(resolve(index, "O1", "Person"), reference_integrity.WRONG_CLASS)

    def _document_with_reference(self, object_id: str) -> dict:
        person = empty_person("ID001")
        person.update(first_name="A", last_name="B", affiliations=[{"name": "Lab", "ror_uri": ""}])
        return _blank_document(
            people=[person],
            variables=[
                {
                    "instance_id": "v1",
                    "xsi_type": "DIC",
                    "values": {
                        "reporting_method": "measured",
                        "standard_name.term": "DIC",
                        "measurement_researcher.object_id": object_id,
                    },
                    "arrays": {},
                }
            ],
        )

    def test_a_missing_person_reference_is_reported_and_still_written(self):
        document = self._document_with_reference("NOBODY")
        messages = [
            issue["message"]
            for issue in validation.validate_document(document)["issues"]
            if issue.get("code") == "reference"
        ]
        self.assertTrue(any("no longer in the People list" in m for m in messages), messages)
        # Reported, never silently sanitized out of the export.
        root = _export(document)
        reference = root.find(
            "o:variables/o:variable/o:measurement_researcher", NSMAP
        )
        self.assertEqual(reference.get("object_id"), "NOBODY")

    def test_a_reference_to_the_wrong_class_is_reported(self):
        # ORG001 is the organization generated from the person's affiliation, so
        # the id exists _ as the wrong kind of thing for a person field.
        document = self._document_with_reference("ORG001")
        codes = [
            issue["message"]
            for issue in validation.validate_document(document)["issues"]
            if issue.get("code") == "reference"
        ]
        self.assertTrue(any("not a person" in m for m in codes), codes)

    def test_two_people_sharing_one_id_block_the_export(self):
        first = empty_person("SAME")
        first.update(first_name="A", last_name="B", affiliations=[{"name": "L", "ror_uri": ""}])
        second = empty_person("SAME")
        second.update(first_name="C", last_name="D", affiliations=[{"name": "L", "ror_uri": ""}])
        blocking = _blocking(_blank_document(people=[first, second]))
        self.assertTrue(
            any(issue.get("code") == "ambiguous" for issue in blocking),
            [i["message"] for i in blocking],
        )


# ---------------------------------------------------------------------------
# 6. Specialized-section resolution
# ---------------------------------------------------------------------------
GRID = {
    "gridded_product.grid_resolution.longitudinal_resolution": "0.25 degree",
    "gridded_product.grid_resolution.latitudinal_resolution": "0.25 degree",
    "gridded_product.grid_resolution.vertical_resolution": "10",
    "gridded_product.grid_resolution.temporal_resolution": "Monthly",
}


def _special(values: dict) -> dict:
    return _blank_document(special={"values": dict(values), "arrays": {}})


class SpecializedResolution(unittest.TestCase):
    def _resolve(self, values):
        return xml_serializer.resolve_specialized_section(_special(values))

    def test_selector_and_content_agreeing_resolve_to_that_section(self):
        resolution = self._resolve({**GRID, "specialized_type": "gridded_product"})
        self.assertEqual(resolution.section, "gridded_product")
        self.assertEqual(resolution.conflict, ())

    def test_content_with_an_empty_selector_still_resolves(self):
        """A6: imported content whose selector never got set must not vanish."""
        resolution = self._resolve(GRID)
        self.assertEqual(resolution.section, "gridded_product")
        self.assertEqual(
            len(_export(_special(GRID)).findall("o:gridded_product", NSMAP)), 1
        )

    def test_a_selector_naming_a_different_populated_section_is_a_conflict(self):
        resolution = self._resolve({**GRID, "specialized_type": "field_trial"})
        self.assertEqual(resolution.section, "")
        self.assertEqual(sorted(resolution.conflict), ["field_trial", "gridded_product"])

    def test_that_conflict_blocks_the_export_and_keeps_the_data(self):
        values = {**GRID, "specialized_type": "field_trial"}
        document = _special(values)
        self.assertTrue(any(i.get("code") == "ambiguous" for i in _blocking(document)))
        self.assertEqual(document["special"]["values"], values)

    def test_two_populated_exclusive_sections_block_and_keep_both(self):
        values = {**GRID, "sediment_floor_setting": "River"}
        document = _special(values)
        self.assertTrue(any(i.get("code") == "ambiguous" for i in _blocking(document)))
        self.assertEqual(document["special"]["values"], values)

    def test_a_selected_but_unfilled_section_is_written_and_reported(self):
        document = _special({"specialized_type": "gridded_product"})
        root = _export(document)
        self.assertEqual(len(root.findall("o:gridded_product", NSMAP)), 1)
        reported = {
            issue.get("field_path")
            for issue in validation.validate_document(document)["issues"]
        }
        for path in GRID:
            self.assertIn(path, reported)

    def test_no_selection_and_no_content_writes_no_specialized_block(self):
        root = _export(_special({"specialized_type": ""}))
        for section in xml_serializer.SPECIALIZED_SECTIONS:
            self.assertEqual(root.findall(f"o:{section}", NSMAP), [])

    def test_an_unknown_selector_value_names_no_section(self):
        self.assertEqual(self._resolve({"specialized_type": "not_a_section"}).section, "")

    def test_biological_subjects_are_independent_of_the_choice(self):
        document = _special(
            {
                "specialized_type": "gridded_product",
                **GRID,
                "biological_subjects.0.organism_description": "Mytilus",
            }
        )
        root = _export(document)
        self.assertEqual(
            root.findtext(
                "o:biological_subjects/o:subject/o:organism_description", namespaces=NSMAP
            ),
            "Mytilus",
        )
        self.assertEqual(len(root.findall("o:gridded_product", NSMAP)), 1)


# ---------------------------------------------------------------------------
# 6b. Selected-but-empty Special Sections cards report their own required
# fields, and only those. Regression coverage for the redundant
# `_module_is_present` validation gate removed from `validate_document`: a
# card's applicability and requiredness come from the descriptor's own
# `when`/`requiredWhen` alone, never from whether it happens to hold content.
# ---------------------------------------------------------------------------
# Expected paths are hand-listed from the current editor contract (see
# descriptors/special_sections.py), never derived from the descriptor/index
# machinery under test.
_REQUIRED_WHEN_EMPTY = {
    "gridded_product": frozenset(GRID),
    "sediment_study": frozenset(
        {
            "sediment_floor_setting",
            "sediment_type",
            "sediment_sampling_method",
        }
    ),
    "physiological_response_study": frozenset(
        {
            "physiological_response_study.experiment_description",
            "physiological_response_study.seawater_source",
            "physiological_response_study.seawater_treatment",
            "physiological_response_study.site_description",
            "physiological_response_study.treatment_duration.start_time",
            "physiological_response_study.treatment_duration.end_time",
        }
    ),
    "field_trial": frozenset(
        {
            "field_trial.experiment_description",
            "field_trial.mcdr_pathway",
            "field_trial.phase",
        }
    ),
}


def _special_issues(document: dict) -> list:
    return [
        issue
        for issue in validation.validate_document(document)["issues"]
        if issue["section"] == validation.SECTION_SPECIAL
    ]


class SelectedButEmptySpecialSections(unittest.TestCase):
    def test_each_selected_empty_section_reports_exactly_its_own_required_fields(self):
        for selected, expected_paths in _REQUIRED_WHEN_EMPTY.items():
            with self.subTest(selected):
                document = _special({"specialized_type": selected})
                before = copy.deepcopy(document)

                issues = _special_issues(document)

                self.assertEqual({issue["field_path"] for issue in issues}, expected_paths)
                self.assertEqual(len(issues), len(expected_paths))
                self.assertTrue(all(issue["code"] == "required" for issue in issues))
                self.assertTrue(all(not issue["blocks_export"] for issue in issues))
                # Validation never mutates the document it inspects.
                self.assertEqual(document, before)
                self.assertEqual(
                    len(_export(document).findall(f"o:{selected}", NSMAP)), 1
                )

    def test_no_selection_and_no_content_reports_nothing(self):
        document = _special({"specialized_type": ""})
        self.assertEqual(_special_issues(document), [])

    def test_an_unknown_selector_with_empty_content_reports_nothing(self):
        document = _special({"specialized_type": "not_a_section"})
        self.assertEqual(_special_issues(document), [])
        # And, per the existing resolver contract, names no section.
        self.assertEqual(
            xml_serializer.resolve_specialized_section(document).section, ""
        )

    def test_a_blank_field_trial_permit_placeholder_adds_no_extra_findings(self):
        document = _special(
            {
                "specialized_type": "field_trial",
                "field_trial.permits.0.number": "",
                "field_trial.permits.0.permitting_authority": "",
            }
        )
        document["special"]["arrays"] = {
            "field_trial.permits": {"row_ids": [0], "next_seq": 1}
        }
        issues = _special_issues(document)
        self.assertEqual(
            {issue["field_path"] for issue in issues},
            _REQUIRED_WHEN_EMPTY["field_trial"],
        )
        self.assertFalse(
            any(path.startswith("field_trial.permits") for path in
                (issue["field_path"] for issue in issues))
        )


# ---------------------------------------------------------------------------
# 7. Unsupported content guards
# ---------------------------------------------------------------------------
class UnsupportedContent(unittest.TestCase):
    def test_populated_model_output_blocks_the_export(self):
        blocking = _blocking(_special({"model_name": "MOM6"}))
        self.assertTrue(
            any(issue.get("code") == "unrepresentable" for issue in blocking),
            [i["message"] for i in blocking],
        )

    def test_an_empty_model_output_placeholder_does_not(self):
        blocking = _blocking(_special({"model_name": "   "}))
        self.assertEqual([i for i in blocking if i.get("code") == "unrepresentable"], [])

    def test_the_model_output_dataset_classification_alone_is_permitted(self):
        document = _blank_document(citation={"dataset_data_type": "Model Output"})
        blocking = _blocking(document)
        self.assertEqual([i for i in blocking if i.get("code") == "unrepresentable"], [])
        # And it still serializes.
        self.assertEqual(
            _export(document).findtext("o:dataset_data_type", namespaces=NSMAP),
            "Model Output",
        )


# ---------------------------------------------------------------------------
# 8. Absent vs. explicit values, and the non-blocking diagnostic contract
# ---------------------------------------------------------------------------
class ValuePreservation(unittest.TestCase):
    def _variable(self, values: dict) -> dict:
        return _blank_document(
            variables=[
                {
                    "instance_id": "v1",
                    "xsi_type": "co2_continuous_variable",
                    "values": {"standard_name.term": "fCO2", **values},
                    "arrays": {},
                }
            ]
        )

    def test_an_absent_optional_boolean_stays_absent(self):
        root = _export(self._variable({"reporting_method": "measured"}))
        self.assertEqual(root.findall("o:variables/o:variable/o:atm_co2", NSMAP), [])

    def test_an_explicit_false_is_written_as_false(self):
        root = _export(
            self._variable({"reporting_method": "measured", "atm_co2.measured": False})
        )
        atm = root.find("o:variables/o:variable/o:atm_co2", NSMAP)
        self.assertIsNotNone(atm)
        self.assertEqual(atm.get("measured"), "false")

    def test_an_explicit_zero_is_written_as_zero(self):
        root = _export(
            self._variable(
                {
                    "reporting_method": "measured",
                    "equilibrator.volume": 0,
                    "equilibrator.volume.units": "L",
                }
            )
        )
        volume = root.find("o:variables/o:variable/o:equilibrator/o:volume", NSMAP)
        self.assertEqual(volume.text, "0")
        self.assertEqual(volume.get("units"), "L")

    def test_an_invalid_decimal_is_reported_but_still_downloadable(self):
        document = self._variable(
            {
                "reporting_method": "measured",
                "analysis.gas_detector.accuracy": "1e-6",
                "analysis.gas_detector.accuracy.units": "uatm",
            }
        )
        issues = validation.validate_document(document)["issues"]
        self.assertTrue(any(issue.get("code") == "type" for issue in issues))
        # A lexical error is NOT an export blocker, and the text is preserved.
        self.assertEqual([i for i in _blocking(document) if i.get("code") == "type"], [])
        accuracy = _export(document).find(
            "o:variables/o:variable/o:analysis/o:gas_detector/o:accuracy", NSMAP
        )
        self.assertEqual(accuracy.text, "1e-6")

    def test_correcting_the_value_clears_the_lexical_issue(self):
        document = self._variable(
            {
                "reporting_method": "measured",
                "analysis.gas_detector.accuracy": "0.000001",
                "analysis.gas_detector.accuracy.units": "uatm",
            }
        )
        accuracy_issues = [
            issue
            for issue in validation.validate_document(document)["issues"]
            if (issue.get("field_path") or "").endswith("gas_detector.accuracy")
        ]
        self.assertEqual(accuracy_issues, [])


if __name__ == "__main__":
    unittest.main()
