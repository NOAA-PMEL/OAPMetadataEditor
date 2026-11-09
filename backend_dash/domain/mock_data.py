"""Static option lists and record shapes: an in-process stand-in for the backend.

People follow the v4.9 model of a single registry referenced by object_id.

ORCID lookup lives in `shared/orcid_service.py`, keeping external request logic
out of this module.
"""

from backend_dash.domain import organization_fields

# Roles a person can play on a dataset. Each entry is (role name, hover tooltip
# describing what the role covers). No seniority or hierarchy: the people list
# keeps whatever order the user placed the cards in (insertion order, rewritten
# by the list's drag reorder, which runs assets/reorder.js ->
# STORE_PEOPLE_REORDER -> model.apply_order).
#
# The list mixes two kinds of role, deliberately sharing ONE control (the
# Investigators tab is the single registry of canonical people, and there is no
# second list for any of them):
#   - ordinary contributor roles, which are the person's own <person><role>;
#   - CONTEXTUAL roles, which stand for a document-level relationship that
#     references this person by object_id:
#       Author           → cited_authors/author
#       Data Submitter   → LOCAL submission-workflow information only (the
#                          archive owns submission events; nothing is exported
#                          for this role)
#       Point of Contact → dataset_contact/person
# The two meanings stay distinct downstream even though one chip group edits
# them; a person may hold any combination, and a contextual role never replaces
# an ordinary one.
ROLE_DEFINITIONS = [
    ("Investigator", "Leads or contributes to the research and analysis"),
    ("Technician", "Performs data collection, instrument operation, and lab work"),
    ("Students", "Graduate or undergraduate students assisting on the dataset"),
    ("Point of Contact", "Primary contact for questions about this dataset"),
    ("Author", "Appears in the author list for the data citation"),
    # Local submission-workflow information: this selection does not create an
    # XML submission event and does not change the submitter recorded in imported
    # history (the archive owns those; see shared/provenance.py).
    (
        "Data Submitter",
        "Submits this dataset in the local workflow: creates no XML submission "
        "event and does not change an imported submitter",
    ),
]
ROLE_OPTIONS = [name for name, _tip in ROLE_DEFINITIONS]
ROLE_TOOLTIPS = dict(ROLE_DEFINITIONS)

# The contextual roles, by name, so callers never re-type the literals.
ROLE_POINT_OF_CONTACT = "Point of Contact"
ROLE_AUTHOR = "Author"
ROLE_DATA_SUBMITTER = "Data Submitter"


def merge_roles(*role_groups) -> list[str]:
    """Combine role lists into ONE list, without duplicates.

    Deterministic: known roles come out in ROLE_OPTIONS order regardless of the
    order they were supplied in, so the same person always serializes the same
    way. Anything outside the vocabulary is kept (never silently dropped) in
    first-seen order, after the known roles.
    """
    seen: list[str] = []
    for group in role_groups:
        for role in group or []:
            if role and role not in seen:
                seen.append(role)
    known = [r for r in ROLE_OPTIONS if r in seen]
    return known + [r for r in seen if r not in ROLE_OPTIONS]


# Identity fields required of EVERY person → label.
REQUIRED_PERSON_FIELDS = {
    "first_name": "First name",
    "last_name": "Last name",
}

# Additionally required of a person carrying the Data Submitter role: the
# template makes Email required for the data submitter (row 15) but not for an
# ordinary investigator (row 26). See shared/validation.py.
DATA_SUBMITTER_REQUIRED_FIELDS = {
    "email": "Email address",
}

# Researcher-ID types, from the v4.9 template's "ID type (ORCID, Researcher ID,
# etc.)" column.
RESEARCHER_ID_TYPES = ["ORCID", "Researcher ID", "Ocean Expert"]

# Start with an empty registry: the user adds people themselves, with no seed
# demo cards on first load.
INITIAL_PEOPLE: list[dict] = []

INITIAL_NEXT_SEQ = 1  # first object_id is ID001


def format_object_id(seq: int) -> str:
    """Stable, schema-style object id (ID001, ID002, …)."""
    return f"ID{seq:03d}"


def empty_person(object_id: str) -> dict:
    """A blank person record ready for editing.

    Field set per the v4.9 Metadata template: name parts, full mailing address,
    phone and extension, email, one or more affiliations, and a repeatable list
    of researcher IDs ({type, value}, with type drawn from RESEARCHER_ID_TYPES).

    Three fields have no editor control of their own and exist purely so imported
    `person_definition` metadata survives editing and reaches the export again
    (`shared/import_service._map_person` fills them,
    `shared/xml_serializer._write_people` writes them back). They are ordinary
    record fields, not a separate preservation store, so the existing
    patch/merge rules carry them: `person_from_snapshot` copies the record and
    overwrites only what is on screen, so an unrelated Save can never drop them,
    and an explicit clear stays cleared with no original-source fallback.

      address_type  `contact_info/address/@type` ("office", …), only when the
                    source supplied one; never defaulted.
      contact_link  `contact_info/link`, one optional URI.
      links         the schema's repeatable `<xs:choice>` of `<url>` and
                    `<link>` on the person itself, as ONE ordered list of
                    `{"kind": "url"|"link", "uri", "name", "description"}` so
                    the document's own order and the distinction between the two
                    shapes both survive. A `url` row carries only `uri`.
    """
    return {
        "object_id": object_id,
        "first_name": "",
        "middle": "",
        "last_name": "",
        # person_name/suffix: optional free text ("Jr.", "III"), never merged
        # into the last name and never part of identity matching.
        "suffix": "",
        "email": "",
        "phone": "",
        "extension": "",
        "address1": "",
        "address2": "",
        "city": "",
        "state": "",
        "zip": "",
        "country": "",
        "address_type": "",
        "contact_link": "",
        # One organization row per affiliation, in the shared canonical shape
        # (shared/organization_fields.py): the organization's name, identifier
        # value and type and description, plus this reference's own role and
        # comment. A pre-pass-4A `{"name", "ror_uri"}` row still reads correctly
        # through `normalize_organization_row`.
        "affiliations": [organization_fields.empty_row()],
        "researcher_ids": [{"type": "", "value": ""}],
        "links": [],
        "roles": [],
        # The `<dataset_contact><person>` REFERENCE's own optional <role> and
        # <comment>: free text about that relationship, not a role in `roles` and
        # not a second contact selector. They live on the person so each record
        # keeps its own annotations whether or not it currently holds
        # ROLE_POINT_OF_CONTACT, and only the selected contact's are exported
        # (shared/xml_serializer._write_relationships).
        "dataset_contact_role": "",
        "dataset_contact_comment": "",
    }


def person_display_name(person: dict) -> str:
    name = " ".join(p for p in [person.get("first_name"), person.get("last_name")] if p).strip()
    return name or "Unnamed person"
