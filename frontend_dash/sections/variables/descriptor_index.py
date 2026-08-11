"""Feature-local, pure lookups into the six variable descriptors
(`descriptors/*_variable.py`, registered in `descriptors/variable_types.py`).

Variables has six interchangeable descriptors sharing base paths
(`standard_name`, `units`, …), so a lookup keyed only by path/key would be
ambiguous across types: every lookup here is scoped by the ACTIVE variable's
`xsi_type` and resolved by a direct walk of that type's (static) descriptor
tree, independent of what has rendered.

No `dash` imports of our own (we only import `join_path`, a pure string
helper, from `shared.form_engine`, and the row-template resolver from
`shared.descriptor_index`), no side effects beyond the lazy per-type caches
below.
"""

from descriptors.variable_types import variable_type
from shared.descriptor_index import ROW_WILDCARD, condition_for  # noqa: F401 - re-exported
from shared.form_engine import join_path

# xsi_type -> {array_path: item_descriptor}, built lazily on first lookup for
# that type and cached for the lifetime of the process (descriptors are
# static module-level data, so nothing ever invalidates this).
_ARRAY_ITEM_CACHE: dict[str, dict[str, dict]] = {}

# xsi_type -> {condition_key: when}, same lazy per-type caching as above.
_CONDITIONS_CACHE: dict[str, dict[str, dict]] = {}


def _walk(field: dict, base: str, out: dict[str, dict],
          conditions: dict[str, dict] | None = None) -> None:
    """Mirror `form_engine`'s recursive path computation
    (`render_field` / `_render_nested_group` / `_render_array` /
    `_render_subsection`) for exactly the parts that matter for array-path
    resolution AND (when `conditions` is passed) condition-key resolution:

    - `group` descends with `path = join_path(base, name)`. If `conditions`
      is given and the group itself has a `when`, it's recorded at `path` —
      this covers BOTH `_render_nested_group` and `_render_subsection`
      (a card's direct group children): the two only differ in DOM wrapper
      (numbered `<h4>` vs plain div), not in path arithmetic or in how
      `_cond_props(field, path, ...)` keys the registry, so one `group`
      branch here covers both `form_engine` call sites.
    - `array` records `path = join_path(base, name) -> item` in `out` and
      does NOT recurse into the item's own children (those paths depend on a
      runtime row index — see `build_array_row`'s `item_base = f"{path}.{i}"`
      — so they aren't stable keys; `_render_array` also never registers a
      condition for the array field itself, matching `array_item`'s
      pre-existing scope boundary — `conditions()` deliberately shares it).
    - leaf kinds (text/textarea/select/vocab/checkbox/personSelect/...): no
      array path to record; if `conditions` is given and the leaf has a
      `when`, it's recorded at its own `path` (matches `render_field`'s
      `_cond_props(field, path, ...)`).
    """
    kind = field.get("kind")
    if kind == "group":
        path = join_path(base, field.get("name"))
        if conditions is not None and field.get("when"):
            conditions[path] = field["when"]
        for child in field.get("children", []):
            _walk(child, path, out, conditions)
    elif kind == "array":
        path = join_path(base, field["name"])
        out[path] = field["item"]
        if conditions is not None:
            # A `when` INSIDE a repeatable row is indexed under the row template
            # (`f"{path}.*"`), which `condition_for` resolves a concrete
            # f"{path}.{row}.{child}" key against — so it works for any stable
            # row id. The item's own nested paths are walked into a SCRATCH dict
            # so `array_item`'s results stay exactly what they were.
            item = field["item"]
            item_base = join_path(f"{path}.{ROW_WILDCARD}", item.get("name"))
            scratch: dict[str, dict] = {}
            for child in item.get("children", []):
                _walk(child, item_base, scratch, conditions)
    else:
        if conditions is not None and field.get("when"):
            path = join_path(base, field.get("name"))
            conditions[path] = field["when"]


def _iter_top_level(xsi_type: str, out: dict[str, dict], conditions: dict[str, dict] | None):
    """Shared top-level dispatch for both `_build_index` and
    `_build_conditions_index` — mirrors `render_editor_body`: a top-level
    `group` with an `anchor` is a card. `_render_card` computes
    `base = join_path("", field.get("name"))` and processes each child
    directly (not via a `group`-kind recursion on the card field itself); a
    card's OWN `when` is registered by `_render_card` at the card's `anchor`
    (not its path), and `render_editor_body` ALSO registers the same `when`
    at `f"step-{anchor}"` for the step-card `<li>`. Anything else falls
    through to `render_field(field, "", ...)`, which `_walk`'s `group`/
    `array`/leaf branches already reproduce.
    """
    vtype = variable_type(xsi_type)
    if not vtype:
        return
    descriptor = vtype["descriptor"]
    for field in descriptor.get("fields", []):
        if field.get("kind") == "group" and field.get("anchor"):
            anchor = field["anchor"]
            if conditions is not None and field.get("when"):
                conditions[anchor] = field["when"]
                conditions[f"step-{anchor}"] = field["when"]
            base = join_path("", field.get("name"))
            for child in field.get("children", []):
                _walk(child, base, out, conditions)
        else:
            _walk(field, "", out, conditions)


def _build_index(xsi_type: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    _iter_top_level(xsi_type, out, None)
    return out


def _build_conditions_index(xsi_type: str) -> dict[str, dict]:
    scratch: dict[str, dict] = {}   # array-item out, unused by conditions()
    conditions: dict[str, dict] = {}
    _iter_top_level(xsi_type, scratch, conditions)
    return conditions


def array_item(xsi_type: str, path: str) -> dict | None:
    """The array-item descriptor registered for `path` in `xsi_type`'s
    descriptor tree, resolved by walking the (static) descriptor
    directly. Returns `None` if `xsi_type` is unknown or `path`
    isn't an array field in that type's descriptor; callers must treat that
    as "resolve some other way", not as an empty array.
    """
    if xsi_type not in _ARRAY_ITEM_CACHE:
        _ARRAY_ITEM_CACHE[xsi_type] = _build_index(xsi_type)
    return _ARRAY_ITEM_CACHE[xsi_type].get(path)


def _walk_pristine(field: dict, base: str, values: dict, array_paths: list) -> None:
    """Mirror `_walk`'s group/array/leaf dispatch, but collect the BLANK value
    of every leaf (row 0 only of a repeatable array's item template) instead
    of array items/conditions — see `pristine_state`."""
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


def pristine_state(xsi_type: str) -> tuple[dict, list[str]]:
    """The blank/pristine `({dotted_path: value}, [array_path, ...])` a newly
    added variable of `xsi_type` starts from: every scalar/group leaf AND row 0
    of every repeatable array's item template, each reset to its blank value
    (`False` for a checkbox, `""` otherwise), plus the list of every array path
    the descriptor defines.

    Used by the Variables tab's Clear action to build an explicit draft that
    overrides every committed/draft leaf a variable of this type could carry —
    intentional new-variable defaults (e.g. `reporting_method`) are NOT applied
    here; the caller overlays `variable_type(xsi_type)["defaults"]` on top so
    those still win. The caller also pins each returned array path to a single
    blank starter row (`{"row_ids": [0], "next_seq": 1}`) in the array-drafts
    store, so a committed variable's extra rows can't reappear — this function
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
    """`{condition_key: when}` for `xsi_type`, resolved by walking the (static)
    descriptor directly. Covers every site `form_engine` gates from: leaf /
    nested-group / subsection `when` (keyed by dotted path), a card's own
    `when` (keyed by both its `anchor` and `f"step-{anchor}"`), and anything
    inside a repeatable row (keyed under the row template `f"{path}.*"` —
    resolve a concrete row's key with `condition_for`). Returns `{}` for an
    unknown `xsi_type`, mirroring `array_item`'s behaviour.
    """
    if xsi_type not in _CONDITIONS_CACHE:
        _CONDITIONS_CACHE[xsi_type] = _build_conditions_index(xsi_type)
    return _CONDITIONS_CACHE[xsi_type]
