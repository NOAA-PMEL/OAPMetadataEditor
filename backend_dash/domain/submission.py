"""Submission information: the ARCHIVE's, not the editor's.

`dataset_metadata.xsd` puts one choice right after `<doi>`:

    <initial_submission>  submission_info   (submitted_by?, submission_date?) @version?
    <revision>            revision          (… + revision_description?)
    <archival_info>       archive_info      (history)

The archive adds revision information when it accepts a submission and assigns
the initial submission date; a resubmission's change description belongs in the
submission system, not in this metadata editor. So the editor does NOT author any
of them: an imported root event, like imported `<archival_info>`, is immutable
source information, snapshotted and re-inserted verbatim by
`shared/provenance.py`, and a record with none keeps none _ nothing here
manufactures an event, a date or a version to satisfy validation (the schema's
archival alternative is optional, so carrying none is legal).

What remains here is the element PROTOCOL the snapshot reader and the importer
share (tag and child names), plus `without_editable_event_fields`, the one-time
cleanup of the citation keys the removed Submission details card used to own.

The Data Submitter role in Investigators is retained as LOCAL
submission-workflow information: it names nobody in the exported XML, creates no
event, and never replaces a submitter recorded in imported history.

Pure: nothing here mutates its inputs, reads the clock, performs I/O, or
imports Dash, the serializer, the validator, the form engine or the assembler.
"""

from __future__ import annotations

# The editable Submission details card's own paths, kept ONLY so a session or a
# committed store written before pass 4B can be cleaned up once, at the Dataset
# Information effective-values boundary (`sections/citation/model.logical_values`
# -> `without_editable_event_fields`). Nothing reads them as content any more.
MODE_PATH = "submission.kind"

INITIAL = "initial_submission"
REVISION = "revision"

# The two root alternatives that are events; `shared/provenance.py` resolves the
# three-way root choice (these two plus `archival_info`).
EVENT_KINDS = (INITIAL, REVISION)

# Child names inside an event element, in schema (element) order, and the
# optional children of its `<submitted_by>` person_ref. The snapshot reader and
# the importer name the elements through these.
SUBMITTED_BY = "submitted_by"
SUBMISSION_DATE = "submission_date"
VERSION = "version"
REVISION_DESCRIPTION = "revision_description"
REFERENCE_ROLE = "role"
REFERENCE_COMMENT = "comment"

# Every citation key the removed card owned: the mode itself, and anything under
# either branch prefix (dates, versions, the revision description, the
# submitter-reference annotations).
_OBSOLETE_PREFIXES = tuple(f"{kind}." for kind in EVENT_KINDS)


def without_editable_event_fields(values: dict) -> dict:
    """`values` without the obsolete editable submission-event keys.

    Exact owned paths only: `MODE_PATH` and anything under `initial_submission.`
    or `revision.`. Every other value _ dates, modes, publications, organization
    fields _ is carried through untouched, and the input is never mutated.

    Applied once, at the Dataset Information effective-values boundary, so an old
    session's half-entered event cannot become authoritative provenance, cannot
    reach the writer, and cannot raise an export blocker. The snapshots in
    `shared/provenance.py` are the only submission information there is.
    """
    return {
        key: value
        for key, value in (values or {}).items()
        if key != MODE_PATH and not key.startswith(_OBSOLETE_PREFIXES)
    }
