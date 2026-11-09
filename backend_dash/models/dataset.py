"""The persisted dataset document: its structure and its structural validation.

One stored record per dataset, as ordinary dictionaries:

    {
        "_id": ObjectId,
        "schema_version": 1,
        "metadata_profile": "ocads-v4.9",
        "owner_id": str,
        "creation_key": str,             # optional, immutable
        "revision": int,
        "created_at": datetime,          # timezone-aware UTC
        "updated_at": datetime,          # timezone-aware UTC
        "summary": {"title": str},       # DERIVED from citation "dataset_title"
        "import_source": {"type": "manual" | "xml" | "doi" | "accession",
                          "value": str | None},
        "content": {
            "people": {"items": [person, ...], "next_seq": int},
            "cited_authors": [{"object_id": str, "role": str, "comment": str}, ...],
            "citation": {"fields": [field, ...], "rows": [row_group, ...]},
            "variables": {"items": [{"instance_id", "xsi_type", "fields", "rows"}, ...],
                          "next_seq": int},
            "special": {"fields": [field, ...], "rows": [row_group, ...]},
            "provenance": dict | None,
        },
    }

    field     = {"path": str, "value": <JSON-compatible value>}
    row_group = {"path": str, "row_ids": [int, ...], "next_seq": int}

A field path such as "publications.0.description" is a STRING VALUE, never a
BSON field name, and is not decoded here. A field's value keeps its own type:
False, 0, "", None and [] are all distinct and none is coerced. An absent
row-group entry and an explicit one with `row_ids == []` are distinct too.

This is STRUCTURAL validation only. Unfinished metadata (an empty title, an
incomplete person, no variables, an unresolved author reference) is
representable; completeness and export checks belong to the metadata validator.
Person dictionaries and provenance are carried whole, with every key they
have, and checked only for the structure this module depends on plus BSON
safety.

Browser-only state (drafts, active selections, modal state, validation-attempt
flags, the browser dataset registry) is not part of this document.

Pure: no database, network, Dash or frontend imports. `bson` is used only for
`ObjectId` and for measuring the encoded size.
"""

from __future__ import annotations

import copy
import math
from datetime import datetime, timezone
from typing import Any, Literal, TypedDict

import bson
from bson import ObjectId

SCHEMA_VERSION = 1
METADATA_PROFILE = "ocads-v4.9"
IMPORT_SOURCE_TYPES = ("manual", "xml", "doi", "accession")
TITLE_PATH = "dataset_title"

# MongoDB's maximum BSON document size (16 MiB).
MAX_DOCUMENT_BYTES = 16 * 1024 * 1024

_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1

_DOCUMENT_KEYS = frozenset({
    "_id", "schema_version", "metadata_profile", "owner_id", "revision",
    "created_at", "updated_at", "summary", "import_source", "content",
})
_OPTIONAL_DOCUMENT_KEYS = frozenset({"creation_key"})
_CREATION_KEY_CHARS = frozenset("0123456789abcdef")
_CONTENT_KEYS = frozenset({
    "people", "cited_authors", "citation", "variables", "special", "provenance",
})
_FORM_KEYS = frozenset({"fields", "rows"})
_FIELD_KEYS = frozenset({"path", "value"})
_ROW_GROUP_KEYS = frozenset({"path", "row_ids", "next_seq"})
_VARIABLE_KEYS = frozenset({"instance_id", "xsi_type", "fields", "rows"})


# ---------------------------------------------------------------------------
# Declared shapes (documentation for readers and type checkers; the runtime
# checks are the validate_* functions below)
# ---------------------------------------------------------------------------
class FieldEntry(TypedDict):
    path: str
    value: Any


class RowGroup(TypedDict):
    path: str
    row_ids: list[int]
    next_seq: int


class FormContent(TypedDict):
    fields: list[FieldEntry]
    rows: list[RowGroup]


class VariableItem(TypedDict):
    instance_id: str
    xsi_type: str
    fields: list[FieldEntry]
    rows: list[RowGroup]


class VariablesContent(TypedDict):
    items: list[VariableItem]
    next_seq: int


class PeopleContent(TypedDict):
    items: list[dict]
    next_seq: int


class CitedAuthor(TypedDict, total=False):
    object_id: str
    role: str
    comment: str


class DatasetContent(TypedDict):
    people: PeopleContent
    cited_authors: list[CitedAuthor]
    citation: FormContent
    variables: VariablesContent
    special: FormContent
    provenance: dict | None


class ImportSource(TypedDict):
    type: Literal["manual", "xml", "doi", "accession"]
    value: str | None


class Summary(TypedDict):
    title: str


class DatasetDocument(TypedDict):
    _id: ObjectId
    schema_version: int
    metadata_profile: str
    owner_id: str
    revision: int
    created_at: datetime
    updated_at: datetime
    summary: Summary
    import_source: ImportSource
    content: DatasetContent


class DatasetValidationError(ValueError):
    """A stored dataset document is structurally invalid.

    `path` names the failing location (for example
    "content.variables.items[2].rows[0].row_ids[1]"). The message never
    includes metadata values.
    """

    def __init__(self, path: str, problem: str):
        self.path = path
        self.problem = problem
        super().__init__(f"{path}: {problem}")


# ---------------------------------------------------------------------------
# Small checks
# ---------------------------------------------------------------------------
def _fail(path: str, problem: str):
    raise DatasetValidationError(path, problem)


def _is_int(value) -> bool:
    # bool is an int subclass; a counter or row id is never True/False.
    return isinstance(value, int) and not isinstance(value, bool)


def _require_dict(value, path: str) -> dict:
    if not isinstance(value, dict):
        _fail(path, f"expected an object, got {type(value).__name__}")
    return value


def _require_list(value, path: str) -> list:
    if not isinstance(value, list):
        _fail(path, f"expected a list, got {type(value).__name__}")
    return value


def _require_keys(mapping: dict, expected: frozenset, path: str) -> None:
    missing = sorted(expected - mapping.keys())
    if missing:
        _fail(path, f"missing required key(s): {', '.join(missing)}")
    unexpected = sorted(str(k) for k in mapping.keys() - expected)
    if unexpected:
        _fail(path, f"unexpected key(s): {', '.join(unexpected)}")


def _require_nonblank_str(value, path: str) -> str:
    if not isinstance(value, str):
        _fail(path, f"expected a string, got {type(value).__name__}")
    if not value.strip():
        _fail(path, "must not be blank")
    return value


def _require_counter(value, path: str, *, minimum: int) -> int:
    if not _is_int(value):
        _fail(path, f"expected an integer, got {type(value).__name__}")
    if value < minimum:
        _fail(path, f"must be >= {minimum}")
    if value > _INT64_MAX:
        _fail(path, "exceeds the 64-bit integer range")
    return value


def _require_aware_datetime(value, path: str) -> datetime:
    if not isinstance(value, datetime):
        _fail(path, f"expected a datetime, got {type(value).__name__}")
    if value.tzinfo is None or value.utcoffset() is None:
        _fail(path, "must be timezone-aware")
    return value


def validate_creation_key(value, path: str = "creation_key") -> str:
    """Exactly 32 lowercase hex characters (the form of `uuid.uuid4().hex`)."""
    if not isinstance(value, str):
        _fail(path, f"expected a string, got {type(value).__name__}")
    if len(value) != 32 or not set(value) <= _CREATION_KEY_CHARS:
        _fail(path, "must be 32 lowercase hexadecimal characters")
    return value


def _validate_key(key, path: str) -> None:
    if not isinstance(key, str):
        _fail(path, f"object keys must be strings, got {type(key).__name__}")
    if "\x00" in key:
        _fail(path, "object keys must not contain NUL characters")
    if key.startswith("$"):
        _fail(path, "object keys must not start with '$'")
    if "." in key:
        _fail(path, "object keys must not contain '.'")


def validate_json_value(value, path: str) -> None:
    """A JSON-compatible value that BSON stores and returns unchanged.

    Accepts None, bool, int (64-bit range), finite float, str, list and dict
    with BSON-safe string keys, recursively. Anything else (tuples, sets,
    bytes, datetimes, Decimal, ObjectId, NaN/Infinity, ...) is rejected rather
    than coerced, so a value always reads back with its original type.
    """
    if value is None or isinstance(value, (bool, str)):
        return
    if isinstance(value, int):
        if not _INT64_MIN <= value <= _INT64_MAX:
            _fail(path, "integer exceeds the 64-bit range")
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            _fail(path, "numbers must be finite")
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            validate_json_value(item, f"{path}[{i}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            _validate_key(key, path)
            validate_json_value(item, f"{path}.{key}")
        return
    _fail(path, f"unsupported value type {type(value).__name__}")


# ---------------------------------------------------------------------------
# Shared form helpers (citation, special, and every variable)
# ---------------------------------------------------------------------------
def validate_fields(fields, path: str) -> None:
    """A list of {"path", "value"} entries with unique, nonblank paths."""
    _require_list(fields, path)
    seen: set[str] = set()
    for i, entry in enumerate(fields):
        entry_path = f"{path}[{i}]"
        _require_dict(entry, entry_path)
        _require_keys(entry, _FIELD_KEYS, entry_path)
        field_path = _require_nonblank_str(entry["path"], f"{entry_path}.path")
        if field_path in seen:
            _fail(f"{entry_path}.path", "duplicate field path in this list")
        seen.add(field_path)
        validate_json_value(entry["value"], f"{entry_path}.value")


def validate_row_groups(rows, path: str) -> None:
    """A list of {"path", "row_ids", "next_seq"} entries with unique paths."""
    _require_list(rows, path)
    seen: set[str] = set()
    for i, group in enumerate(rows):
        group_path = f"{path}[{i}]"
        _require_dict(group, group_path)
        _require_keys(group, _ROW_GROUP_KEYS, group_path)
        row_path = _require_nonblank_str(group["path"], f"{group_path}.path")
        if row_path in seen:
            _fail(f"{group_path}.path", "duplicate row-group path in this list")
        seen.add(row_path)
        row_ids = _require_list(group["row_ids"], f"{group_path}.row_ids")
        seen_ids: set[int] = set()
        for j, row_id in enumerate(row_ids):
            id_path = f"{group_path}.row_ids[{j}]"
            _require_counter(row_id, id_path, minimum=0)
            if row_id in seen_ids:
                _fail(id_path, "duplicate row id")
            seen_ids.add(row_id)
        _require_counter(group["next_seq"], f"{group_path}.next_seq", minimum=0)


def _validate_form(form, path: str) -> None:
    _require_dict(form, path)
    _require_keys(form, _FORM_KEYS, path)
    validate_fields(form["fields"], f"{path}.fields")
    validate_row_groups(form["rows"], f"{path}.rows")


# ---------------------------------------------------------------------------
# Content
# ---------------------------------------------------------------------------
def empty_content() -> dict:
    """A blank dataset's content. Fresh, independent containers every call."""
    return {
        "people": {"items": [], "next_seq": 1},
        "cited_authors": [],
        "citation": {"fields": [], "rows": []},
        "variables": {"items": [], "next_seq": 1},
        "special": {"fields": [], "rows": []},
        "provenance": None,
    }


def _validate_people(people, path: str) -> None:
    _require_dict(people, path)
    _require_keys(people, frozenset({"items", "next_seq"}), path)
    items = _require_list(people["items"], f"{path}.items")
    seen: set[str] = set()
    for i, person in enumerate(items):
        person_path = f"{path}.items[{i}]"
        # The whole record is kept as-is; only its identity is structural.
        _require_dict(person, person_path)
        if "object_id" not in person:
            _fail(person_path, "missing required key: object_id")
        object_id = _require_nonblank_str(person["object_id"], f"{person_path}.object_id")
        if object_id in seen:
            _fail(f"{person_path}.object_id", "duplicate person object_id")
        seen.add(object_id)
        validate_json_value(person, person_path)
    _require_counter(people["next_seq"], f"{path}.next_seq", minimum=1)


def _validate_cited_authors(authors, path: str) -> None:
    # Order is meaningful and references may be unresolved or repeated; the
    # metadata validator reports those later. role/comment may be absent.
    _require_list(authors, path)
    for i, ref in enumerate(authors):
        ref_path = f"{path}[{i}]"
        _require_dict(ref, ref_path)
        if "object_id" not in ref:
            _fail(ref_path, "missing required key: object_id")
        _require_nonblank_str(ref["object_id"], f"{ref_path}.object_id")
        for key in ("role", "comment"):
            if key in ref and not isinstance(ref[key], str):
                _fail(f"{ref_path}.{key}", f"expected a string, got {type(ref[key]).__name__}")
        validate_json_value(ref, ref_path)


def _validate_variables(variables, path: str) -> None:
    _require_dict(variables, path)
    _require_keys(variables, frozenset({"items", "next_seq"}), path)
    items = _require_list(variables["items"], f"{path}.items")
    seen: set[str] = set()
    for i, item in enumerate(items):
        item_path = f"{path}.items[{i}]"
        _require_dict(item, item_path)
        _require_keys(item, _VARIABLE_KEYS, item_path)
        instance_id = _require_nonblank_str(item["instance_id"], f"{item_path}.instance_id")
        if instance_id in seen:
            _fail(f"{item_path}.instance_id", "duplicate variable instance_id")
        seen.add(instance_id)
        # Any concrete type string is representable; dispatch is not decided here.
        _require_nonblank_str(item["xsi_type"], f"{item_path}.xsi_type")
        validate_fields(item["fields"], f"{item_path}.fields")
        validate_row_groups(item["rows"], f"{item_path}.rows")
    _require_counter(variables["next_seq"], f"{path}.next_seq", minimum=1)


def validate_content(content: dict, path: str = "content") -> None:
    """Structural check of a dataset's `content`. Raises DatasetValidationError."""
    _require_dict(content, path)
    _require_keys(content, _CONTENT_KEYS, path)
    _validate_people(content["people"], f"{path}.people")
    _validate_cited_authors(content["cited_authors"], f"{path}.cited_authors")
    _validate_form(content["citation"], f"{path}.citation")
    _validate_variables(content["variables"], f"{path}.variables")
    _validate_form(content["special"], f"{path}.special")
    provenance = content["provenance"]
    if provenance is not None:
        _require_dict(provenance, f"{path}.provenance")
        validate_json_value(provenance, f"{path}.provenance")


def derive_title(content: dict) -> str:
    """summary.title: the saved citation "dataset_title" value, else ""."""
    for entry in content["citation"]["fields"]:
        if entry["path"] == TITLE_PATH:
            value = entry["value"]
            return value if isinstance(value, str) else ""
    return ""


# ---------------------------------------------------------------------------
# Document envelope
# ---------------------------------------------------------------------------
def _validate_import_source(source, path: str) -> None:
    _require_dict(source, path)
    _require_keys(source, frozenset({"type", "value"}), path)
    if source["type"] not in IMPORT_SOURCE_TYPES:
        _fail(f"{path}.type", f"must be one of: {', '.join(IMPORT_SOURCE_TYPES)}")
    value = source["value"]
    if value is not None and not isinstance(value, str):
        _fail(f"{path}.value", f"expected a string or null, got {type(value).__name__}")


def validate_dataset(document: dict) -> None:
    """Structural check of a complete stored document, including BSON size.

    Unsupported schema versions or profiles are rejected, never rewritten.
    Performs no database activity.
    """
    _require_dict(document, "document")
    _require_keys(
        {k: v for k, v in document.items() if k not in _OPTIONAL_DOCUMENT_KEYS},
        _DOCUMENT_KEYS,
        "document",
    )
    if "creation_key" in document:
        validate_creation_key(document["creation_key"], "creation_key")

    if not isinstance(document["_id"], ObjectId):
        _fail("_id", f"expected an ObjectId, got {type(document['_id']).__name__}")
    version = document["schema_version"]
    if not _is_int(version) or version != SCHEMA_VERSION:
        _fail("schema_version", f"unsupported schema version (supported: {SCHEMA_VERSION})")
    if document["metadata_profile"] != METADATA_PROFILE:
        _fail("metadata_profile", f"unsupported metadata profile (supported: {METADATA_PROFILE})")
    _require_nonblank_str(document["owner_id"], "owner_id")
    _require_counter(document["revision"], "revision", minimum=1)
    _require_aware_datetime(document["created_at"], "created_at")
    _require_aware_datetime(document["updated_at"], "updated_at")
    _validate_import_source(document["import_source"], "import_source")

    validate_content(document["content"], "content")

    summary = _require_dict(document["summary"], "summary")
    _require_keys(summary, frozenset({"title"}), "summary")
    if not isinstance(summary["title"], str):
        _fail("summary.title", f"expected a string, got {type(summary['title']).__name__}")
    if summary["title"] != derive_title(document["content"]):
        _fail("summary.title", f'must equal the citation "{TITLE_PATH}" value')

    size = len(bson.encode(document))
    if size > MAX_DOCUMENT_BYTES:
        _fail(
            "document",
            f"encoded size {size} bytes exceeds the {MAX_DOCUMENT_BYTES}-byte MongoDB limit",
        )


def new_dataset(
    *,
    owner_id: str,
    content: dict | None = None,
    import_source: dict | None = None,
    now: datetime | None = None,
    creation_key: str | None = None,
) -> dict:
    """A new, validated, not-yet-stored dataset document (revision 1).

    `owner_id` comes from the caller's controlled server identity; there is no
    default owner. `content` and `import_source` are deep-copied, so later
    changes by the caller never reach the returned document.
    """
    _require_nonblank_str(owner_id, "owner_id")
    if creation_key is not None:
        validate_creation_key(creation_key)
    if now is None:
        instant = datetime.now(timezone.utc)
    else:
        instant = _require_aware_datetime(now, "now").astimezone(timezone.utc)

    body = empty_content() if content is None else copy.deepcopy(content)
    source = (
        {"type": "manual", "value": None}
        if import_source is None
        else copy.deepcopy(import_source)
    )

    # Validate the content first so a malformed one reports its own path,
    # not a KeyError from deriving the title.
    validate_content(body, "content")

    document = {
        "_id": ObjectId(),
        "schema_version": SCHEMA_VERSION,
        "metadata_profile": METADATA_PROFILE,
        "owner_id": owner_id,
        "revision": 1,
        "created_at": instant,
        "updated_at": instant,
        "summary": {"title": derive_title(body)},
        "import_source": source,
        "content": body,
    }
    if creation_key is not None:
        document["creation_key"] = creation_key
    validate_dataset(document)
    return document
