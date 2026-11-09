"""Offline tests for the committed-store <-> stored-content codec.

Pure: synthetic fixtures only; no XML files, no database, no Dash.

Run from the repository root:

    python -m unittest backend_dash.tests.test_dataset_codec -v
"""

import copy
import unittest

from backend_dash.domain import dataset_codec
from backend_dash.models import dataset as dataset_model

Error = dataset_model.DatasetValidationError


def empty_snapshot() -> dict:
    return {
        "people": {"people": [], "next_seq": 1},
        "cited_authors": {"authors": []},
        "citation": {},
        "citation_arrays": {},
        "variables": {"variables": [], "next_seq": 1},
        "variable_values": {},
        "variable_arrays": {},
        "special_values": {},
        "extensions_arrays": {},
        "provenance": None,
    }


def person(object_id: str, first: str, last: str) -> dict:
    return {
        "object_id": object_id,
        "first_name": first,
        "last_name": last,
        "suffix": "",
        "affiliations": [
            {
                "name": "Example Institute",
                "identifier": "https://ror.org/000000000",
                "pid_type": "ROR",
                "description": "",
                "role": "host",
                "comment": "",
            }
        ],
        "researcher_ids": [{"type": "ORCID", "value": "0000-0000-0000-0000"}],
        "links": [{"kind": "url", "uri": "https://example.org"}],
        "roles": ["Investigator", "Author"],
        "dataset_contact_role": "",
        "dataset_contact_comment": "",
        "unknown_future_key": {"nested": [1, None]},
    }


def populated_snapshot() -> dict:
    snap = empty_snapshot()
    snap["people"] = {
        "people": [person("ID001", "Ada", "Lovelace"), person("ID002", "Alan", "Turing")],
        "next_seq": 3,
    }
    # Author order differs from people order; one omits role/comment; one is
    # unresolved and one is a duplicate. All are preserved for later validation.
    snap["cited_authors"] = {
        "authors": [
            {"object_id": "ID002", "role": "Author", "comment": "lead"},
            {"object_id": "ID001"},
            {"object_id": "ID099", "role": "Author", "comment": ""},
            {"object_id": "ID002", "role": "Author", "comment": ""},
        ]
    }
    snap["citation"] = {
        "dataset_title": "Example dataset",
        "publications.4.description": "First",
        "publications.1.description": "Second",
        "publications.4.reference.parts.2.doi": "10.0000/example",
        "path_unknown_to_descriptors": "kept",
    }
    snap["citation_arrays"] = {
        "publications": {"row_ids": [4, 1], "next_seq": 8},
        "publications.4.reference.parts": {"row_ids": [2, 0], "next_seq": 5},
    }
    snap["variables"] = {
        "variables": [
            {"instance_id": "v3", "xsi_type": "DIC"},
            {"instance_id": "v1", "xsi_type": "DIC"},
        ],
        "next_seq": 4,
    }
    snap["variable_values"] = {
        "v1": {"full_variable_name": "DIC A", "standard_gases.0.concentration": "300"},
        "v3": {"full_variable_name": "DIC B", "units": "µmol/kg"},
    }
    snap["variable_arrays"] = {
        "v1": {"standard_gases": {"row_ids": [0], "next_seq": 1}},
        "v3": {},
    }
    snap["special_values"] = {
        "sediment.sediment_type": "mud",
        "field_trial.permits.0.permit_id": "P-1",
    }
    snap["extensions_arrays"] = {"field_trial.permits": {"row_ids": [0], "next_seq": 2}}
    snap["provenance"] = {
        "schema_version": 2,
        "archival_info": '<archival_info primary="true"><x>1</x></archival_info>',
        "archive_specific_content": None,
        "root_candidates": [{"tag": "archival_info", "xml": "<archival_info/>"}],
        "definitions": [{"kind": "Person", "id": "P1", "xml": "<person><name/></person>"}],
    }
    return snap


class RoundTrip(unittest.TestCase):
    def test_empty_snapshot_round_trips(self):
        snap = empty_snapshot()
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(content, dataset_model.empty_content())
        self.assertEqual(dataset_codec.decode_content(content), snap)

    def test_populated_snapshot_round_trips_exactly(self):
        # Every variable has both buckets and every row group a counter, so
        # neither normalization applies and the round trip is exact.
        snap = populated_snapshot()
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(dataset_codec.decode_content(content), snap)

    def test_populated_content_shape_and_order(self):
        content = dataset_codec.encode_committed(populated_snapshot())
        self.assertEqual(
            [p["object_id"] for p in content["people"]["items"]], ["ID001", "ID002"]
        )
        self.assertEqual(content["people"]["next_seq"], 3)
        self.assertEqual(
            content["cited_authors"],
            [
                {"object_id": "ID002", "role": "Author", "comment": "lead"},
                {"object_id": "ID001"},
                {"object_id": "ID099", "role": "Author", "comment": ""},
                {"object_id": "ID002", "role": "Author", "comment": ""},
            ],
        )
        self.assertEqual(
            [f["path"] for f in content["citation"]["fields"]],
            [
                "dataset_title",
                "publications.4.description",
                "publications.1.description",
                "publications.4.reference.parts.2.doi",
                "path_unknown_to_descriptors",
            ],
        )
        self.assertEqual(
            content["citation"]["rows"],
            [
                {"path": "publications", "row_ids": [4, 1], "next_seq": 8},
                {"path": "publications.4.reference.parts", "row_ids": [2, 0], "next_seq": 5},
            ],
        )
        items = content["variables"]["items"]
        self.assertEqual([v["instance_id"] for v in items], ["v3", "v1"])
        self.assertEqual([v["xsi_type"] for v in items], ["DIC", "DIC"])
        self.assertEqual(
            items[0]["fields"],
            [
                {"path": "full_variable_name", "value": "DIC B"},
                {"path": "units", "value": "µmol/kg"},
            ],
        )
        self.assertEqual(items[0]["rows"], [])
        self.assertEqual(
            items[1]["rows"], [{"path": "standard_gases", "row_ids": [0], "next_seq": 1}]
        )
        self.assertEqual(content["variables"]["next_seq"], 4)
        self.assertEqual(
            content["special"]["rows"],
            [{"path": "field_trial.permits", "row_ids": [0], "next_seq": 2}],
        )
        self.assertEqual(content["provenance"], populated_snapshot()["provenance"])


class ValuePreservation(unittest.TestCase):
    def test_falsy_and_nested_values_keep_their_types(self):
        snap = empty_snapshot()
        snap["citation"] = {
            "flag": False,
            "zero": 0,
            "blank": "",
            "none": None,
            "empty_list": [],
            "empty_dict": {},
            "nested": {"a": {"b": [1, 2.5, None, True]}},
        }
        decoded = dataset_codec.decode_content(dataset_codec.encode_committed(snap))
        self.assertEqual(decoded["citation"], snap["citation"])
        self.assertIs(decoded["citation"]["flag"], False)
        self.assertIs(type(decoded["citation"]["zero"]), int)
        self.assertEqual(decoded["citation"]["blank"], "")
        self.assertIsNone(decoded["citation"]["none"])
        self.assertEqual(decoded["citation"]["empty_list"], [])
        self.assertEqual(decoded["citation"]["empty_dict"], {})

    def test_explicit_empty_row_group_differs_from_absent(self):
        snap = empty_snapshot()
        snap["citation_arrays"] = {"publications": {"row_ids": [], "next_seq": 0}}
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(
            content["citation"]["rows"], [{"path": "publications", "row_ids": [], "next_seq": 0}]
        )
        decoded = dataset_codec.decode_content(content)
        self.assertEqual(
            decoded["citation_arrays"], {"publications": {"row_ids": [], "next_seq": 0}}
        )
        self.assertNotIn("keywords", decoded["citation_arrays"])
        # No row group is inferred from dotted field paths.
        snap = empty_snapshot()
        snap["citation"] = {"keywords.3.term": "carbon"}
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(content["citation"]["rows"], [])


class RowCounters(unittest.TestCase):
    def test_supplied_counters_kept_and_missing_ones_derived(self):
        snap = empty_snapshot()
        snap["citation_arrays"] = {
            "kept": {"row_ids": [4, 1], "next_seq": 8},
            "kept_zero": {"row_ids": [], "next_seq": 0},
            "derived": {"row_ids": [4, 1]},
            "derived_empty": {"row_ids": []},
        }
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(
            content["citation"]["rows"],
            [
                {"path": "kept", "row_ids": [4, 1], "next_seq": 8},
                {"path": "kept_zero", "row_ids": [], "next_seq": 0},
                {"path": "derived", "row_ids": [4, 1], "next_seq": 5},
                {"path": "derived_empty", "row_ids": [], "next_seq": 0},
            ],
        )
        # Normalization 1: only the missing counters change on the way back.
        expected = copy.deepcopy(snap["citation_arrays"])
        expected["derived"]["next_seq"] = 5
        expected["derived_empty"]["next_seq"] = 0
        self.assertEqual(dataset_codec.decode_content(content)["citation_arrays"], expected)

    def test_invalid_supplied_counter_is_rejected_not_replaced(self):
        for bad in (True, -1, "3", None):
            snap = empty_snapshot()
            snap["citation_arrays"] = {"publications": {"row_ids": [0], "next_seq": bad}}
            with self.subTest(next_seq=bad), self.assertRaises(Error):
                dataset_codec.encode_committed(snap)


class VariableBuckets(unittest.TestCase):
    def test_missing_buckets_decode_as_empty(self):
        snap = empty_snapshot()
        snap["variables"] = {
            "variables": [
                {"instance_id": "v1", "xsi_type": "pH"},
                {"instance_id": "v2", "xsi_type": "some_future_type"},
            ],
            "next_seq": 3,
        }
        snap["variable_values"] = {"v1": {"units": "total scale"}}
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(content["variables"]["items"][1]["fields"], [])
        self.assertEqual(content["variables"]["items"][1]["rows"], [])
        # Normalization 2: every registered variable gets both buckets.
        expected = copy.deepcopy(snap)
        expected["variable_values"]["v2"] = {}
        expected["variable_arrays"] = {"v1": {}, "v2": {}}
        self.assertEqual(dataset_codec.decode_content(content), expected)


class CommittedOnly(unittest.TestCase):
    def test_drafts_and_ui_state_are_ignored(self):
        snap = empty_snapshot()
        snap["citation"] = {"dataset_title": "Saved title"}
        snap.update({
            "citation_draft": {"dataset_title": "Unsaved title"},
            "citation_arrays_draft": {"publications": {"row_ids": [9], "next_seq": 10}},
            "person_drafts": {"ID001": {"object_id": "ID001", "first_name": "Draft"}},
            "variable_drafts": {"v1": {"units": "draft"}},
            "variable_array_drafts": {"v1": {}},
            "special_draft": {"sediment.sediment_type": "draft"},
            "extensions_arrays_draft": {},
            "cited_authors_draft": {"authors": [{"object_id": "ID777"}]},
            "active_person": "ID001",
            "active_variable": "v1",
            "validated_people": ["ID001"],
            "dataset_file": "upload.xml",
        })
        before = copy.deepcopy(snap)
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(snap, before)
        self.assertEqual(
            content["citation"]["fields"], [{"path": "dataset_title", "value": "Saved title"}]
        )
        self.assertEqual(content["citation"]["rows"], [])
        self.assertEqual(content["cited_authors"], [])
        self.assertEqual(content["people"]["items"], [])
        self.assertEqual(content["special"]["fields"], [])
        self.assertEqual(set(content), set(dataset_model.empty_content()))
        decoded = dataset_codec.decode_content(content)
        self.assertEqual(set(decoded), set(dataset_codec.COMMITTED_KEYS))
        self.assertEqual(decoded["citation"], {"dataset_title": "Saved title"})


class Independence(unittest.TestCase):
    def test_encode_neither_mutates_nor_aliases(self):
        snap = populated_snapshot()
        before = copy.deepcopy(snap)
        content = dataset_codec.encode_committed(snap)
        self.assertEqual(snap, before)
        frozen = copy.deepcopy(content)

        # Mutating the output leaves the input unchanged...
        content["people"]["items"][0]["affiliations"][0]["name"] = "changed"
        content["citation"]["fields"][0]["value"] = "changed"
        content["citation"]["rows"][0]["row_ids"].append(99)
        content["provenance"]["definitions"][0]["xml"] = "changed"
        content["cited_authors"][1]["role"] = "added"
        self.assertEqual(snap, before)

        # ...and mutating the input leaves a fresh output unchanged.
        content = dataset_codec.encode_committed(snap)
        snap["people"]["people"][1]["researcher_ids"][0]["value"] = "changed"
        snap["variable_values"]["v1"]["full_variable_name"] = "changed"
        snap["citation_arrays"]["publications"]["row_ids"].append(99)
        snap["provenance"]["root_candidates"][0]["xml"] = "changed"
        self.assertEqual(content, frozen)

    def test_decode_neither_mutates_nor_aliases(self):
        content = dataset_codec.encode_committed(populated_snapshot())
        content["citation"]["fields"].append({"path": "nested", "value": {"a": [1, 2]}})
        before = copy.deepcopy(content)
        decoded = dataset_codec.decode_content(content)
        self.assertEqual(content, before)
        frozen = copy.deepcopy(decoded)

        decoded["people"]["people"][0]["affiliations"][0]["name"] = "changed"
        decoded["citation"]["nested"]["a"].append(3)
        decoded["citation_arrays"]["publications"]["row_ids"].append(99)
        decoded["variable_values"]["v3"]["units"] = "changed"
        decoded["provenance"]["definitions"][0]["xml"] = "changed"
        decoded["cited_authors"]["authors"][1]["role"] = "added"
        self.assertEqual(content, before)

        decoded = dataset_codec.decode_content(content)
        content["people"]["items"][1]["links"][0]["uri"] = "changed"
        content["citation"]["fields"][-1]["value"]["a"].append(3)
        content["variables"]["items"][0]["rows"].append(
            {"path": "x", "row_ids": [], "next_seq": 0}
        )
        content["provenance"]["archival_info"] = "changed"
        self.assertEqual(decoded, frozen)


class StoredContentRejection(unittest.TestCase):
    def test_duplicate_field_path_is_rejected_before_decoding(self):
        content = dataset_model.empty_content()
        content["citation"]["fields"] = [
            {"path": "dataset_title", "value": "A"},
            {"path": "dataset_title", "value": "B"},
        ]
        with self.assertRaises(Error) as caught:
            dataset_codec.decode_content(content)
        self.assertIn("citation.fields[1].path", str(caught.exception))
        self.assertNotIn("B", caught.exception.problem)

    def test_duplicate_row_path_is_rejected_before_decoding(self):
        content = dataset_model.empty_content()
        content["variables"] = {
            "items": [
                {
                    "instance_id": "v1",
                    "xsi_type": "TALK",
                    "fields": [],
                    "rows": [
                        {"path": "standard_gases", "row_ids": [0], "next_seq": 1},
                        {"path": "standard_gases", "row_ids": [1], "next_seq": 2},
                    ],
                }
            ],
            "next_seq": 2,
        }
        with self.assertRaises(Error) as caught:
            dataset_codec.decode_content(content)
        self.assertIn("variables.items[0].rows[1].path", str(caught.exception))


class SnapshotRejection(unittest.TestCase):
    def assert_rejected(self, snap, location):
        before = copy.deepcopy(snap)
        with self.assertRaises(Error) as caught:
            dataset_codec.encode_committed(snap)
        self.assertIn(location, str(caught.exception))
        self.assertEqual(snap, before)

    def test_orphan_variable_buckets(self):
        snap = empty_snapshot()
        snap["variables"] = {"variables": [{"instance_id": "v1", "xsi_type": "DIC"}], "next_seq": 2}
        snap["variable_values"] = {"v1": {}, "v9": {"units": "x"}}
        self.assert_rejected(snap, "variable_values.v9")
        snap["variable_values"] = {}
        snap["variable_arrays"] = {"v8": {}}
        self.assert_rejected(snap, "variable_arrays.v8")

    def test_malformed_row_groups(self):
        snap = empty_snapshot()
        snap["citation_arrays"] = {"publications": {"row_ids": "4,1", "next_seq": 8}}
        self.assert_rejected(snap, "citation_arrays.publications.row_ids")
        snap["citation_arrays"] = {"publications": {"row_ids": [0, True]}}
        self.assert_rejected(snap, "citation_arrays.publications.row_ids[1]")
        snap["citation_arrays"] = {"publications": {"row_ids": [-1]}}
        self.assert_rejected(snap, "citation_arrays.publications.row_ids[0]")
        snap["citation_arrays"] = {"publications": {"row_ids": [0], "next_seq": 1, "extra": 1}}
        self.assert_rejected(snap, "citation_arrays.publications")
        snap["citation_arrays"] = {"publications": [0, 1]}
        self.assert_rejected(snap, "citation_arrays.publications")

    def test_missing_or_malformed_committed_stores(self):
        snap = empty_snapshot()
        del snap["provenance"]
        self.assert_rejected(snap, "snapshot")
        for key, bad in (
            ("citation", None),
            ("special_values", []),
            ("people", {"people": []}),
            ("people", {"people": [], "next_seq": 1, "active": "ID001"}),
            ("cited_authors", {"authors": None}),
            ("variables", {"variables": [{"instance_id": "v1"}], "next_seq": 2}),
            ("variables", {"variables": [{"instance_id": "v1", "xsi_type": "DIC", "x": 1}],
                           "next_seq": 2}),
            ("provenance", "<archival_info/>"),
        ):
            snap = empty_snapshot()
            snap[key] = bad
            with self.subTest(key=key, bad=bad):
                self.assert_rejected(snap, key)

    def test_unsupported_values_are_rejected_not_coerced(self):
        for bad in (float("nan"), (1, 2), {1, 2}, b"x"):
            snap = empty_snapshot()
            snap["special_values"] = {"sediment.depth": bad}
            with self.subTest(value=bad), self.assertRaises(Error):
                dataset_codec.encode_committed(snap)

    def test_duplicate_person_ids_are_rejected_by_the_model(self):
        snap = empty_snapshot()
        snap["people"] = {
            "people": [person("ID001", "A", "B"), person("ID001", "C", "D")],
            "next_seq": 2,
        }
        self.assert_rejected(snap, "people.items[1].object_id")


if __name__ == "__main__":
    unittest.main()
