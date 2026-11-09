"""Regression tests for the pass-5 preservation fixes.

What this pins, and nothing wider:

- a publication row blocks the export whenever the format that is NOT selected
  still holds content, in either direction, for imported and for new rows, while
  a validly preserved imported empty component still exports;
- an imported component whose type has been cleared is reported, not treated as a
  fresh blank placeholder;
- organization descriptions are content: case and internal spacing keep two
  definitions apart, and identifier-only resolution never fills a blank
  description in from another row;
- ORCID affiliation enrichment preserves the metadata ORCID does not supply, and
  an empty or ambiguous response never rewrites or deletes an existing row;
- the deprecated canned DOI/accession routes are gone: an accession reaches the
  network seam and a DOI is simply unsupported;
- the repaired `_snapshot` helper carries imported provenance, so an ordinary
  export of the authoritative fixture still preserves its archive content and the
  references inside it.

Pure only: the shared helpers, the investigators model, the parser, the validator
and the serializer. Nothing here imports `dash`, starts the application, or makes
a network request.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_pass5_preservation -v
"""

import unittest
import urllib.error
from unittest import mock

from backend_dash.domain import organization_fields
from backend_dash.services import import_identity
from backend_dash.models import investigators as investigators_model  # noqa: E402
from backend_dash.services import import_service  # noqa: E402
from backend_dash.domain import reference_fields  # noqa: E402
from backend_dash.services import xml_serializer  # noqa: E402
from backend_dash.domain.mock_data import empty_person  # noqa: E402

# The pass-3 module owns the fixture path and the import/export helpers; reusing
# them keeps ONE definition of "the authoritative record, exported as the app
# exports it" instead of a second setup that could drift from it.
from frontend_dash.tests.test_pass3_preservation import (  # noqa: E402
    FIXTURE,
    NSMAP,
    _affiliation_names,
    _blank_document,
    _blocking,
    _export,
    _normalized_fixture,
    _person_by_name,
    _snapshot,
)

# The second authoritative record used here: three JAMSTEC organizations that
# share one ROR under different names, two of them referenced by one definition.
ORGANIZATION_FIXTURE = FIXTURE.parent / "0108101.xml"

FIELDS = reference_fields


# ---------------------------------------------------------------------------
# 1. A publication never exports with content in the unselected format
# ---------------------------------------------------------------------------
# Each case is `(label, row leaves relative to publications.0, expected problem
# codes)`. The codes are compared as a set: what matters is which finding a stored
# state produces, not the order the resolver happened to append them in.
DOI = "https://doi.org/10.25921/example"
PARTS = FIELDS.PARTS_PATH

PUBLICATION_CASES = (
    (
        "a new description row with the structured arm selected",
        {FIELDS.KIND: FIELDS.KIND_REFERENCE, FIELDS.DESCRIPTION: "Retained text"},
        {"conflict"},
    ),
    (
        "an imported description row switched to the structured arm",
        {
            FIELDS.KIND: FIELDS.KIND_REFERENCE,
            FIELDS.IMPORTED: True,
            FIELDS.DESCRIPTION: "Imported text",
        },
        {"conflict"},
    ),
    (
        "a new component row with the description arm selected",
        {
            FIELDS.KIND: FIELDS.KIND_DESCRIPTION,
            f"{PARTS}.0.{FIELDS.PART_KIND}": FIELDS.PART_DOI,
            f"{PARTS}.0.{FIELDS.VALUE}": DOI,
        },
        {"conflict"},
    ),
    (
        "an imported component row switched to the description arm",
        {
            FIELDS.KIND: FIELDS.KIND_DESCRIPTION,
            FIELDS.IMPORTED: True,
            FIELDS.DESCRIPTION: "Imported text",
            f"{PARTS}.0.{FIELDS.PART_KIND}": FIELDS.PART_DOI,
            f"{PARTS}.0.{FIELDS.VALUE}": DOI,
        },
        {"conflict"},
    ),
    (
        # The loophole closed from the other side: an imported empty `<doi/>` is
        # content to preserve, so selecting the description arm must not quietly
        # drop it.
        "an imported empty component switched to the description arm",
        {
            FIELDS.KIND: FIELDS.KIND_DESCRIPTION,
            FIELDS.IMPORTED: True,
            FIELDS.DESCRIPTION: "Imported text",
            f"{PARTS}.0.{FIELDS.PART_KIND}": FIELDS.PART_DOI,
            f"{PARTS}.0.{FIELDS.IMPORTED}": True,
        },
        {"conflict"},
    ),
    (
        "an imported component whose type has been cleared",
        {
            FIELDS.KIND: FIELDS.KIND_REFERENCE,
            FIELDS.IMPORTED: True,
            f"{PARTS}.0.{FIELDS.PART_KIND}": "",
            f"{PARTS}.0.{FIELDS.IMPORTED}": True,
        },
        {"required"},
    ),
    (
        "a valid imported empty component in the arm that is selected",
        {
            FIELDS.KIND: FIELDS.KIND_REFERENCE,
            FIELDS.IMPORTED: True,
            f"{PARTS}.0.{FIELDS.PART_KIND}": FIELDS.PART_DOI,
            f"{PARTS}.0.{FIELDS.IMPORTED}": True,
        },
        set(),
    ),
    (
        "a description row with the description arm selected",
        {FIELDS.KIND: FIELDS.KIND_DESCRIPTION, FIELDS.DESCRIPTION: "Free text"},
        set(),
    ),
    (
        "a blank format-only row",
        {FIELDS.KIND: FIELDS.KIND_REFERENCE},
        set(),
    ),
)


def _publication_values(row: dict) -> dict:
    """One publication row of citation values, stored at `publications.0`."""
    return {f"publications.0.{key}": value for key, value in row.items()}


def _publication_document(row: dict) -> dict:
    return _blank_document(citation=_publication_values(row))


class PublicationArmCompatibility(unittest.TestCase):
    def test_each_stored_state_produces_the_expected_findings(self):
        for label, row, expected in PUBLICATION_CASES:
            with self.subTest(label):
                resolved = xml_serializer.resolve_publication_row(
                    0, _publication_values(row), {}
                )
                self.assertEqual(
                    {problem["code"] for problem in resolved.problems}, expected
                )

    def test_nothing_is_cleared_converted_or_auto_selected(self):
        for label, row, _expected in PUBLICATION_CASES:
            with self.subTest(label):
                values = _publication_values(row)
                before = dict(values)
                xml_serializer.resolve_publication_row(0, values, {})
                self.assertEqual(values, before)

    def test_a_blank_format_still_reads_as_the_structured_arm(self):
        resolved = xml_serializer.resolve_publication_row(
            0, _publication_values({FIELDS.DESCRIPTION: ""}), {}
        )
        self.assertEqual(resolved.kind, FIELDS.KIND_REFERENCE)
        self.assertEqual(resolved.problems, ())

    def test_a_valid_imported_empty_component_still_exports_its_element(self):
        document = _publication_document(
            {
                FIELDS.KIND: FIELDS.KIND_REFERENCE,
                FIELDS.IMPORTED: True,
                f"{PARTS}.0.{FIELDS.PART_KIND}": FIELDS.PART_DOI,
                f"{PARTS}.0.{FIELDS.IMPORTED}": True,
            }
        )
        self.assertEqual(
            [
                issue
                for issue in _blocking(document)
                if (issue.get("field_path") or "").startswith("publications.")
            ],
            [],
        )
        doi = _export(document).find(
            "o:publications/o:publication/o:reference/o:doi", NSMAP
        )
        self.assertIsNotNone(doi)
        self.assertFalse((doi.text or "").strip())

    def test_preflight_blocks_and_direct_serialization_refuses(self):
        document = _publication_document(
            {FIELDS.KIND: FIELDS.KIND_REFERENCE, FIELDS.DESCRIPTION: "Retained text"}
        )
        self.assertTrue(
            any(issue.get("code") == "conflict" for issue in _blocking(document))
        )
        # The writer is the second gate, not a fallback: it refuses rather than
        # choosing an arm, even when the preflight was skipped.
        with self.assertRaises(ValueError):
            xml_serializer.serialize_ocads_v49(document)

    def test_a_type_cleared_imported_component_blocks_too(self):
        document = _publication_document(
            {
                FIELDS.KIND: FIELDS.KIND_REFERENCE,
                FIELDS.IMPORTED: True,
                f"{PARTS}.0.{FIELDS.PART_KIND}": "",
                f"{PARTS}.0.{FIELDS.IMPORTED}": True,
            }
        )
        self.assertTrue(
            any(issue.get("code") == "required" for issue in _blocking(document))
        )
        with self.assertRaises(ValueError):
            xml_serializer.serialize_ocads_v49(document)


# ---------------------------------------------------------------------------
# 2. Organization descriptions are content, not identifiers
# ---------------------------------------------------------------------------
ROR_A = "https://ror.org/059qg2m13"
ROR_B = "https://ror.org/019r5yk13"


def _candidate(position: int, **fields) -> dict:
    """One planner candidate at an affiliation location, from row fields."""
    return {
        "location": (xml_serializer.LOCATION_AFFILIATION, "ID001", position),
        "row": organization_fields.normalize_organization_row(fields),
    }


def _plan(*rows) -> tuple:
    """`(entries, one reference per given row, conflicts)` from the one planner."""
    candidates = [_candidate(position, **row) for position, row in enumerate(rows)]
    entries, references, conflicts = xml_serializer.plan_organizations(candidates)
    return entries, [references.get(c["location"]) for c in candidates], conflicts


class OrganizationDescriptions(unittest.TestCase):
    def test_a_description_differing_only_in_case_stays_separate(self):
        entries, refs, conflicts = _plan(
            {"name": "Lab", "description": "Measures CO"},
            {"name": "Lab", "description": "Measures Co"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(refs[0], refs[1])
        self.assertEqual(
            sorted(entry["description"] for entry in entries),
            ["Measures CO", "Measures Co"],
        )

    def test_a_description_differing_only_in_internal_spacing_stays_separate(self):
        entries, refs, _conflicts = _plan(
            {"name": "Lab", "description": "Group  A"},
            {"name": "Lab", "description": "Group A"},
        )
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(refs[0], refs[1])

    def test_outer_whitespace_alone_is_still_the_same_description(self):
        entries, refs, _conflicts = _plan(
            {"name": "Lab", "description": "Group A"},
            {"name": "Lab", "description": "  Group A  "},
        )
        self.assertEqual(len(entries), 1)
        self.assertEqual(refs[0], refs[1])

    def test_a_blank_description_is_not_filled_in_by_identifier_resolution(self):
        entries, refs, conflicts = _plan(
            {
                "name": "Institute",
                "identifier_value": ROR_A,
                "identifier_type": "ROR",
                "description": "Populated",
            },
            {"identifier_value": ROR_A, "identifier_type": "ROR"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(refs[0], refs[1])
        unnamed = next(entry for entry in entries if not entry["name"])
        self.assertEqual(unnamed["description"], "")

    def test_a_compatible_unique_identifier_only_row_still_resolves(self):
        entries, refs, conflicts = _plan(
            {"name": "Institute", "identifier_value": ROR_A, "identifier_type": "ROR"},
            {"identifier_value": ROR_A, "identifier_type": "ROR"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(len(entries), 1)
        self.assertEqual(refs[0], refs[1])
        self.assertEqual(entries[0]["name"], "Institute")

    def test_an_equal_populated_description_resolves_without_being_rewritten(self):
        entries, refs, _conflicts = _plan(
            {
                "name": "Institute",
                "identifier_value": ROR_A,
                "identifier_type": "ROR",
                "description": "Shared note",
            },
            {
                "identifier_value": ROR_A,
                "identifier_type": "ROR",
                "description": "Shared note",
            },
        )
        self.assertEqual(len(entries), 1)
        self.assertEqual(refs[0], refs[1])
        self.assertEqual(entries[0]["description"], "Shared note")

    def test_ambiguous_identifier_resolution_never_picks_a_group(self):
        entries, refs, conflicts = _plan(
            {"name": "First", "identifier_value": ROR_A, "identifier_type": "ROR"},
            {"name": "Second", "identifier_value": ROR_A, "identifier_type": "ROR"},
            {"identifier_value": ROR_A, "identifier_type": "ROR"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(len(entries), 3)
        self.assertEqual(len(set(refs)), 3)
        self.assertEqual(
            sorted(entry["name"] for entry in entries), ["", "First", "Second"]
        )

    def test_different_names_sharing_one_ror_stay_separate(self):
        entries, refs, conflicts = _plan(
            {"name": "Parent", "identifier_value": ROR_A, "identifier_type": "ROR"},
            {"name": "Institute", "identifier_value": ROR_A, "identifier_type": "ROR"},
        )
        self.assertEqual(conflicts, [])
        self.assertEqual(len(entries), 2)
        self.assertNotEqual(refs[0], refs[1])

    def test_role_and_comment_never_split_a_definition(self):
        entries, refs, _conflicts = _plan(
            {
                "name": "Lab",
                "identifier_value": ROR_B,
                "identifier_type": "ROR",
                "role": "Host",
                "comment": "one",
            },
            {
                "name": "Lab",
                "identifier_value": ROR_B,
                "identifier_type": "ROR",
                "role": "Funder",
                "comment": "two",
            },
        )
        self.assertEqual(len(entries), 1)
        self.assertEqual(refs[0], refs[1])


class JamstecFixtureOrganizations(unittest.TestCase):
    """The authoritative 0108101 record: three JAMSTEC names under one ROR."""

    @classmethod
    def setUpClass(cls):
        parsed = import_service.parse_ocads_document(
            ORGANIZATION_FIXTURE.read_text(encoding="utf-8")
        )
        normalized = import_identity.normalize_document(parsed)
        assert normalized.ok, normalized.summary()
        cls.root = _export(_snapshot(normalized.document))

    def _reference_ids(self, last: str) -> list:
        person = _person_by_name(self.root, last)
        return [
            reference.get("object_id")
            for reference in person.findall("o:organization", NSMAP)
        ]

    def test_the_three_jamstec_definitions_remain_separate(self):
        ids = {
            last: self._reference_ids(last)[0]
            for last in ("Murata", "Watanabe", "Fukasawa")
        }
        self.assertEqual(len(set(ids.values())), 3)

    def test_fukasawa_and_uchida_share_the_same_definition(self):
        self.assertEqual(self._reference_ids("Fukasawa"), self._reference_ids("Uchida"))

    def test_each_person_keeps_their_own_organization_name(self):
        self.assertEqual(
            _affiliation_names(self.root, _person_by_name(self.root, "Murata")),
            ["Research Institute for Global Change (RIGC)"],
        )
        self.assertEqual(
            _affiliation_names(self.root, _person_by_name(self.root, "Watanabe")),
            ["JAMSTEC; Mutsu Institute for Oceanography (MIO)"],
        )
        for last in ("Fukasawa", "Uchida"):
            self.assertEqual(
                _affiliation_names(self.root, _person_by_name(self.root, last)),
                ["Japan Agency for Marine-Earth Science and Technology (JAMSTEC)"],
            )


# ---------------------------------------------------------------------------
# 3. ORCID affiliation enrichment preserves what ORCID does not supply
# ---------------------------------------------------------------------------
EXISTING = {
    "name": "Lamont Lab",
    "identifier_value": ROR_A,
    "identifier_type": "ROR",
    "description": "Local note",
    "role": "Host",
    "comment": "Primary appointment",
    organization_fields.IMPORTED: True,
}


def _person_with(*affiliations) -> dict:
    person = empty_person("ID001")
    person["affiliations"] = [dict(row) for row in affiliations]
    return person


def _row(**fields) -> dict:
    return organization_fields.normalize_organization_row(fields)


class OrcidAffiliationEnrichment(unittest.TestCase):
    def test_unsupplied_metadata_and_the_presence_marker_survive(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING),
            {"affiliations": [{"name": "Lamont Lab", "ror_uri": ROR_A}]},
        )
        self.assertEqual(len(updated["affiliations"]), 1)
        merged = updated["affiliations"][0]
        self.assertEqual(merged["description"], "Local note")
        self.assertEqual(merged["role"], "Host")
        self.assertEqual(merged["comment"], "Primary appointment")
        self.assertTrue(merged[organization_fields.IMPORTED])
        self.assertEqual(merged["identifier_type"], "ROR")

    def test_an_explicitly_supplied_annotation_is_applied(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING),
            {
                "affiliations": [
                    {
                        "name": "Lamont Lab",
                        "ror_uri": ROR_A,
                        "role": "Employment",
                        "description": "",
                    }
                ]
            },
        )
        merged = updated["affiliations"][0]
        self.assertEqual(merged["role"], "Employment")
        # Supplied-and-empty legitimately clears; absent still does not.
        self.assertEqual(merged["description"], "")
        self.assertEqual(merged["comment"], "Primary appointment")

    def test_an_ambiguous_match_leaves_existing_rows_untouched(self):
        updated = investigators_model.apply_orcid(
            _person_with({**EXISTING, "comment": "one"}, {**EXISTING, "comment": "two"}),
            {"affiliations": [{"name": "Lamont Lab", "ror_uri": ROR_A}]},
        )
        self.assertEqual(len(updated["affiliations"]), 3)
        self.assertEqual(updated["affiliations"][0]["comment"], "one")
        self.assertEqual(updated["affiliations"][1]["comment"], "two")
        self.assertEqual(updated["affiliations"][2]["comment"], "")

    def test_an_existing_row_the_response_omits_is_kept_and_new_ones_append(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING),
            {"affiliations": [{"name": "Other Institute", "ror_uri": ROR_B}]},
        )
        self.assertEqual(
            [row["name"] for row in updated["affiliations"]],
            ["Lamont Lab", "Other Institute"],
        )
        self.assertEqual(updated["affiliations"][0]["comment"], "Primary appointment")

    def test_a_blank_placeholder_response_changes_nothing(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING), {"affiliations": [{"name": "", "ror_uri": ""}]}
        )
        self.assertEqual(updated["affiliations"], [_row(**EXISTING)])

    def test_an_incoming_row_with_no_name_is_appended_not_matched(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING), {"affiliations": [{"ror_uri": ROR_A}]}
        )
        self.assertEqual(len(updated["affiliations"]), 2)
        self.assertEqual(updated["affiliations"][0]["name"], "Lamont Lab")
        self.assertEqual(updated["affiliations"][1]["name"], "")

    def test_a_record_without_affiliations_leaves_them_alone(self):
        updated = investigators_model.apply_orcid(
            _person_with(EXISTING), {"first_name": "Alex"}
        )
        self.assertEqual(updated["affiliations"], [dict(EXISTING)])
        self.assertEqual(updated["first_name"], "Alex")

    def test_no_record_applies_nothing(self):
        person = _person_with(EXISTING)
        self.assertEqual(investigators_model.apply_orcid(person, None), person)


# ---------------------------------------------------------------------------
# 4. The deprecated canned DOI/accession routes are gone
# ---------------------------------------------------------------------------
class LookupSeams(unittest.TestCase):
    def test_the_canned_maps_no_longer_exist(self):
        for name in ("_MOCK_ACCESSIONS", "_MOCK_DOIS", "_load_sample", "_SAMPLE_DIR"):
            self.assertFalse(hasattr(import_service, name), name)

    def test_a_deprecated_accession_reaches_the_network_seam(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("blocked")
        ) as opened:
            self.assertIsNone(import_service.fetch_xml_by_accession("0242068"))
        self.assertEqual(opened.call_count, 1)
        self.assertEqual(
            opened.call_args[0][0].full_url,
            import_service.NCEI_XML_BASE_URL.format(accn="0242068"),
        )

    def test_accession_normalization_still_zero_pads(self):
        with mock.patch(
            "urllib.request.urlopen", side_effect=urllib.error.URLError("blocked")
        ) as opened:
            import_service.fetch_xml_by_accession(" 183 ")
        self.assertEqual(
            opened.call_args[0][0].full_url,
            import_service.NCEI_XML_BASE_URL.format(accn="0000183"),
        )

    def test_an_empty_accession_never_reaches_the_network(self):
        with mock.patch("urllib.request.urlopen") as opened:
            self.assertIsNone(import_service.fetch_xml_by_accession("   "))
        opened.assert_not_called()

    def test_doi_lookup_is_unsupported_without_network_or_file_access(self):
        with mock.patch("urllib.request.urlopen") as opened:
            for value in (
                "10.25921/8bs1-0q97",
                "https://doi.org/10.25921/tggy-x849",
                "",
            ):
                self.assertIsNone(import_service.fetch_xml_by_doi(value))
        opened.assert_not_called()


# ---------------------------------------------------------------------------
# 5. The repaired snapshot helper still preserves the archive
# ---------------------------------------------------------------------------
class RepairedSnapshotPreservesTheArchive(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _parsed, normalized = _normalized_fixture()
        assert normalized.ok, normalized.summary()
        cls.snapshot = _snapshot(normalized.document)
        cls.root = _export(cls.snapshot)

    def test_the_snapshot_carries_the_imported_provenance(self):
        self.assertIsNotNone(self.snapshot.get("provenance"))

    def test_the_export_is_not_blocked(self):
        self.assertEqual(_blocking(self.snapshot), [])

    def test_the_archival_info_survives_an_ordinary_export(self):
        info = self.root.find("o:archival_info", NSMAP)
        self.assertIsNotNone(info)
        self.assertEqual(info.findtext("o:archival_id", namespaces=NSMAP), "0000183")

    def test_the_version_history_keeps_both_events(self):
        history = self.root.find("o:archival_info/o:version_history", NSMAP)
        self.assertIsNotNone(history)
        self.assertEqual(
            [el.get("version") for el in history.findall("o:revision", NSMAP)], ["1.1"]
        )
        self.assertEqual(
            history.findtext("o:submission/o:submission_date", namespaces=NSMAP),
            "2001-04-16",
        )

    def test_the_historical_submitter_reference_still_resolves(self):
        reference = self.root.find(
            "o:archival_info/o:version_history/o:submission/o:submitted_by", NSMAP
        )
        self.assertIsNotNone(reference)
        defined = {
            person.get("object_id")
            for person in self.root.findall("o:people/o:person", NSMAP)
        }
        self.assertIn(reference.get("object_id"), defined)

    def test_the_archive_specific_content_survives(self):
        self.assertEqual(
            self.root.findtext("o:archive_specific_content/o:image", namespaces=NSMAP),
            "/Images/nceilogo-banner.png",
        )

    def test_no_root_submission_event_is_manufactured(self):
        self.assertEqual(self.root.findall("o:initial_submission", NSMAP), [])
        self.assertEqual(self.root.findall("o:revision", NSMAP), [])


if __name__ == "__main__":
    unittest.main()
