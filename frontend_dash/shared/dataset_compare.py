"""Compare two committed dataset snapshots for the "Compare with latest" dialog.

`compare_snapshots(local, latest)` takes the browser editor's committed stores
for one dataset (the local working copy and the latest saved version) and
returns plain JSON-serializable data grouped by editor section, so a user can
see what accepting either version would replace.

Rules: blank values (None, whitespace-only text, empty list) are equal to each
other; `False`/`0` are real values and a bool never equals an int. People and
variables are matched by their stable ids, never by position. Field labels come
from the backend descriptors when they resolve and fall back to the dotted path.
Nothing here imports Dash, mutates its inputs, or raises on malformed input.

"added" means present only in the local version, "removed" only in latest.
"""

import json

from backend_dash.domain import descriptor_index

SECTION_ORDER = ("investigators", "citation", "variables", "extensions", "provenance")
SECTION_TITLES = {"investigators": "Investigators", "citation": "Dataset Information",
                  "variables": "Variables", "extensions": "Special Sections",
                  "provenance": "Imported archive history"}
MAX_CHANGES_PER_SECTION = 40
_MAX_TEXT = 120


# ---------------------------------------------------------------- value helpers

def _is_blank(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return len(value) == 0
    return False


def _same_value(left, right) -> bool:
    if _is_blank(left) and _is_blank(right):
        return True
    if isinstance(left, bool) != isinstance(right, bool):
        return False
    return left == right


def _clip(text: str) -> str:
    return text if len(text) <= _MAX_TEXT else text[:_MAX_TEXT - 1] + "…"


def _show(value) -> str:
    """Short display string for a stored value ("" for absent/blank)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        text = "Yes" if value else "No"
    elif isinstance(value, (list, tuple)):
        text = ", ".join(_show(v) for v in value)
    elif isinstance(value, dict):
        text = json.dumps(value, sort_keys=True, default=str)
    else:
        text = str(value)
    return _clip(text)


def _change(label, kind, local="", latest="") -> dict:
    return {"label": _clip(str(label)), "change": kind, "local": _clip(local), "latest": _clip(latest)}


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _list(value) -> list:
    return value if isinstance(value, (list, tuple)) else []


def _flatten(value, prefix="") -> dict:
    """Flatten nested dicts/lists to {"a.0.b": leaf}; empty containers vanish."""
    if isinstance(value, dict):
        out = {}
        for key, child in value.items():
            out.update(_flatten(child, f"{prefix}.{key}" if prefix else str(key)))
        return out
    if isinstance(value, (list, tuple)):
        out = {}
        for i, child in enumerate(value):
            out.update(_flatten(child, f"{prefix}.{i}" if prefix else str(i)))
        return out
    return {prefix: value}


# --------------------------------------------------------------- label lookup

def _leaves(descriptor) -> dict:
    try:
        return descriptor_index.leaf_index(descriptor)
    except Exception:
        return {}


def _field_label(leaves: dict, path: str) -> str:
    """Descriptor label for `path` (qualified by row number), else the path."""
    try:
        leaf = descriptor_index.leaf_for(leaves, path)
        label = (leaf or {}).get("label")
        if isinstance(label, str) and label.strip():
            return label.strip()
    except Exception:
        pass
    return path


def _array_label(leaves: dict, path: str) -> str:
    """Best label for an array path: its own path, prefixed by nothing fancy."""
    return path.replace("_", " ").replace(".", " › ")


def _section_descriptors() -> tuple:
    """(citation_leaves, special_leaves); empty dicts when unavailable."""
    try:
        from backend_dash.descriptors.citation import CITATION_DESCRIPTOR
        from backend_dash.descriptors.special_sections import SPECIAL_SECTIONS_DESCRIPTOR
        return _leaves(CITATION_DESCRIPTOR), _leaves(SPECIAL_SECTIONS_DESCRIPTOR)
    except Exception:
        return {}, {}


def _variable_leaves(xsi_type) -> dict:
    try:
        from backend_dash.descriptors.variable_types import VARIABLE_TYPE_BY_XSI
        entry = VARIABLE_TYPE_BY_XSI.get(xsi_type)
        return _leaves(entry["descriptor"]) if entry else {}
    except Exception:
        return {}


# ------------------------------------------------------------- row structure

def _row_ids(values: dict, arrays: dict, path: str) -> list:
    """Effective row ids of `path`: explicit `row_ids`, else value-key indices."""
    explicit = _dict(_dict(arrays).get(path)).get("row_ids")
    if isinstance(explicit, (list, tuple)):
        return list(explicit)
    prefix = path + "."
    found = set()
    for key in _dict(values):
        if isinstance(key, str) and key.startswith(prefix):
            head = key[len(prefix):].split(".", 1)[0]
            if head.isdigit():
                found.add(int(head))
    return sorted(found)


def _row_changes(label_for, l_vals, l_arrays, r_vals, r_arrays, prefix="") -> list:
    """One change per array path whose effective row-id sequence differs."""
    paths = set(_dict(l_arrays)) | set(_dict(r_arrays))
    changes = []
    for path in sorted(p for p in paths if isinstance(p, str)):
        mine, theirs = _row_ids(l_vals, l_arrays, path), _row_ids(r_vals, r_arrays, path)
        if mine == theirs:
            continue
        if sorted(mine, key=str) == sorted(theirs, key=str):
            kind, a, b = "reordered", ", ".join(map(str, mine)), ", ".join(map(str, theirs))
        else:
            kind = "changed"
            a, b = f"{len(mine)} rows", f"{len(theirs)} rows"
        changes.append(_change(f"{prefix}{label_for(path)} rows", kind, a, b))
    return changes


def _value_changes(label_for, local: dict, latest: dict, prefix="") -> list:
    changes = []
    for key in sorted(set(local) | set(latest), key=str):
        mine, theirs = local.get(key), latest.get(key)
        if _same_value(mine, theirs):
            continue
        if _is_blank(theirs) and not _is_blank(mine):
            kind = "added"
        elif _is_blank(mine) and not _is_blank(theirs):
            kind = "removed"
        else:
            kind = "changed"
        changes.append(_change(f"{prefix}{label_for(str(key))}", kind, _show(mine), _show(theirs)))
    return changes


# -------------------------------------------------------------------- sections

def _person_name(person, fallback="") -> str:
    person = _dict(person)
    name = " ".join(str(person.get(k)).strip() for k in ("first_name", "last_name")
                    if not _is_blank(person.get(k)))
    return name or str(person.get("object_id") or fallback)


def _people_map(snapshot: dict) -> dict:
    people = {}
    for person in _list(_dict(snapshot.get("people")).get("people")):
        if isinstance(person, dict) and person.get("object_id") is not None:
            people.setdefault(person["object_id"], person)
    return people


def _compare_investigators(local: dict, latest: dict) -> list:
    mine, theirs = _people_map(local), _people_map(latest)
    changes = []
    for oid in [*mine, *(o for o in theirs if o not in mine)]:
        if oid not in theirs:
            changes.append(_change(_person_name(mine[oid], oid), "added", _person_name(mine[oid], oid)))
        elif oid not in mine:
            changes.append(_change(_person_name(theirs[oid], oid), "removed", "", _person_name(theirs[oid], oid)))
        else:
            name = _person_name(mine[oid], oid)
            a, b = _flatten(mine[oid]), _flatten(theirs[oid])
            for path in sorted(set(a) | set(b)):
                if not _same_value(a.get(path), b.get(path)):
                    changes.append(_change(f"{name} › {path}", "changed",
                                           _show(a.get(path)), _show(b.get(path))))
    order_l = [o for o in mine if o in theirs]
    order_r = [o for o in theirs if o in mine]
    if order_l != order_r:
        changes.append(_change("Investigator order", "reordered",
                               ", ".join(_person_name(mine[o], o) for o in order_l),
                               ", ".join(_person_name(theirs[o], o) for o in order_r)))

    def authors(snapshot, people):
        rows = [(a.get("object_id"), a.get("role"), a.get("comment"))
                for a in _list(_dict(snapshot.get("cited_authors")).get("authors")) if isinstance(a, dict)]
        norm = [(o, r or "", c or "") for o, r, c in rows]
        return norm, ", ".join(_person_name(people.get(o), str(o)) for o, _, _ in norm)

    rows_l, text_l = authors(local, mine)
    rows_r, text_r = authors(latest, theirs)
    if rows_l != rows_r:
        same_members = sorted(rows_l, key=str) == sorted(rows_r, key=str)
        changes.append(_change("Cited authors", "reordered" if same_members else "changed", text_l, text_r))
    return changes


def _compare_flat(local: dict, latest: dict, values_key: str, arrays_key: str, leaves: dict) -> list:
    l_vals, r_vals = _dict(local.get(values_key)), _dict(latest.get(values_key))
    label_for = lambda p: _field_label(leaves, p)  # noqa: E731
    return (_value_changes(label_for, l_vals, r_vals)
            + _row_changes(lambda p: _array_label(leaves, p), l_vals, _dict(local.get(arrays_key)),
                           r_vals, _dict(latest.get(arrays_key))))


def _variable_map(snapshot: dict) -> dict:
    out = {}
    for var in _list(_dict(snapshot.get("variables")).get("variables")):
        if isinstance(var, dict) and var.get("instance_id") is not None:
            out.setdefault(var["instance_id"], var)
    return out


def _variable_label(var: dict, values: dict) -> str:
    name = _dict(values).get("standard_name.term")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return f"{var.get('xsi_type') or 'variable'} ({var.get('instance_id')})"


def _compare_variables(local: dict, latest: dict) -> list:
    mine, theirs = _variable_map(local), _variable_map(latest)
    l_vals, r_vals = _dict(local.get("variable_values")), _dict(latest.get("variable_values"))
    l_arr, r_arr = _dict(local.get("variable_arrays")), _dict(latest.get("variable_arrays"))
    changes = []
    for iid in [*mine, *(i for i in theirs if i not in mine)]:
        if iid not in theirs:
            label = _variable_label(mine[iid], _dict(l_vals.get(iid)))
            changes.append(_change(label, "added", label))
            continue
        if iid not in mine:
            label = _variable_label(theirs[iid], _dict(r_vals.get(iid)))
            changes.append(_change(label, "removed", "", label))
            continue
        lv, rv = _dict(l_vals.get(iid)), _dict(r_vals.get(iid))
        label = _variable_label(mine[iid], lv)
        if mine[iid].get("xsi_type") != theirs[iid].get("xsi_type"):
            changes.append(_change(f"{label} › type", "changed",
                                   str(mine[iid].get("xsi_type") or ""), str(theirs[iid].get("xsi_type") or "")))
        leaves = _variable_leaves(mine[iid].get("xsi_type"))
        prefix = f"{label} › "
        changes += _value_changes(lambda p: _field_label(leaves, p), lv, rv, prefix)
        changes += _row_changes(lambda p: _array_label(leaves, p), lv, _dict(l_arr.get(iid)),
                                rv, _dict(r_arr.get(iid)), prefix)
    order_l = [i for i in mine if i in theirs]
    order_r = [i for i in theirs if i in mine]
    if order_l != order_r:
        changes.append(_change("Variable order", "reordered",
                               ", ".join(_variable_label(mine[i], _dict(l_vals.get(i))) for i in order_l),
                               ", ".join(_variable_label(theirs[i], _dict(r_vals.get(i))) for i in order_r)))
    return changes


def _compare_provenance(local: dict, latest: dict) -> list:
    mine, theirs = local.get("provenance"), latest.get("provenance")
    if mine == theirs:
        return []
    state = lambda v: "none" if v is None else "present"  # noqa: E731
    if (mine is None) != (theirs is None):
        return [_change("Archive history", "added" if theirs is None else "removed",
                        state(mine), state(theirs))]
    return [_change("Archive history", "changed", "differs", "differs")]


# ------------------------------------------------------------------- public API

def compare_snapshots(local: dict, latest: dict) -> list:
    """Sections that differ between two committed snapshots, in SECTION_ORDER.

    Returns `[{"section", "title", "changes", "truncated"}]`; each change is
    `{"label", "change", "local", "latest"}` (see module docstring). Sections
    with no difference are omitted. Never raises.
    """
    local, latest = _dict(local), _dict(latest)
    try:
        citation_leaves, special_leaves = _section_descriptors()
    except Exception:
        citation_leaves, special_leaves = {}, {}
    builders = {
        "investigators": lambda: _compare_investigators(local, latest),
        "citation": lambda: _compare_flat(local, latest, "citation", "citation_arrays", citation_leaves),
        "variables": lambda: _compare_variables(local, latest),
        "extensions": lambda: _compare_flat(local, latest, "special_values", "extensions_arrays", special_leaves),
        "provenance": lambda: _compare_provenance(local, latest),
    }
    raw_keys = {
        "investigators": ("people", "cited_authors"),
        "citation": ("citation", "citation_arrays"),
        "variables": ("variables", "variable_values", "variable_arrays"),
        "extensions": ("special_values", "extensions_arrays"),
        "provenance": ("provenance",),
    }
    result = []
    for section in SECTION_ORDER:
        try:
            changes = builders[section]()
        except Exception:
            try:
                differs = any(local.get(k) != latest.get(k) for k in raw_keys[section])
            except Exception:
                differs = True
            changes = [_change("Section content", "changed", "could not be compared")] if differs else []
        if changes:
            result.append({"section": section, "title": SECTION_TITLES[section],
                           "changes": changes[:MAX_CHANGES_PER_SECTION],
                           "truncated": max(0, len(changes) - MAX_CHANGES_PER_SECTION)})
    return result
