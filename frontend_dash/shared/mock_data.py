"""Mock data — stands in for the backend until it lands.

People follow the v4.9 idea of a single people registry referenced by object_id
(ported from the React peopleStore / personBundle).

ORCID lookup lives in `shared/orcid_service.py` — external request logic is kept
out of this module, which holds only static option lists and record shapes.
"""

# Roles a person can play on a dataset. Each entry is (role name, hover tooltip
# describing what the role covers). No seniority/hierarchy — the people list
# keeps whatever order the user placed the cards in (insertion order, rewritten
# by the list's drag reorder — assets/reorder.js → STORE_PEOPLE_REORDER →
# model.apply_order).
#
# The list mixes two kinds of role, deliberately sharing ONE control (the
# Investigators tab is the single registry of canonical people — there is no
# second list for any of them):
#   - ordinary contributor roles, which are the person's own <person><role>;
#   - CONTEXTUAL roles, which stand for a document-level relationship that
#     references this person by object_id:
#       Author           → cited_authors/author
#       Data Submitter   → data_submitter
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
    ("Data Submitter", "Submits this dataset — the record's point of submission"),
]
ROLE_OPTIONS = [name for name, _tip in ROLE_DEFINITIONS]
ROLE_TOOLTIPS = {name: tip for name, tip in ROLE_DEFINITIONS}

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

# Researcher-ID types (ported verbatim from the legacy PersonPanel.ResearcherID
# enum + the v4.9 template's "ID type (ORCID, Researcher ID, etc.)" column).
RESEARCHER_ID_TYPES = ["ORCID", "Researcher ID", "Ocean Expert"]

# Start with an empty registry — the user adds people themselves (no seed demo
# cards popping up on first load).
INITIAL_PEOPLE: list[dict] = []

INITIAL_NEXT_SEQ = 1  # first object_id is ID001


def format_object_id(seq: int) -> str:
    """Stable, schema-style object id (ID001, ID002, …)."""
    return f"ID{seq:03d}"


def empty_person(object_id: str) -> dict:
    """A blank person record ready for editing.

    Field set restored from the legacy GWT PersonPanel / Person.java (confirmed
    still required by the v4.9 Metadata template): name parts, full mailing
    address, phone + extension, email, one or more affiliations, and a repeatable
    list of researcher IDs ({type, value}, type ∈ RESEARCHER_ID_TYPES).
    """
    return {
        "object_id": object_id,
        "first_name": "",
        "middle": "",
        "last_name": "",
        "email": "",
        "phone": "",
        "extension": "",
        "address1": "",
        "address2": "",
        "city": "",
        "state": "",
        "zip": "",
        "country": "",
        "affiliations": [{"name": "", "ror_uri": ""}],
        "researcher_ids": [{"type": "", "value": ""}],
        "roles": [],
    }


def person_display_name(person: dict) -> str:
    name = " ".join(p for p in [person.get("first_name"), person.get("last_name")] if p).strip()
    return name or "Unnamed person"
