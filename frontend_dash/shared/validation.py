"""Lightweight, UX-only validation.

No XML, no XSD: the backend stays authoritative. This only powers the red
"needs attention" cues in the Investigators tab, shown only after a Save attempt
for that person (see `STORE_VALIDATED_PEOPLE`).

Two rules here are role- and row-sensitive rather than flat:

- Email is required only for a person whose roles include `Data Submitter`
  (template row 15 requires it of the submitter, row 26 leaves it optional for
  an ordinary investigator). Dropping the role removes the requirement on the
  next validation pass, since every check reads the draft's current roles.
- Affiliation is a "at least one meaningful row" rule, not a per-row one: extra
  affiliation rows are optional, so adding a blank one can never make an
  otherwise-valid person unsaveable.
"""

from shared.mock_data import (
    DATA_SUBMITTER_REQUIRED_FIELDS,
    REQUIRED_PERSON_FIELDS,
    ROLE_AUTHOR,
    ROLE_DATA_SUBMITTER,
)

# The three Dataset Information fields (descriptors/citation.py) that carry
# the same required treatment as any other descriptor-required field, plus
# their advisory labels, as field -> label, in descriptor order.
CITATION_REQUIRED_FIELDS = {
    "dataset_type": "Data product type",
    "dataset_data_type": "Dataset data type",
    "mcdr": "mCDR study",
}


# The affiliation requirement isn't a person field, so it carries its own label
# for the "saved with issues" summary.
AFFILIATION_LABEL = "Affiliation"


def required_person_fields(person: dict) -> dict:
    """The identity fields required of THIS person → label.

    The always-required set, plus the Data-Submitter-only additions when that
    contextual role is on the record being validated.
    """
    fields = dict(REQUIRED_PERSON_FIELDS)
    if ROLE_DATA_SUBMITTER in ((person or {}).get("roles") or []):
        fields.update(DATA_SUBMITTER_REQUIRED_FIELDS)
    return fields


def field_is_required(person: dict, field: str) -> bool:
    """True when `field` is required for this person (drives the asterisk)."""
    return field in required_person_fields(person)


def field_is_missing(person: dict, field: str) -> bool:
    """True when a field required for this person is empty (drives the red
    outline)."""
    return field_is_required(person, field) and not ((person or {}).get(field) or "").strip()


def affiliation_is_satisfied(affiliations) -> bool:
    """True when the person has at least one meaningful affiliation.

    ANY row with a non-blank institution name satisfies the requirement, so the
    rule is about the person, not about a particular row.
    """
    return any((row or {}).get("name", "").strip() for row in affiliations or [])


def affiliation_row_is_required(idx: int) -> bool:
    """Only the first affiliation row carries the requirement; every additional
    row is optional (adding one must never invalidate a valid person)."""
    return idx == 0


def person_issues(person: dict) -> list[str]:
    """Labels of everything currently missing on `person`, in editor order.

    Derived from the SAME predicates the red field cues use, with no second set
    of rules, so a listed issue is always one the editor is also highlighting.
    Returns [] when the person is complete.
    """
    person = person or {}
    issues = [
        label
        for field, label in required_person_fields(person).items()
        if not (person.get(field) or "").strip()
    ]
    if not affiliation_is_satisfied(person.get("affiliations")):
        issues.append(AFFILIATION_LABEL)
    return issues


def affiliation_is_missing(affiliations, idx: int) -> bool:
    """True when affiliation row `idx` should show the red "Required" cue.

    Only ever the first row, and only while no row anywhere has a name, so a
    blank second/third row is silent, and a person who filled in a later row
    instead of the first is still valid.
    """
    return affiliation_row_is_required(idx) and not affiliation_is_satisfied(affiliations)


def citation_issues(values: dict) -> list[str]:
    """Labels of the CITATION_REQUIRED_FIELDS still missing from `values` (the
    Dataset Information tab's logical draft-or-committed document), in
    descriptor order. Shared by Save and Save & continue so the two can't
    diverge. Returns [] when all three are present.

    Every one of these fields is a select storing a plain, always-truthy
    string (e.g. mcdr stores "true"/"false", never a bare Python bool), so a
    simple strip-and-check never mistakes a real "false" answer for missing.
    """
    values = values or {}
    return [
        label
        for field, label in CITATION_REQUIRED_FIELDS.items()
        if not (values.get(field) or "").strip()
    ]


def has_author(people, drafts) -> bool:
    """True when at least one existing investigator's EFFECTIVE roles include
    Author: their DRAFT's roles when they have a draft, else their committed
    roles. Purely advisory (see Dataset Information's save boundary): never
    modifies any investigator, and never gates Save or Save & continue.
    """
    drafts = drafts or {}
    for person in people or []:
        draft = drafts.get(person.get("object_id"))
        effective = draft if draft is not None else person
        if ROLE_AUTHOR in (effective.get("roles") or []):
            return True
    return False
