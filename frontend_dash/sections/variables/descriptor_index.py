"""Feature-local, pure lookups into the six variable descriptors
(`descriptors/*_variable.py`, registered in `descriptors/variable_types.py`).

Variables has six interchangeable descriptors sharing base paths
(`standard_name`, `units`, …), so a lookup keyed only by path/key would be
ambiguous across types: every lookup here is scoped by the ACTIVE variable's
`xsi_type` and resolved from that type's (static) descriptor tree, independent
of what has rendered.

The descriptor TRAVERSAL itself is not written out here: `array_item` and
`conditions` are thin adapters over `shared.descriptor_index`, which walks a
descriptor with exactly the same path arithmetic. This module keeps only what is
genuinely Variables-specific: resolving `xsi_type` to a descriptor, the lazy
per-type caches, this tab's narrower array-path scope (see `_build_index`), and
the pristine/blank-value walk, whose per-leaf output the shared indexes do not
produce.

No `dash` imports of its own (only `join_path`, a pure string helper, from
`shared.form_engine`, plus the shared indexer and its row-template resolver), and
no side effects beyond the lazy per-type caches below.
"""

from backend_dash.descriptors.variable_types import VARIABLE_TYPES, variable_type
from backend_dash.descriptors.vocab import BOOLEAN_VALUE_TYPE
from backend_dash.domain import descriptor_index as shared_index
from backend_dash.domain.descriptor_index import ROW_WILDCARD, condition_for  # noqa: F401 - re-exported
from backend_dash.domain.field_rules import join_path
from backend_dash.domain.value_units import unit_path

# xsi_type -> {array_path: item_descriptor}, built lazily on first lookup for
# that type and cached for the lifetime of the process (descriptors are
# static module-level data, so nothing ever invalidates this).
_ARRAY_ITEM_CACHE: dict[str, dict[str, dict]] = {}

# xsi_type -> {condition_key: when}, same lazy per-type caching as above.
_CONDITIONS_CACHE: dict[str, dict[str, dict]] = {}


def _build_index(xsi_type: str) -> dict[str, dict]:
    """`{array_path: item_descriptor}` for `xsi_type`, from the shared walker.

    `shared_index.array_items` ALSO registers arrays nested inside another
    array's row, keyed under that row's template (`f"{outer}.*.inner"`). This
    tab's lookup has never carried those: `array_item` is asked for a path the
    form engine renders an array control at, and a nested array's real key
    depends on a runtime row index, so a wildcard key could never match. Those
    entries are therefore filtered out by their wildcard segment, which leaves
    every array inside an ordinary (non-repeatable) group untouched.
    """
    vtype = variable_type(xsi_type)
    if not vtype:
        return {}
    indexed = shared_index.array_items(vtype["descriptor"])
    return {path: item for path, item in indexed.items() if ROW_WILDCARD not in path.split(".")}


def _build_conditions_index(xsi_type: str) -> dict[str, dict]:
    """`{condition_key: when}` for `xsi_type`, from the shared walker.

    No filtering here, the opposite of `_build_index` above: a `when` inside a
    repeatable row IS indexed under the row template, and `condition_for`
    resolves a concrete `f"{path}.{row}.{child}"` key against it, so it works for
    any stable row id.
    """
    vtype = variable_type(xsi_type)
    if not vtype:
        return {}
    return shared_index.conditions(vtype["descriptor"])


def array_item(xsi_type: str, path: str) -> dict | None:
    """The array-item descriptor registered for `path` in `xsi_type`'s
    descriptor tree, resolved from the (static) descriptor.
    Returns `None` if `xsi_type` is unknown or `path`
    isn't an array field in that type's descriptor; callers must treat that
    as "resolve some other way", not as an empty array.
    """
    if xsi_type not in _ARRAY_ITEM_CACHE:
        _ARRAY_ITEM_CACHE[xsi_type] = _build_index(xsi_type)
    return _ARRAY_ITEM_CACHE[xsi_type].get(path)


def _walk_pristine(field: dict, base: str, values: dict, array_paths: list) -> None:
    """Mirror the shared indexer's group/array/leaf dispatch, but collect the
    BLANK value of every leaf (row 0 only of a repeatable array's item template)
    instead of array items or conditions; see `pristine_state`.

    Deliberately NOT folded into `shared.descriptor_index`: that module indexes
    rows under the `*` template, while this needs concrete row-0 paths and a
    per-kind blank value, which is a different product of the same walk.
    """
    kind = field.get("kind")
    if kind == "group":
        path = join_path(base, field.get("name"))
        for child in field.get("children", []):
            _walk_pristine(child, path, values, array_paths)
        return
    if kind == "array":
        path = join_path(base, field["name"])
        array_paths.append(path)
        item = field["item"]
        item_base = join_path(f"{path}.0", item.get("name"))
        for child in item.get("children", []):
            _walk_pristine(child, item_base, values, array_paths)
        return
    path = join_path(base, field.get("name"))
    values[path] = False if kind == "checkbox" else ""
    if kind == "value_unit" and field.get("unit_mode") != "fixed":
        # The editable unit is the leaf's second stored key; a Clear that left
        # it out would let the committed unit show through the sparse draft.
        values[unit_path(path)] = ""


def pristine_state(xsi_type: str) -> tuple[dict, list[str]]:
    """The blank/pristine `({dotted_path: value}, [array_path, ...])` a newly
    added variable of `xsi_type` starts from: every scalar/group leaf AND row 0
    of every repeatable array's item template, each reset to its blank value
    (`False` for a checkbox, `""` otherwise), plus the list of every array path
    the descriptor defines.

    Used by the Variables tab's Clear action to build an explicit draft that
    overrides every committed or draft leaf a variable of this type could carry.
    Intentional new-variable defaults such as `reporting_method` are NOT applied
    here; the caller overlays `variable_type(xsi_type)["defaults"]` on top so
    those still win. The caller also pins each returned array path to a single
    blank starter row (`{"row_ids": [0], "next_seq": 1}`) in the array-drafts
    store, so a committed variable's extra rows cannot reappear. This function
    only supplies WHICH paths need that pin.
    """
    vtype = variable_type(xsi_type)
    values: dict = {}
    array_paths: list = []
    if not vtype:
        return values, array_paths
    for field in vtype["descriptor"].get("fields", []):
        if field.get("kind") == "group" and field.get("anchor"):
            base = join_path("", field.get("name"))
            for child in field.get("children", []):
                _walk_pristine(child, base, values, array_paths)
        else:
            _walk_pristine(field, "", values, array_paths)
    return values, array_paths


def conditions(xsi_type: str) -> dict[str, dict]:
    """`{condition_key: when}` for `xsi_type`, resolved from the (static)
    descriptor. Covers every site `form_engine` gates from: leaf /
    nested-group / subsection `when` (keyed by dotted path), a card's own
    `when` (keyed by both its `anchor` and `f"step-{anchor}"`), and anything
    inside a repeatable row (keyed under the row template `f"{path}.*"`, which
    `condition_for` resolves a concrete row's key against). Returns `{}` for an
    unknown `xsi_type`, mirroring `array_item`'s behaviour.
    """
    if xsi_type not in _CONDITIONS_CACHE:
        _CONDITIONS_CACHE[xsi_type] = _build_conditions_index(xsi_type)
    return _CONDITIONS_CACHE[xsi_type]


# Every three-state boolean leaf path any variable type renders (see
# descriptors.vocab.boolean_select), from the shared leaf index rather than a
# hand-kept list. Built once: descriptors are static module-level data. Given to
# `model.values_from_snapshot` so a captured "true"/"false"/"" select value is
# normalized back to the store's True/False/"" without the pure model importing
# a descriptor. The paths are type-agnostic: a path is either boolean in every
# type that declares it or declared in none.
BOOLEAN_PATHS: frozenset[str] = frozenset(
    path
    for vtype in VARIABLE_TYPES
    for path, leaf in shared_index.leaf_index(vtype["descriptor"]).items()
    if leaf.get("value_type") == BOOLEAN_VALUE_TYPE
)
