"""Pure, render-independent indexes over a descriptor tree.

Replaces the form engine's old render-time globals (`ARRAY_ITEMS` /
`CONDITION_REGISTRY`), which only knew about a path after some form had
happened to render it in this process — so a lookup was coupled to render
order, tab visitation, process lifetime and, across namespaces, to path
collisions.

Everything here is derived from the (static) descriptor handed in, so the same
descriptor always yields the same index and two namespaces can build their own
without sharing anything. No `dash` imports, no component construction, no side
effects, no module-level mutable state, no caches — callers build an index once
(a module-level constant, or a closure in `register_callbacks`) and treat it as
immutable.

Path arithmetic mirrors `shared/form_engine.py` exactly:

- a top-level `group` with an `anchor` is a card: `base = join_path("", name)`,
  and its own `when` is keyed by BOTH its `anchor` and `f"step-{anchor}"`
  (the card and its step-nav `<li>`);
- a nested `group` / numbered subsection descends with
  `path = join_path(base, name)` and registers its `when` at that path;
- an `array` registers its item descriptor at `path`, and its item's children
  are indexed under the ROW TEMPLATE `f"{path}.*"` — a concrete row's key
  (`f"{path}.{row_id}.{child}"`) resolves through `normalize_path`, so it works
  for any stable row id, including non-contiguous ones;
- a leaf registers its `when` (and, for `personSelect`, its path) at its own
  path.
"""

from shared.form_engine import join_path

# The wildcard a repeatable row's id is indexed under.
ROW_WILDCARD = "*"


def normalize_path(path: str) -> str:
    """`path` with every numeric segment replaced by `ROW_WILDCARD`.

    Turns a concrete key (`biological_subjects.7.organism_description`) into the
    template the index stores (`biological_subjects.*.organism_description`), so
    lookups never depend on which row ids happen to exist.
    """
    return ".".join(ROW_WILDCARD if seg.isdigit() else seg
                    for seg in (path or "").split("."))


def _walk(field: dict, base: str, arrays: dict, conditions: dict, persons: list) -> None:
    kind = field.get("kind")
    if kind == "group":
        path = join_path(base, field.get("name"))
        if field.get("when"):
            conditions[path] = field["when"]
        for child in field.get("children", []):
            _walk(child, path, arrays, conditions, persons)
        return
    if kind == "array":
        path = join_path(base, field["name"])
        arrays[path] = field["item"]
        item = field["item"]
        item_base = join_path(f"{path}.{ROW_WILDCARD}", item.get("name"))
        for child in item.get("children", []):
            _walk(child, item_base, arrays, conditions, persons)
        return
    path = join_path(base, field.get("name"))
    if field.get("when"):
        conditions[path] = field["when"]
    if kind == "personSelect":
        persons.append(path)


def _build(descriptor: dict) -> tuple[dict, dict, list]:
    arrays: dict = {}
    conditions: dict = {}
    persons: list = []
    for field in (descriptor or {}).get("fields", []):
        if field.get("kind") == "group" and field.get("anchor"):
            anchor = field["anchor"]
            if field.get("when"):
                conditions[anchor] = field["when"]
                conditions[f"step-{anchor}"] = field["when"]
            base = join_path("", field.get("name"))
            for child in field.get("children", []):
                _walk(child, base, arrays, conditions, persons)
        else:
            _walk(field, "", arrays, conditions, persons)
    return arrays, conditions, persons


def array_items(descriptor: dict) -> dict:
    """`{array_path: item_descriptor}` for every repeatable field in
    `descriptor`, including arrays nested inside another array's row (keyed
    under the row template)."""
    arrays, _conditions, _persons = _build(descriptor)
    return arrays


def conditions(descriptor: dict) -> dict:
    """`{condition_key: when}` for every `when`-gated node in `descriptor` —
    leaf, nested group, subsection, card `anchor` and `step-<anchor>`, plus the
    row-template keys of anything inside a repeatable row."""
    _arrays, conds, _persons = _build(descriptor)
    return conds


def condition_for(conds: dict, key: str):
    """The condition for `key`: an exact match first, then the row-normalized
    template (so a condition inside a repeatable row resolves for any concrete
    row id). None when the descriptor gates nothing at that key."""
    if not conds:
        return None
    cond = conds.get(key)
    if cond is not None:
        return cond
    return conds.get(normalize_path(key))


def person_paths(descriptor: dict) -> tuple:
    """The canonical dotted paths of every `personSelect` leaf in `descriptor`,
    with repeatable rows collapsed to the row template. This is the ONLY source
    of person-reference discovery — there is no hand-maintained path list."""
    _arrays, _conditions, persons = _build(descriptor)
    return tuple(persons)
