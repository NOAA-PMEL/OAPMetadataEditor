"""Committed editor stores <-> stored dataset content.

`encode_committed(snapshot)` turns the COMMITTED editor stores into the
`content` structure `backend_dash.models.dataset.validate_content` accepts, and
`decode_content(content)` turns that structure back into the same ten committed
store payloads:

    people             {"people": [person, ...], "next_seq": int}
    cited_authors      {"authors": [reference, ...]}
    citation           {field_path: value}
    citation_arrays    {array_path: {"row_ids": [int, ...], "next_seq": int}}
    variables          {"variables": [{"instance_id", "xsi_type"}, ...], "next_seq": int}
    variable_values    {instance_id: {field_path: value}}
    variable_arrays    {instance_id: {array_path: {"row_ids", "next_seq"}}}
    special_values     {field_path: value}
    extensions_arrays  {array_path: {"row_ids", "next_seq"}}
    provenance         dict | None

Only those keys are read. Drafts, active selections, validation flags, the
filename fallback and any other snapshot key are ignored: deciding what has been
committed is the caller's job, so nothing here reads or merges a draft, applies
descriptor defaults, assembles an effective document or finalizes a snapshot.

Everything else is carried verbatim, in its own order: whole person and
author-reference dictionaries (including omitted role/comment), duplicate or
unresolved references, every field path (known to a descriptor or not), falsy
values, sparse and reordered row ids, counters and provenance strings. Nothing
is sanitized, filtered, sorted, renumbered or regenerated.

Exactly TWO normalizations are applied:

1. A row-group entry that omits `next_seq` gets `max(row_ids, default=-1) + 1`
   (on encode). A supplied `next_seq` is kept as-is.
2. Decoding materializes an empty `{}` `variable_values` and `variable_arrays`
   bucket for every registered variable that had none, so a missing bucket and
   an empty one read back the same.

A row group absent from a mapping stays absent; one with `row_ids == []` stays
explicit. No row group is ever inferred from dotted field paths.

Pure: no database, Dash or frontend imports. Inputs are never mutated, and
outputs never alias them.
"""

from __future__ import annotations

import copy

from backend_dash.models import dataset as dataset_model

COMMITTED_KEYS = (
    "people",
    "cited_authors",
    "citation",
    "citation_arrays",
    "variables",
    "variable_values",
    "variable_arrays",
    "special_values",
    "extensions_arrays",
    "provenance",
)

_ROW_ENTRY_KEYS = frozenset({"row_ids", "next_seq"})
_REGISTRY_ENTRY_KEYS = frozenset({"instance_id", "xsi_type"})


def _fail(path: str, problem: str):
    raise dataset_model.DatasetValidationError(path, problem)


def _require_mapping(value, path: str) -> dict:
    if not isinstance(value, dict):
        _fail(path, f"expected an object, got {type(value).__name__}")
    return value


def _require_list(value, path: str) -> list:
    if not isinstance(value, list):
        _fail(path, f"expected a list, got {type(value).__name__}")
    return value


def _require_exact_keys(mapping: dict, expected: frozenset, path: str, *, optional=frozenset()):
    missing = sorted(expected - mapping.keys())
    if missing:
        _fail(path, f"missing required key(s): {', '.join(missing)}")
    unexpected = sorted(str(k) for k in mapping.keys() - expected - optional)
    if unexpected:
        _fail(path, f"unexpected key(s): {', '.join(unexpected)}")


def _require_str_keys(mapping: dict, path: str) -> None:
    for key in mapping:
        if not isinstance(key, str):
            _fail(path, f"keys must be strings, got {type(key).__name__}")


# ---------------------------------------------------------------------------
# Shared conversions (citation, special sections and every variable)
# ---------------------------------------------------------------------------
def _encode_fields(values, path: str) -> list:
    """{field_path: value} -> [{"path", "value"}], in mapping order.

    Values are deep-copied as they are; the model validates their types.
    """
    _require_mapping(values, path)
    _require_str_keys(values, path)
    return [{"path": key, "value": copy.deepcopy(value)} for key, value in values.items()]


def _decode_fields(fields: list) -> dict:
    """[{"path", "value"}] -> {field_path: value}. Paths are already unique."""
    return {entry["path"]: copy.deepcopy(entry["value"]) for entry in fields}


def _encode_rows(arrays, path: str) -> list:
    """{array_path: {"row_ids", "next_seq"?}} -> [{"path", "row_ids", "next_seq"}].

    Row ids are checked before a missing counter is derived from them; a
    supplied counter is kept (the model validates its range).
    """
    _require_mapping(arrays, path)
    _require_str_keys(arrays, path)
    rows = []
    for array_path, entry in arrays.items():
        entry_path = f"{path}.{array_path}"
        _require_mapping(entry, entry_path)
        _require_exact_keys(entry, frozenset({"row_ids"}), entry_path, optional=_ROW_ENTRY_KEYS)
        row_ids = _require_list(entry["row_ids"], f"{entry_path}.row_ids")
        for i, row_id in enumerate(row_ids):
            if not isinstance(row_id, int) or isinstance(row_id, bool) or row_id < 0:
                _fail(f"{entry_path}.row_ids[{i}]", "row ids must be nonnegative integers")
        next_seq = entry["next_seq"] if "next_seq" in entry else max(row_ids, default=-1) + 1
        rows.append({"path": array_path, "row_ids": list(row_ids), "next_seq": next_seq})
    return rows


def _decode_rows(rows: list) -> dict:
    """[{"path", "row_ids", "next_seq"}] -> {array_path: {"row_ids", "next_seq"}}."""
    return {
        group["path"]: {"row_ids": list(group["row_ids"]), "next_seq": group["next_seq"]}
        for group in rows
    }


def _encode_form(values, arrays, values_path: str, arrays_path: str) -> dict:
    return {
        "fields": _encode_fields(values, values_path),
        "rows": _encode_rows(arrays, arrays_path),
    }


def _decode_form(form: dict) -> tuple[dict, dict]:
    return _decode_fields(form["fields"]), _decode_rows(form["rows"])


# ---------------------------------------------------------------------------
# Registries
# ---------------------------------------------------------------------------
def _encode_people(people) -> dict:
    _require_mapping(people, "people")
    _require_exact_keys(people, frozenset({"people", "next_seq"}), "people")
    items = _require_list(people["people"], "people.people")
    return {"items": copy.deepcopy(items), "next_seq": people["next_seq"]}


def _encode_cited_authors(cited) -> list:
    _require_mapping(cited, "cited_authors")
    _require_exact_keys(cited, frozenset({"authors"}), "cited_authors")
    return copy.deepcopy(_require_list(cited["authors"], "cited_authors.authors"))


def _encode_variables(registry, values_by_id, arrays_by_id) -> dict:
    _require_mapping(registry, "variables")
    _require_exact_keys(registry, frozenset({"variables", "next_seq"}), "variables")
    entries = _require_list(registry["variables"], "variables.variables")
    _require_mapping(values_by_id, "variable_values")
    _require_mapping(arrays_by_id, "variable_arrays")

    registered = set()
    items = []
    for i, entry in enumerate(entries):
        entry_path = f"variables.variables[{i}]"
        _require_mapping(entry, entry_path)
        _require_exact_keys(entry, _REGISTRY_ENTRY_KEYS, entry_path)
        instance_id = entry["instance_id"]
        if not isinstance(instance_id, str):
            _fail(
                f"{entry_path}.instance_id",
                f"expected a string, got {type(instance_id).__name__}",
            )
        registered.add(instance_id)
        # A variable with no bucket yet has no committed values / rows.
        values = values_by_id[instance_id] if instance_id in values_by_id else {}
        arrays = arrays_by_id[instance_id] if instance_id in arrays_by_id else {}
        form = _encode_form(
            values,
            arrays,
            f"variable_values.{instance_id}",
            f"variable_arrays.{instance_id}",
        )
        items.append({
            "instance_id": instance_id,
            "xsi_type": entry["xsi_type"],
            "fields": form["fields"],
            "rows": form["rows"],
        })

    # A bucket for an unregistered variable would be dropped silently; refuse it.
    for store, buckets in (("variable_values", values_by_id), ("variable_arrays", arrays_by_id)):
        for instance_id in buckets:
            if instance_id not in registered:
                _fail(f"{store}.{instance_id}", "no variable with this instance_id is registered")

    return {"items": items, "next_seq": registry["next_seq"]}


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------
def encode_committed(snapshot: dict) -> dict:
    """The committed stores of `snapshot` -> validated stored `content`.

    Raises `DatasetValidationError` for a missing committed key or any
    structural problem; the input is never modified.
    """
    _require_mapping(snapshot, "snapshot")
    missing = [key for key in COMMITTED_KEYS if key not in snapshot]
    if missing:
        _fail("snapshot", f"missing committed key(s): {', '.join(missing)}")

    provenance = snapshot["provenance"]
    if provenance is not None:
        _require_mapping(provenance, "provenance")

    content = {
        "people": _encode_people(snapshot["people"]),
        "cited_authors": _encode_cited_authors(snapshot["cited_authors"]),
        "citation": _encode_form(
            snapshot["citation"], snapshot["citation_arrays"], "citation", "citation_arrays"
        ),
        "variables": _encode_variables(
            snapshot["variables"], snapshot["variable_values"], snapshot["variable_arrays"]
        ),
        "special": _encode_form(
            snapshot["special_values"],
            snapshot["extensions_arrays"],
            "special_values",
            "extensions_arrays",
        ),
        "provenance": copy.deepcopy(provenance),
    }
    dataset_model.validate_content(content)
    return content


def decode_content(content: dict) -> dict:
    """Validated stored `content` -> the ten committed store payloads.

    Validates first, so duplicate paths are refused instead of collapsing into
    one dictionary key. Every registered variable gets a value and an array
    bucket. The input is never modified.
    """
    dataset_model.validate_content(content)

    citation, citation_arrays = _decode_form(content["citation"])
    special_values, extensions_arrays = _decode_form(content["special"])

    registry = []
    variable_values = {}
    variable_arrays = {}
    for item in content["variables"]["items"]:
        instance_id = item["instance_id"]
        registry.append({"instance_id": instance_id, "xsi_type": item["xsi_type"]})
        variable_values[instance_id], variable_arrays[instance_id] = _decode_form(item)

    return {
        "people": {
            "people": copy.deepcopy(content["people"]["items"]),
            "next_seq": content["people"]["next_seq"],
        },
        "cited_authors": {"authors": copy.deepcopy(content["cited_authors"])},
        "citation": citation,
        "citation_arrays": citation_arrays,
        "variables": {"variables": registry, "next_seq": content["variables"]["next_seq"]},
        "variable_values": variable_values,
        "variable_arrays": variable_arrays,
        "special_values": special_values,
        "extensions_arrays": extensions_arrays,
        "provenance": copy.deepcopy(content["provenance"]),
    }
