"""Regression tests for the two confirmed UI/state defects in this pass.

What this pins:

- the Dataset Information toast sink is mounted exactly once, in the PERSISTENT
  app shell, and no longer in the routed citation layout, so no shared header
  control's callback can declare a browser-side Output that is absent on some tab;
- `finalize_snapshot_for_switch` separates COMMITTING prepared editor state from
  REPORTING a metadata edit: materializing row structure that was only inferred
  from imported value indices, recording untouched placeholder controls,
  respelling a blank value and advancing an allocation counter are not edits,
  while a real value change, a reorder, a deletion and a nested-component change
  all still are.

Mostly pure: the state tests touch only `shared/dataset_state.py`,
`shared/form_state.py` and the section models. The one shell-mounting test has to
build the real layout, so it imports `dash`; it skips itself if the UI
dependencies are unavailable rather than failing for the wrong reason. Nothing
here starts the application or makes a network request.

Run from the repository root:

    python -m unittest frontend_dash.tests.test_switch_autosave -v
"""

import copy
import unittest

from backend_dash.domain import form_state
from frontend_dash.shared import dataset_state, ids  # noqa: E402

TITLE = "dataset_title"
PUBLICATIONS = "publications"
PARTS_0 = "publications.0.reference.parts"


# ---------------------------------------------------------------------------
# Shared snapshot helpers
# ---------------------------------------------------------------------------
# An imported record: four publication rows whose structure was never recorded,
# so the renderer infers the rows from the value indices alone.
IMPORTED_CITATION = {
    TITLE: "Carbon dataset",
    "publications.0.kind": "reference",
    "publications.0.imported": True,
    "publications.0.reference.parts.0.kind": "doi",
    "publications.0.reference.parts.0.value": "https://doi.org/10.25921/a",
    "publications.0.reference.parts.0.imported": True,
    "publications.1.kind": "description",
    "publications.1.imported": True,
    "publications.1.description": "Free text",
    "publications.2.kind": "reference",
    "publications.2.imported": True,
    "publications.2.reference.parts.0.kind": "citation",
    "publications.2.reference.parts.0.value": "Someone et al., 2016",
    "publications.2.reference.parts.0.imported": True,
    "publications.3.kind": "reference",
    "publications.3.imported": True,
    # An imported EMPTY component: its `<doi/>` element is real and must survive.
    "publications.3.reference.parts.0.kind": "doi",
    "publications.3.reference.parts.0.imported": True,
}

# What an untouched capture of that form records: the same values, plus the row
# structure now written out explicitly, with its allocation counters.
CAPTURED_ARRAYS = {
    PUBLICATIONS: {"row_ids": [0, 1, 2, 3], "next_seq": 4},
    "publications.0.reference.parts": {"row_ids": [0], "next_seq": 1},
    "publications.2.reference.parts": {"row_ids": [0], "next_seq": 1},
    "publications.3.reference.parts": {"row_ids": [0], "next_seq": 1},
}


def _snapshot(**overrides) -> dict:
    """A minimal but realistically shaped dataset snapshot."""
    snapshot = {
        "people": {"people": [], "next_seq": 1},
        "person_drafts": {},
        "cited_authors": {"authors": []},
        "cited_authors_draft": None,
        "citation": {},
        "citation_draft": None,
        "citation_arrays": {},
        "citation_arrays_draft": None,
        "variables": {"variables": [], "next_seq": 1},
        "variable_values": {},
        "variable_drafts": {},
        "variable_arrays": {},
        "variable_array_drafts": {},
        "special_values": {},
        "special_draft": None,
        "extensions_arrays": {},
        "extensions_arrays_draft": None,
        "provenance": None,
        "dataset_file": None,
    }
    snapshot.update(overrides)
    return snapshot


def _imported_then_captured(values=None, arrays=None) -> dict:
    """The imported dataset with an ordinary, untouched capture sitting on top."""
    return _snapshot(
        citation=copy.deepcopy(IMPORTED_CITATION),
        citation_arrays={},
        citation_draft=copy.deepcopy(values if values is not None else IMPORTED_CITATION),
        citation_arrays_draft=copy.deepcopy(arrays if arrays is not None else CAPTURED_ARRAYS),
    )


# ---------------------------------------------------------------------------
# 1. The citation toast sink lives in the persistent shell
# ---------------------------------------------------------------------------
def _walk(component):
    """Every component in a Dash tree, the root included."""
    yield component
    children = getattr(component, "children", None)
    if children is None:
        return
    if not isinstance(children, (list, tuple)):
        children = [children]
    for child in children:
        if hasattr(child, "children") or hasattr(child, "id"):
            yield from _walk(child)


def _count_id(component, component_id: str) -> int:
    return sum(1 for node in _walk(component) if getattr(node, "id", None) == component_id)


class CitationNotificationMounting(unittest.TestCase):
    """The shell-owned notification sinks stay mounted once, whatever section is routed in."""

    @classmethod
    def setUpClass(cls):
        try:
            from frontend_dash.sections.citation import citation as citation_section
            from frontend_dash import layout

            cls.shell = layout.app_layout()
            cls.citation_layout = citation_section.layout()
        except Exception as exc:  # pragma: no cover - UI deps absent
            raise unittest.SkipTest(f"UI dependencies unavailable: {exc}")

    def test_the_sink_is_mounted_once_in_the_persistent_shell(self):
        self.assertEqual(_count_id(self.shell, ids.CITATION_NOTIFICATIONS), 1)

    def test_the_routed_citation_layout_no_longer_mounts_it(self):
        self.assertEqual(_count_id(self.citation_layout, ids.CITATION_NOTIFICATIONS), 0)

    def test_the_citation_content_mount_is_still_section_local(self):
        self.assertEqual(_count_id(self.citation_layout, ids.CITATION_CONTENT), 1)
        self.assertEqual(_count_id(self.shell, ids.CITATION_CONTENT), 0)

    def test_the_other_shell_sinks_are_still_mounted_once_each(self):
        for sink in (ids.NOTIFICATIONS, ids.DATASET_NOTIFICATIONS):
            self.assertEqual(_count_id(self.shell, sink), 1, sink)


# ---------------------------------------------------------------------------
# 2. The shared comparison policy
# ---------------------------------------------------------------------------
def _equivalent(committed_values, committed_arrays, working_values, working_arrays) -> bool:
    return form_state.equivalent_editor_state(
        committed_values=committed_values,
        committed_arrays=committed_arrays,
        working_values=working_values,
        working_arrays=working_arrays,
    )


class EquivalentEditorState(unittest.TestCase):
    def test_inferred_and_explicit_structure_over_the_same_rows_agree(self):
        self.assertTrue(
            _equivalent(IMPORTED_CITATION, {}, IMPORTED_CITATION, CAPTURED_ARRAYS)
        )

    def test_a_counter_only_difference_is_not_a_change(self):
        working = {PUBLICATIONS: {"row_ids": [0, 1, 2, 3], "next_seq": 99}}
        self.assertTrue(
            _equivalent(
                IMPORTED_CITATION,
                {PUBLICATIONS: {"row_ids": [0, 1, 2, 3], "next_seq": 4}},
                IMPORTED_CITATION,
                working,
            )
        )

    def test_an_untouched_placeholder_row_is_not_a_change(self):
        # The renderer mounts one blank keyword row; capture writes it down.
        working = {**IMPORTED_CITATION, "keywords.0.keyword": ""}
        arrays = {**CAPTURED_ARRAYS, "keywords": {"row_ids": [0], "next_seq": 1}}
        self.assertTrue(_equivalent(IMPORTED_CITATION, {}, working, arrays))

    def test_a_blank_respelling_is_not_a_change(self):
        self.assertTrue(
            _equivalent({"a": None, "b": ""}, {}, {"a": "", "b": "   ", "c": None}, {})
        )

    def test_a_real_scalar_edit_is_a_change(self):
        working = {**IMPORTED_CITATION, TITLE: "Carbon dataset (revised)"}
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, working, CAPTURED_ARRAYS))

    def test_case_and_internal_whitespace_are_meaningful(self):
        self.assertFalse(_equivalent({"a": "Group A"}, {}, {"a": "group A"}, {}))
        self.assertFalse(_equivalent({"a": "Group A"}, {}, {"a": "Group  A"}, {}))

    def test_false_is_not_missing_and_not_zero(self):
        self.assertFalse(_equivalent({}, {}, {"a": False}, {}))
        self.assertFalse(_equivalent({"a": False}, {}, {"a": 0}, {}))
        self.assertFalse(_equivalent({"a": True}, {}, {"a": 1}, {}))
        self.assertTrue(_equivalent({"a": False}, {}, {"a": False}, {}))
        self.assertTrue(_equivalent({"a": 0}, {}, {"a": 0}, {}))

    def test_a_reorder_is_a_change(self):
        reordered = {**CAPTURED_ARRAYS, PUBLICATIONS: {"row_ids": [1, 0, 2, 3], "next_seq": 4}}
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, IMPORTED_CITATION, reordered))

    def test_emptying_every_meaningful_row_is_a_change(self):
        emptied = {**CAPTURED_ARRAYS, PUBLICATIONS: {"row_ids": [], "next_seq": 4}}
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, IMPORTED_CITATION, emptied))

    def test_a_nested_component_reorder_is_a_change(self):
        committed = {
            **IMPORTED_CITATION,
            "publications.0.reference.parts.1.kind": "citation",
            "publications.0.reference.parts.1.value": "Someone et al.",
        }
        arrays = {**CAPTURED_ARRAYS, PARTS_0: {"row_ids": [0, 1], "next_seq": 2}}
        swapped = {**arrays, PARTS_0: {"row_ids": [1, 0], "next_seq": 2}}
        self.assertTrue(_equivalent(committed, {}, committed, arrays))
        self.assertFalse(_equivalent(committed, {}, committed, swapped))

    def test_a_nested_component_value_change_is_a_change(self):
        working = {
            **IMPORTED_CITATION,
            "publications.0.reference.parts.0.value": "https://doi.org/10.25921/b",
        }
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, working, CAPTURED_ARRAYS))

    def test_dropping_an_imported_empty_component_is_a_change(self):
        # Row 3's `<doi/>` carries nothing but its presence marker and its type;
        # losing either is a real loss, not a blank placeholder being tidied.
        without_marker = dict(IMPORTED_CITATION)
        without_marker.pop("publications.3.reference.parts.0.imported")
        self.assertFalse(
            _equivalent(IMPORTED_CITATION, {}, without_marker, CAPTURED_ARRAYS)
        )
        without_kind = dict(IMPORTED_CITATION)
        without_kind.pop("publications.3.reference.parts.0.kind")
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, without_kind, CAPTURED_ARRAYS))

    def test_retained_inactive_branch_content_participates(self):
        # A description retained behind a structured-reference selection: hidden
        # in the form, still meaningful state.
        working = {**IMPORTED_CITATION, "publications.0.description": "Retained text"}
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, working, CAPTURED_ARRAYS))

    def test_an_unknown_retained_field_is_not_filtered_out(self):
        working = {**IMPORTED_CITATION, "publications.0.some_retained_key": "x"}
        self.assertFalse(_equivalent(IMPORTED_CITATION, {}, working, CAPTURED_ARRAYS))


# ---------------------------------------------------------------------------
# 3. finalize_snapshot_for_switch
# ---------------------------------------------------------------------------
class UntouchedCitationSwitch(unittest.TestCase):
    def test_an_untouched_capture_reports_no_autosaved_section(self):
        snapshot = _imported_then_captured()
        before = copy.deepcopy(snapshot)
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(snapshot)
        self.assertEqual(autosaved, [])
        # The finalizer works on a copy and never touches its input.
        self.assertEqual(snapshot, before)
        self.assertIsNone(finalized["citation_draft"])
        self.assertIsNone(finalized["citation_arrays_draft"])

    def test_the_captured_structure_and_counters_are_still_committed(self):
        finalized, _autosaved = dataset_state.finalize_snapshot_for_switch(
            _imported_then_captured()
        )
        self.assertEqual(finalized["citation_arrays"], CAPTURED_ARRAYS)
        self.assertEqual(
            finalized["citation_arrays"][PUBLICATIONS]["next_seq"],
            CAPTURED_ARRAYS[PUBLICATIONS]["next_seq"],
        )

    def test_imported_empty_components_and_markers_survive_the_commit(self):
        finalized, _autosaved = dataset_state.finalize_snapshot_for_switch(
            _imported_then_captured()
        )
        for key in (
            "publications.3.reference.parts.0.kind",
            "publications.3.reference.parts.0.imported",
            "publications.0.imported",
        ):
            self.assertIn(key, finalized["citation"], key)

    def test_untouched_placeholder_controls_do_not_report_a_change(self):
        values = {**IMPORTED_CITATION, "keywords.0.keyword": "", "license": None}
        arrays = {**CAPTURED_ARRAYS, "keywords": {"row_ids": [0], "next_seq": 1}}
        _finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            _imported_then_captured(values, arrays)
        )
        self.assertEqual(autosaved, [])

    def test_unchanged_nested_component_rows_stay_clean(self):
        arrays = {**CAPTURED_ARRAYS, PARTS_0: {"row_ids": [0], "next_seq": 1}}
        _finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            _imported_then_captured(IMPORTED_CITATION, arrays)
        )
        self.assertEqual(autosaved, [])


class EditedCitationSwitch(unittest.TestCase):
    def _finalize(self, values=None, arrays=None):
        return dataset_state.finalize_snapshot_for_switch(
            _imported_then_captured(values, arrays)
        )

    def test_a_real_edit_is_committed_and_reported(self):
        edited = {**IMPORTED_CITATION, TITLE: "Carbon dataset (revised)"}
        finalized, autosaved = self._finalize(edited)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        self.assertEqual(finalized["citation"][TITLE], "Carbon dataset (revised)")

    def test_a_second_unchanged_switch_is_silent(self):
        edited = {**IMPORTED_CITATION, TITLE: "Carbon dataset (revised)"}
        finalized, autosaved = self._finalize(edited)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        # Re-finalizing the already-committed, draft-free snapshot reports nothing.
        again, autosaved = dataset_state.finalize_snapshot_for_switch(finalized)
        self.assertEqual(autosaved, [])
        self.assertEqual(again["citation"][TITLE], "Carbon dataset (revised)")

    def test_a_reorder_is_committed_and_reported(self):
        arrays = {**CAPTURED_ARRAYS, PUBLICATIONS: {"row_ids": [1, 0, 2, 3], "next_seq": 4}}
        finalized, autosaved = self._finalize(IMPORTED_CITATION, arrays)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        self.assertEqual(finalized["citation_arrays"][PUBLICATIONS]["row_ids"], [1, 0, 2, 3])

    def test_removing_every_meaningful_row_is_committed_and_reported(self):
        arrays = {**CAPTURED_ARRAYS, PUBLICATIONS: {"row_ids": [], "next_seq": 4}}
        finalized, autosaved = self._finalize(IMPORTED_CITATION, arrays)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        # The user-managed empty structure is preserved, not regenerated.
        self.assertEqual(finalized["citation_arrays"][PUBLICATIONS]["row_ids"], [])

    def test_a_nested_component_change_is_committed_and_reported(self):
        edited = {
            **IMPORTED_CITATION,
            "publications.0.reference.parts.0.value": "https://doi.org/10.25921/b",
        }
        finalized, autosaved = self._finalize(edited)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        self.assertEqual(
            finalized["citation"]["publications.0.reference.parts.0.value"],
            "https://doi.org/10.25921/b",
        )


class DraftClearingContract(unittest.TestCase):
    def test_no_draft_at_all_is_left_alone(self):
        snapshot = _snapshot(citation=copy.deepcopy(IMPORTED_CITATION))
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(snapshot)
        self.assertEqual(autosaved, [])
        self.assertEqual(finalized["citation"], IMPORTED_CITATION)
        self.assertEqual(finalized["citation_arrays"], {})

    def test_an_explicit_blank_draft_still_clears_the_document(self):
        snapshot = _snapshot(
            citation=copy.deepcopy(IMPORTED_CITATION),
            citation_draft={},
            citation_arrays_draft={},
        )
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(snapshot)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        self.assertEqual(finalized["citation"], {})
        self.assertEqual(finalized["citation_arrays"], {})
        self.assertIsNone(finalized["citation_draft"])
        self.assertIsNone(finalized["citation_arrays_draft"])

    def test_an_explicit_blank_arrays_draft_alone_is_committed(self):
        snapshot = _snapshot(
            citation=copy.deepcopy(IMPORTED_CITATION),
            citation_arrays={PUBLICATIONS: {"row_ids": [0, 1, 2, 3], "next_seq": 4}},
            citation_arrays_draft={PUBLICATIONS: {"row_ids": [0], "next_seq": 4}},
        )
        _finalized, autosaved = dataset_state.finalize_snapshot_for_switch(snapshot)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])


class SpecialSectionsSwitch(unittest.TestCase):
    BASE = {
        "sediment_floor_setting": "River",
        "biological_subjects.0.organism_description": "Mytilus",
        "biological_subjects.1.organism_description": "Crassostrea",
    }
    CAPTURED = {"biological_subjects": {"row_ids": [0, 1], "next_seq": 2}}

    def _snapshot(self, draft=None, arrays_draft=None) -> dict:
        return _snapshot(
            special_values=copy.deepcopy(self.BASE),
            extensions_arrays={},
            special_draft=copy.deepcopy(draft if draft is not None else self.BASE),
            extensions_arrays_draft=copy.deepcopy(
                arrays_draft if arrays_draft is not None else self.CAPTURED
            ),
        )

    def test_an_untouched_capture_reports_nothing(self):
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(self._snapshot())
        self.assertEqual(autosaved, [])
        self.assertEqual(finalized["extensions_arrays"], self.CAPTURED)
        self.assertIsNone(finalized["special_draft"])
        self.assertIsNone(finalized["extensions_arrays_draft"])

    def test_a_removed_row_is_committed_pruned_and_reported(self):
        arrays_draft = {"biological_subjects": {"row_ids": [0], "next_seq": 2}}
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            self._snapshot(arrays_draft=arrays_draft)
        )
        self.assertEqual(autosaved, [dataset_state.SECTION_EXTENSIONS])
        self.assertNotIn(
            "biological_subjects.1.organism_description", finalized["special_values"]
        )
        self.assertIn(
            "biological_subjects.0.organism_description", finalized["special_values"]
        )


class VariablesSwitch(unittest.TestCase):
    VALUES = {
        "standard_name.term": "fCO2",
        "reporting_method": "measured",
        "standard_gases.0.concentration": "400",
        "standard_gases.1.concentration": "0",
    }
    CAPTURED = {"standard_gases": {"row_ids": [0, 1], "next_seq": 2}}

    def _snapshot(self, draft=None, arrays_draft=None) -> dict:
        return _snapshot(
            variables={
                "variables": [{"instance_id": "v1", "xsi_type": "co2_continuous_variable"}],
                "next_seq": 2,
            },
            variable_values={"v1": copy.deepcopy(self.VALUES)},
            variable_arrays={},
            variable_drafts={"v1": copy.deepcopy(draft if draft is not None else {})},
            variable_array_drafts=(
                {"v1": copy.deepcopy(arrays_draft)} if arrays_draft is not None else {}
            ),
        )

    def test_an_untouched_capture_reports_nothing(self):
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            self._snapshot(arrays_draft=self.CAPTURED)
        )
        self.assertEqual(autosaved, [])
        self.assertEqual(finalized["variable_arrays"]["v1"], self.CAPTURED)
        self.assertEqual(finalized["variable_drafts"], {})
        self.assertEqual(finalized["variable_array_drafts"], {})
        # An explicit 0 is a real answer and is carried through untouched.
        self.assertEqual(
            finalized["variable_values"]["v1"]["standard_gases.1.concentration"], "0"
        )

    def test_a_real_edit_is_committed_and_reported_then_silent(self):
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            self._snapshot(draft={"standard_name.term": "pCO2"})
        )
        self.assertEqual(autosaved, [dataset_state.SECTION_VARIABLES])
        self.assertEqual(finalized["variable_values"]["v1"]["standard_name.term"], "pCO2")
        _again, autosaved = dataset_state.finalize_snapshot_for_switch(finalized)
        self.assertEqual(autosaved, [])

    def test_a_row_removal_is_committed_and_reported(self):
        arrays_draft = {"standard_gases": {"row_ids": [0], "next_seq": 2}}
        finalized, autosaved = dataset_state.finalize_snapshot_for_switch(
            self._snapshot(arrays_draft=arrays_draft)
        )
        self.assertEqual(autosaved, [dataset_state.SECTION_VARIABLES])
        self.assertNotIn(
            "standard_gases.1.concentration", finalized["variable_values"]["v1"]
        )


class DatasetIsolation(unittest.TestCase):
    def test_finalizing_one_snapshot_never_touches_another(self):
        first = _imported_then_captured({**IMPORTED_CITATION, TITLE: "Edited"})
        second = _imported_then_captured()
        second_before = copy.deepcopy(second)
        _finalized, autosaved = dataset_state.finalize_snapshot_for_switch(first)
        self.assertEqual(autosaved, [dataset_state.SECTION_CITATION])
        self.assertEqual(second, second_before)

    def test_the_finalized_snapshot_does_not_alias_its_input(self):
        snapshot = _imported_then_captured()
        finalized, _autosaved = dataset_state.finalize_snapshot_for_switch(snapshot)
        finalized["citation"][TITLE] = "Mutated"
        self.assertEqual(snapshot["citation"][TITLE], "Carbon dataset")


if __name__ == "__main__":
    unittest.main()
