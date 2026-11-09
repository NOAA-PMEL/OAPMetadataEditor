"""Imported archive history, preserved as XML snapshots.

The editable models represent the CURRENT record: people, Dataset Information,
Variables, Special Sections. They do NOT represent submission information: the
ARCHIVE owns the official events, dates and versions, so an imported root
`<initial_submission>` / `<revision>` is immutable source information here, kept
beside `<archival_info>` rather than mapped into editable fields. They do not
represent an archive's history _ `<archival_info>` (accession, archive URLs,
dates, the original submission and its ordered revisions), the opaque
`<archive_specific_content>`, or the source document's own `<document_metadata>`
_ and the people/organization mappings do not keep every source detail of the
definitions that history references.

So that history is kept OUTSIDE the editable state, once, as self-contained XML
strings captured from the source file BEFORE any lossy mapping or identity
normalization runs:

    {
        "schema_version": 1,
        "archival_info": "<archival_info …>…</archival_info>" | None,
        "archive_specific_content": "<archive_specific_content …>…</…>" | None,
        "source_document_metadata": "<document_metadata …>…</…>" | None,
        "source_events": ["<initial_submission …>…</…>", …],   # imported, immutable
        "root_candidates": [{"tag": "archival_info", "xml": "<archival_info …>…"}, …],
        "definitions": [
            {"object_class": "Person", "object_id": "DS001", "xml": "<person …>…</person>"},
            …
        ],
    }

`None` means the source had no such element; an element that WAS present, even
empty, is a snapshot. `definitions` is a list, never a dict keyed by id: two
source definitions sharing one id must stay visible to the export diagnostics
rather than being collapsed by a dict. Display summaries and reference lists are
DERIVED from these strings on demand; nothing here keeps a second, structured
copy that could drift from the snapshot.

Reference handling is bounded to DECLARED schema locations (`submitted_by`,
`data_center`, a person's `organization`, `document_source`). Nothing inside
`archive_specific_content` is treated as a reference: it is preserved opaque,
and the project keeps NO mapping of extension references (`EXTENSION_REFERENCES`
is deliberately empty). No global string replacement is ever performed.

lxml is used here, and only here plus the final assembly step of the serializer,
because ElementTree cannot preserve namespace declarations that are used only in
attribute values, nor mixed content and comments, reliably. Parsing is local:
no network, no DTD loading, no entity expansion.

No Dash import; no import of the serializer, validator, assembler or importer.
"""

from __future__ import annotations

from copy import deepcopy
from typing import NamedTuple

from lxml import etree

from backend_dash.domain.submission import EVENT_KINDS, REVISION_DESCRIPTION, SUBMISSION_DATE, SUBMITTED_BY

# The v4.9 document namespace (mirrors `import_service.NS`; not imported from
# there because the importer imports this module).
NS = "https://ncei.noaa.gov/ocads/v4.9"
# 2 added `root_candidates` (every root alternative element in document order,
# so a repeated or combined one stays visible). A payload without that key is
# read through the individual snapshots instead; see `root_candidates`.
SCHEMA_VERSION = 2
# The definition kinds, spelled exactly as `shared/reference_integrity.py`
# spells them (its `KIND_PERSON` / `KIND_ORGANIZATION`) so the export plan can
# index frozen and live definitions together. Restated rather than imported:
# that module reaches the form engine, and this one must stay Dash-free.
KIND_PERSON = "Person"
KIND_ORGANIZATION = "Organization"

ROOT = "dataset_metadata"
ARCHIVAL_INFO = "archival_info"
ARCHIVE_SPECIFIC_CONTENT = "archive_specific_content"
DOCUMENT_METADATA = "document_metadata"
PEOPLE = "people"
PERSON = "person"
ORGANIZATIONS = "organizations"
ORGANIZATION = "organization"
OBJECT_ID = "object_id"

# Declared reference locations, as {local tag: kind of the definition it names},
# grouped by the fragment they live in. These, and only these, are resolved,
# rewritten and reported.
ARCHIVAL_REFERENCES = {SUBMITTED_BY: KIND_PERSON, "data_center": KIND_ORGANIZATION}
# A root `<initial_submission>` / `<revision>` declares one reference: its
# submitter. Same shape, so one table per root alternative resolves them all.
EVENT_REFERENCES = {SUBMITTED_BY: KIND_PERSON}
DOCUMENT_METADATA_REFERENCES = {"document_source": KIND_ORGANIZATION}
PERSON_DEFINITION_REFERENCES = {ORGANIZATION: KIND_ORGANIZATION}
# Extension content the project can rewrite references in: none. Anything under
# <archive_specific_content> stays byte-for-byte opaque; an `object_id` there is
# NOT assumed to be an OCADS reference.
EXTENSION_REFERENCES: dict = {}

# The schema's three mutually exclusive root alternatives, and the declared
# references each one carries. `dataset_metadata.xsd` allows exactly one, and the
# archival alternative is optional, so carrying NONE is legal.
ROOT_ALTERNATIVES = (ARCHIVAL_INFO,) + tuple(EVENT_KINDS)
ROOT_REFERENCES = {
    ARCHIVAL_INFO: ARCHIVAL_REFERENCES,
    **{kind: EVENT_REFERENCES for kind in EVENT_KINDS},
}


def _q(tag: str) -> str:
    return f"{{{NS}}}{tag}"


def _local(tag) -> str:
    """The local name of an lxml tag (comments and PIs have a non-string tag)."""
    if not isinstance(tag, str):
        return ""
    return tag.rpartition("}")[2]


def _parser() -> etree.XMLParser:
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        remove_blank_text=False,
        remove_comments=False,
        remove_pis=False,
    )


def parse_xml(text):
    """`text` as an lxml root element, or None when it does not parse. Local
    parsing only: no network, no DTD, no entity expansion."""
    if text is None:
        return None
    if isinstance(text, str):
        text = text.encode("utf-8")
    try:
        return etree.fromstring(text, parser=_parser())
    except (etree.XMLSyntaxError, ValueError):
        return None


def snapshot_xml(element) -> str | None:
    """`element` as a self-contained XML string, or None for None.

    The copy is re-rooted on a fresh element carrying the ORIGINAL element's
    complete in-scope namespace map, so every prefix an ancestor declared is
    declared on the snapshot itself _ including prefixes used only inside
    attribute values (QNames), which a "used namespaces only" serialization
    would drop. Attributes, text, children (comments and processing instructions
    included), their tails and their order are copied as they are; the
    element's own tail is not part of the snapshot.
    """
    if element is None:
        return None
    clone = etree.Element(element.tag, nsmap=element.nsmap)
    for name, value in element.attrib.items():
        clone.set(name, value)
    clone.text = element.text
    for child in element:
        # Elements, comments and processing instructions alike, tails included.
        clone.append(deepcopy(child))
    return etree.tostring(clone, encoding="unicode", with_tail=False)


# ---------------------------------------------------------------------------
# Reading the source document
# ---------------------------------------------------------------------------
def _references_in(element, locations: dict, prefix: str) -> list:
    """`[{"location", "object_class", "object_id"}, …]` for every declared
    reference element under `element` (itself included), in document order.
    `location` is a readable local-name path from `prefix`."""
    found = []
    if element is None:
        return found
    for node in element.iter():
        kind = locations.get(_local(node.tag))
        if kind is None:
            continue
        found.append(
            {
                "location": _path_from(node, element, prefix),
                "object_class": kind,
                "object_id": (node.get(OBJECT_ID) or "").strip(),
            }
        )
    return found


def _path_from(node, ancestor, prefix: str) -> str:
    parts = []
    current = node
    while current is not None and current is not ancestor:
        parts.append(_local(current.tag))
        current = current.getparent()
    parts.append(prefix)
    return "/".join(reversed(parts))


def _definitions_of(root, collection: str, item: str) -> list:
    """Every `<collection>/<item>` element with its (possibly blank or repeated)
    object_id, in document order."""
    container = root.find(_q(collection))
    if container is None:
        return []
    return [((el.get(OBJECT_ID) or "").strip(), el) for el in container.findall(_q(item))]


def read_provenance(xml_str) -> dict | None:
    """The preserved history of one source document, captured from its RAW text.

    Returns None when the text is not a parseable `<dataset_metadata>` record
    (the importer has its own guards; nothing is duplicated here). Otherwise the
    payload documented at the top of this module, with the definition closure
    the history needs: every source person a historical reference names, every
    organization those people or the history name directly, and the source
    document's producer organization _ all as snapshots, all under their SOURCE
    ids, duplicates kept.
    """
    root = parse_xml(xml_str)
    if root is None or _local(root.tag) != ROOT:
        return None

    archival = root.find(_q(ARCHIVAL_INFO))
    specific = root.find(_q(ARCHIVE_SPECIFIC_CONTENT))
    metadata = root.find(_q(DOCUMENT_METADATA))

    # Every root alternative the source carries, in document order, BEFORE any
    # `.find()` can hide a repeated or combined one. `resolve_preserved_content`
    # is the single policy that decides what this means.
    candidates = [
        {"tag": _local(el.tag), "xml": snapshot_xml(el)}
        for el in root
        if _local(el.tag) in ROOT_ALTERNATIVES and el.tag == _q(_local(el.tag))
    ]

    # The definition closure covers every root alternative present, not just
    # `<archival_info>`: a root event's `<submitted_by>` names a person whose
    # definition must be frozen too, or the preserved event would point at
    # nothing (or, worse, at an edited live person).
    references = _references_in(archival, ARCHIVAL_REFERENCES, ARCHIVAL_INFO)
    for kind in EVENT_KINDS:
        for el in root.findall(_q(kind)):
            references += _references_in(el, EVENT_REFERENCES, kind)
    references += _references_in(metadata, DOCUMENT_METADATA_REFERENCES, DOCUMENT_METADATA)
    needed_people = {r["object_id"] for r in references if r["object_class"] == KIND_PERSON}
    needed_orgs = {r["object_id"] for r in references if r["object_class"] == KIND_ORGANIZATION}
    needed_people.discard("")
    needed_orgs.discard("")

    definitions = []
    for object_id, el in _definitions_of(root, PEOPLE, PERSON):
        if object_id not in needed_people:
            continue
        definitions.append({"object_class": KIND_PERSON, "object_id": object_id, "xml": snapshot_xml(el)})
        for ref in _references_in(el, PERSON_DEFINITION_REFERENCES, PERSON):
            if ref["object_id"]:
                needed_orgs.add(ref["object_id"])
    for object_id, el in _definitions_of(root, ORGANIZATIONS, ORGANIZATION):
        if object_id not in needed_orgs:
            continue
        definitions.append(
            {"object_class": KIND_ORGANIZATION, "object_id": object_id, "xml": snapshot_xml(el)}
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "archival_info": snapshot_xml(archival),
        "archive_specific_content": snapshot_xml(specific),
        "source_document_metadata": snapshot_xml(metadata),
        "source_events": [
            snapshot_xml(el) for kind in EVENT_KINDS for el in root.findall(_q(kind))
        ],
        "root_candidates": candidates,
        "definitions": definitions,
    }


class PreservedContent(NamedTuple):
    """What an export must carry over from the imported source document.

    - `root_tag` / `root_xml`  the ONE root alternative to re-insert
      (`archival_info`, `initial_submission` or `revision`), or `("", None)` when
      the source had none _ which is legal, and is also what a problem leaves.
    - `extension_xml`  the preserved `<archive_specific_content>`, kept
      INDEPENDENTLY of whether a root alternative exists.
    - `problems`  `[{"location", "message"}, …]`: more than one root alternative,
      a snapshot that does not parse, or an element that is not one of the three.
      Reported, never resolved: nothing prefers history over an event, or takes
      the first of several.
    """

    root_tag: str
    root_xml: str | None
    extension_xml: str | None
    problems: tuple


def root_candidates(provenance) -> list:
    """`[{"tag", "xml"}, …]`: every root alternative the source carried, in
    document order.

    Read from the `root_candidates` payload key when present. An older payload
    (schema version 1) has no such key, so it is rebuilt from the individual
    snapshots _ which, having come through `.find()` and `findall`, can no longer
    show a repeated `<archival_info>`; that is a limitation of those payloads, not
    a second policy.
    """
    if not isinstance(provenance, dict):
        return []
    stored = provenance.get("root_candidates")
    if stored is not None:
        return [dict(entry) for entry in stored if isinstance(entry, dict)]
    rebuilt = []
    if provenance.get(ARCHIVAL_INFO) is not None:
        rebuilt.append({"tag": ARCHIVAL_INFO, "xml": provenance.get(ARCHIVAL_INFO)})
    for xml in provenance.get("source_events") or []:
        rebuilt.append({"tag": None, "xml": xml})
    return rebuilt


def resolve_preserved_content(provenance) -> PreservedContent:
    """The ONE decision about what imported content an export preserves.

    Shared by the importer (its problems become `ImportProblem`s on a fresh
    import), the export plan and the validator, so the root-choice rule exists
    once. Element PRESENCE decides: an imported `<initial_submission/>` is a real
    root alternative even though it is empty.
    """
    extension = (provenance or {}).get(ARCHIVE_SPECIFIC_CONTENT) if isinstance(
        provenance, dict
    ) else None
    candidates: list = []
    problems: list = []
    for entry in root_candidates(provenance):
        xml = entry.get("xml")
        element = parse_xml(xml)
        if element is None:
            problems.append(
                {
                    "location": entry.get("tag") or "imported root element",
                    "message": "A preserved root element from the source record cannot be "
                    "read back, so it cannot be carried into the export. Re-import the "
                    "original XML.",
                }
            )
            continue
        tag = _local(element.tag)
        if tag not in ROOT_ALTERNATIVES or element.tag != _q(tag):
            problems.append(
                {
                    "location": tag or "imported root element",
                    "message": f"A preserved root element ({tag or '?'}) is not one of the "
                    "schema's root alternatives in the OCADS namespace, so it cannot be "
                    "carried into the export.",
                }
            )
            continue
        candidates.append((tag, xml))

    if len(candidates) > 1:
        problems.append(
            {
                "location": " / ".join(tag for tag, _xml in candidates),
                "message": "The imported record carries more than one of the schema's "
                "mutually exclusive root alternatives (archive history, initial "
                "submission, revision), so the export cannot say which one it is. "
                "Re-import a corrected source record.",
            }
        )
        return PreservedContent("", None, extension, tuple(problems))

    tag, xml = candidates[0] if candidates else ("", None)
    return PreservedContent(tag, xml, extension, tuple(problems))


def has_preserved_content(provenance) -> bool:
    """Presence, not truthiness: any root alternative, or preserved extension
    content, counts _ an empty `<initial_submission/>` included."""
    if not isinstance(provenance, dict):
        return False
    return bool(root_candidates(provenance)) or (
        provenance.get(ARCHIVE_SPECIFIC_CONTENT) is not None
    )


def historical_person_ids(provenance) -> tuple[set, set]:
    """`(historical, uncertain)` person ids of a captured payload, for the
    importer's ownership split.

    `historical` are the ids named by declared references inside ANY preserved
    root alternative: `<archival_info>`'s `submitted_by`, and a root event's
    `submitted_by`. A person a root event names is source information, not a
    current role, so transporting it must not give them an editable record.
    `uncertain` are ids that appear as an `object_id`
    attribute anywhere inside `<archive_specific_content>`: the project does not
    know whether those are references at all, so the importer treats such a
    person as it always has (editable) rather than freezing them on a guess.
    """
    historical = set()
    for entry in root_candidates(provenance):
        element = parse_xml(entry.get("xml"))
        if element is None:
            continue
        tag = entry.get("tag") or _local(element.tag)
        for ref in _references_in(element, ROOT_REFERENCES.get(tag, {}), tag):
            if ref["object_class"] == KIND_PERSON and ref["object_id"]:
                historical.add(ref["object_id"])
    uncertain = set()
    specific = _snapshot_root(provenance, "archive_specific_content")
    if specific is not None:
        for node in specific.iter():
            value = node.get(OBJECT_ID) if isinstance(node.tag, str) else None
            if value and value.strip():
                uncertain.add(value.strip())
    return historical, uncertain


# ---------------------------------------------------------------------------
# Reading a stored payload
# ---------------------------------------------------------------------------
def has_archival_info(provenance) -> bool:
    """Presence, not truthiness: an empty `<archival_info/>` snapshot counts."""
    return isinstance(provenance, dict) and provenance.get("archival_info") is not None


def _snapshot_root(provenance, key: str):
    if not isinstance(provenance, dict):
        return None
    return parse_xml(provenance.get(key))


def exported_references(provenance) -> list:
    """Every declared reference the export WRITES from preserved content, each
    with the scope it must resolve in: `{"scope", "location", "object_class",
    "object_id"}`.

    That is the references inside the SELECTED root alternative (archive history,
    or an imported root event's `submitted_by`) plus each frozen person
    definition's `<organization>` references. `document_source` is not here: the
    source document's metadata is retained as context and never re-emitted.
    """
    found = []
    preserved = resolve_preserved_content(provenance)
    root_element = parse_xml(preserved.root_xml)
    scope = preserved.root_tag or ARCHIVAL_INFO
    for ref in _references_in(root_element, ROOT_REFERENCES.get(preserved.root_tag, {}), scope):
        found.append({"scope": scope, **ref})
    for definition in (provenance or {}).get("definitions") or []:
        if definition.get("object_class") != KIND_PERSON:
            continue
        el = parse_xml(definition.get("xml"))
        scope = f"{PERSON} {definition.get('object_id') or '?'}"
        for ref in _references_in(el, PERSON_DEFINITION_REFERENCES, PERSON):
            found.append({"scope": scope, **ref})
    return found


def rewrite_references(xml: str | None, locations: dict, id_map: dict) -> str | None:
    """`xml` with each declared reference (`locations`, {local tag: kind}) whose
    source id `id_map[kind]` maps re-pointed at its exported id. Nothing else in
    the fragment is touched; an unmapped id is left as it is. Returns the
    fragment re-serialized without namespace cleanup or re-indentation."""
    if xml is None:
        return None
    root = parse_xml(xml)
    if root is None:
        return xml
    for node in root.iter():
        kind = locations.get(_local(node.tag))
        if kind is None:
            continue
        source_id = (node.get(OBJECT_ID) or "").strip()
        exported = (id_map.get(kind) or {}).get(source_id)
        if exported is not None and exported != source_id:
            node.set(OBJECT_ID, exported)
    return etree.tostring(root, encoding="unicode", with_tail=False)


def retag_definition(xml: str | None, object_id: str) -> str | None:
    """A definition snapshot under its exported `object_id`."""
    if xml is None:
        return None
    root = parse_xml(xml)
    if root is None:
        return xml
    root.set(OBJECT_ID, object_id)
    return etree.tostring(root, encoding="unicode", with_tail=False)


# ---------------------------------------------------------------------------
# Final assembly of preserved fragments into a generated document
# ---------------------------------------------------------------------------
def assemble_document(generated_xml: bytes, fragments: list) -> bytes:
    """Insert preserved fragments into an already-formatted generated document.

    `fragments` is `[(anchor, xml), …]`, applied in order, where `anchor` is one
    of:

        ("after", local_tag)     insert right after the root's LAST child with
                                 that local name (or at the root's start when it
                                 has none)
        ("into", local_tag)      append inside the root's child with that local
                                 name (created at the end of the root when absent)

    The generated document is parsed once, namespace-aware, and re-serialized
    WITHOUT indentation or namespace cleanup afterwards: a fragment's mixed
    content, comments and namespace bindings must come out exactly as they were
    captured, and the generated part keeps the indentation it already has.
    """
    root = etree.fromstring(generated_xml, parser=_parser())
    for anchor, xml in fragments:
        if xml is None:
            continue
        fragment = parse_xml(xml)
        if fragment is None:
            continue
        mode, tag = anchor
        if mode == "into":
            container = root.find(_q(tag))
            if container is None:
                container = etree.SubElement(root, _q(tag))
            # Sit on the container's own line rhythm: the fragment takes the
            # tail the last child had, so the closing tag keeps its indentation.
            last = container[-1] if len(container) else None
            fragment.tail = last.tail if last is not None else container.text
            if last is not None:
                last.tail = _inner_indent(container.text, last.tail)
            elif container.text is None:
                container.text = ""
            container.append(fragment)
            continue
        siblings = [child for child in root if _local(child.tag) == tag]
        if siblings:
            previous = siblings[-1]
            fragment.tail = previous.tail
            root.insert(root.index(previous) + 1, fragment)
        else:
            fragment.tail = root.text
            root.insert(0, fragment)
    return etree.tostring(root, encoding="utf-8", xml_declaration=True)


def _inner_indent(container_text, last_tail):
    """The whitespace that separates siblings inside an indented container: the
    container's leading text (one level deeper than its closing tag)."""
    return container_text if container_text is not None else last_tail


# ---------------------------------------------------------------------------
# Display summary (derived from the snapshots; nothing here is stored)
# ---------------------------------------------------------------------------
def _text(element, tag: str) -> str:
    if element is None:
        return ""
    child = element.find(_q(tag))
    return (child.text or "").strip() if child is not None else ""


def _uri_rows(element, tag: str, label: str) -> list:
    rows = []
    for position, uri_el in enumerate(element.findall(_q(tag)), start=1):
        uri = _text(uri_el, "uri")
        description = _text(uri_el, "description")
        text = ": ".join(part for part in (uri, description) if part)
        if text:
            rows.append((f"{label} ({position})" if position > 1 else label, text))
    return rows


def event_summary(element) -> dict:
    """The displayable content of one `submission_info` / `revision` element:
    a plain reading of its fields, no business rules."""
    if element is None:
        return {}
    submitter = element.find(_q(SUBMITTED_BY))
    return {
        "version": (element.get("version") or "").strip(),
        "submitted_by": (submitter.get(OBJECT_ID) or "").strip() if submitter is not None else "",
        "submitter_role": _text(submitter, "role"),
        "submitter_comment": _text(submitter, "comment"),
        "submission_date": _text(element, SUBMISSION_DATE),
        "revision_description": _text(element, REVISION_DESCRIPTION),
    }


def _person_name(element) -> str:
    name = element.find(_q("name")) if element is not None else None
    parts = [_text(name, part) for part in ("first", "middle", "last")]
    return " ".join(p for p in parts if p)


def definition_labels(provenance) -> dict:
    """`{(kind, source_id): label}` for every frozen definition: a person's
    name, an organization's name, falling back to the id. Resolved against the
    FROZEN snapshots, never against the editable People list, so an edited or
    deleted investigator cannot change what history says."""
    labels: dict = {}
    for definition in (provenance or {}).get("definitions") or []:
        kind = definition.get("object_class")
        object_id = definition.get("object_id") or ""
        el = parse_xml(definition.get("xml"))
        label = _person_name(el) if kind == KIND_PERSON else _text(el, "name")
        key = (kind, object_id)
        # A repeated source id is shown as ambiguous rather than as whichever
        # definition happened to come last.
        labels[key] = "(ambiguous id)" if key in labels else (label or object_id)
    return labels


def provenance_summary(provenance) -> dict | None:
    """Everything the read-only history panel shows, derived from the stored
    snapshots.

    None only when the dataset preserves nothing at all. A record imported with a
    root `<initial_submission>` / `<revision>` and no `<archival_info>`, or with
    nothing but `<archive_specific_content>`, is summarized too: the archive owns
    those events, so they are shown here, read-only, and never in an editor field.
    """
    if not has_preserved_content(provenance):
        return None
    archival = _snapshot_root(provenance, "archival_info")
    labels = definition_labels(provenance)

    def _who(object_id: str) -> str:
        if not object_id:
            return ""
        return labels.get((KIND_PERSON, object_id), f"{object_id} (definition not preserved)")

    def _org(object_id: str) -> str:
        if not object_id:
            return ""
        return labels.get((KIND_ORGANIZATION, object_id), f"{object_id} (definition not preserved)")

    rows: list = []
    if archival is not None:
        primary = (archival.get("primary") or "").strip()
        if primary:
            rows.append(("Primary archive", primary))
        archival_id = _text(archival, "archival_id")
        if archival_id:
            rows.append(("Archive identifier", archival_id))
        data_center = archival.find(_q("data_center"))
        if data_center is not None:
            rows.append(("Data center", _org((data_center.get(OBJECT_ID) or "").strip())))
        rows += _uri_rows(archival, "data_url", "Data URL")
        rows += _uri_rows(archival, "metadata_url", "Metadata URL")
        rows += _uri_rows(archival, "landing_page_url", "Landing page")
        rows += _uri_rows(archival, "dataset_graphic_url", "Dataset graphic")
        for tag, label in (
            ("publication_date", "Publication date"),
            ("data_revision_date", "Data revision date"),
            ("metadata_revision_date", "Metadata revision date"),
        ):
            value = _text(archival, tag)
            if value:
                rows.append((label, value))

    events: list = []
    # The imported root alternative, when it is an event: the archive's own
    # record of this submission, shown exactly as the source wrote it.
    for entry in root_candidates(provenance):
        element = parse_xml(entry.get("xml"))
        if element is None:
            continue
        tag = entry.get("tag") or _local(element.tag)
        if tag not in EVENT_KINDS:
            continue
        summary = event_summary(element)
        summary["kind"] = (
            "Imported revision" if tag == EVENT_KINDS[1] else "Imported initial submission"
        )
        summary["submitter_label"] = _who(summary["submitted_by"])
        events.append(summary)

    history = archival.find(_q("version_history")) if archival is not None else None
    if history is not None:
        # Source order, as written: the revisions first, then the original
        # submission, each shown as the record holds it.
        for el in history:
            local = _local(el.tag)
            if local not in ("revision", "submission"):
                continue
            summary = event_summary(el)
            summary["kind"] = "Revision" if local == "revision" else "Original submission"
            summary["submitter_label"] = _who(summary["submitted_by"])
            events.append(summary)

    source_metadata = _snapshot_root(provenance, "source_document_metadata")
    producer = source_metadata.find(_q("document_source")) if source_metadata is not None else None
    context = {
        "document_date": _text(source_metadata, "document_date"),
        "document_source": _org((producer.get(OBJECT_ID) or "").strip()) if producer is not None else "",
        "comment": _text(source_metadata, "comment"),
    }

    return {
        "rows": rows,
        "events": events,
        "source_context": context,
        "has_archive_specific_content": (provenance or {}).get("archive_specific_content")
        is not None,
        "has_archival_info": has_archival_info(provenance),
    }
