"""Pure, render-independent indexes over a descriptor tree.

Everything here is derived from the static descriptor handed in, so the same
descriptor always yields the same index and two namespaces can build their own
without sharing anything. A lookup therefore never depends on render order, tab
visitation, process lifetime, or cross-namespace path collisions.

No `dash` imports, no component construction, no side effects, no module-level
mutable state, no caches: callers build an index once, as a module-level constant
or a closure in `register_callbacks`, and treat it as immutable.

Path arithmetic mirrors `shared/form_engine.py` exactly:

- a top-level `group` with an `anchor` is a card: `base = join_path("", name)`,
  and its own `when` is keyed by BOTH its `anchor` and `f"step-{anchor}"`
  (the card and its step-nav `<li>`);
- a nested `group` / numbered subsection descends with
  `path = join_path(base, name)` and registers its `when` at that path;
- an `array` registers its item descriptor at `path`, and its item's children
  are indexed under the ROW TEMPLATE `f"{path}.*"`, so a concrete row's key
  (`f"{path}.{row_id}.{child}"`) resolves through `normalize_path`, so it works
  for any stable row id, including non-contiguous ones;
- a leaf registers its `when` (and, for `personSelect`, its path) at its own
  path.

Two indexes are derived from `when` clauses, with different semantics:

- `conditions()` keys each node's OWN `when` by the id the form engine wraps it
  under (a card's anchor and `step-<anchor>`, a group's path, a leaf's path) _
  what the visibility callbacks toggle one wrapper at a time.
- `applicability_index()` keys, by LEAF template, the complete inherited chain
  of `when` clauses from the card down to the leaf, each paired with the data
  scope its `./relative` paths read from. A leaf applies only when every
  clause holds; validation uses this so a field hidden by a container (the
  measured card while Calculated is selected) is never validated, while its
  retained value is left untouched.
"""

from backend_dash.domain.field_rules import join_path

# The wildcard a repeatable row's id is indexed under.
ROW_WILDCARD = "*"


def normalize_path(path: str) -> str:
    """`path` with every numeric segment replaced by `ROW_WILDCARD`.

    Turns a concrete key (`biological_subjects.7.organism_description`) into the
    template the index stores (`biological_subjects.*.organism_description`), so
    lookups never depend on which row ids happen to exist.
    """
    return ".".join(ROW_WILDCARD if seg.isdigit() else seg for seg in (path or "").split("."))


class _Index:
    """The products of one descriptor walk (see `_build`)."""

    def __init__(self):
        self.arrays: dict = {}
        self.conditions: dict = {}
        self.persons: list = []
        self.leaves: dict = {}
        # leaf template -> ((when, scope_template), ...): every `when` on the
        # way down from the card, in order, each with the data scope its
        # `./relative` paths resolve against (a container's condition reads
        # from the container's OWN containing scope, never from the leaf's).
        self.applicability: dict = {}


def _with_when(inherited: tuple, field: dict, scope: str) -> tuple:
    when = field.get("when")
    if when is None:
        return inherited
    return inherited + ((when, scope),)


def _walk(field: dict, base: str, index: _Index, inherited: tuple = ()) -> None:
    kind = field.get("kind")
    if kind == "group":
        path = join_path(base, field.get("name"))
        if field.get("when"):
            index.conditions[path] = field["when"]
        # A named group's condition reads from its containing scope; an
        # unnamed one leaves the scope as it is (its path equals `base`).
        chain = _with_when(inherited, field, base)
        for child in field.get("children", []):
            _walk(child, path, index, chain)
        return
    if kind == "array":
        path = join_path(base, field["name"])
        index.arrays[path] = field["item"]
        item = field["item"]
        row_scope = f"{path}.{ROW_WILDCARD}"
        item_base = join_path(row_scope, item.get("name"))
        # The array's own condition reads from its containing scope; the item
        # group's reads from the row it belongs to.
        chain = _with_when(_with_when(inherited, field, base), item, row_scope)
        for child in item.get("children", []):
            _walk(child, item_base, index, chain)
        return
    path = join_path(base, field.get("name"))
    if field.get("when"):
        index.conditions[path] = field["when"]
    if kind == "personSelect":
        index.persons.append(path)
    index.leaves[path] = field
    index.applicability[path] = _with_when(inherited, field, base)


def _build(descriptor: dict) -> _Index:
    index = _Index()
    for field in (descriptor or {}).get("fields", []):
        if field.get("kind") == "group" and field.get("anchor"):
            anchor = field["anchor"]
            if field.get("when"):
                index.conditions[anchor] = field["when"]
                index.conditions[f"step-{anchor}"] = field["when"]
            base = join_path("", field.get("name"))
            # A card is gated once for its descendants (the step-nav alias is
            # the same clause, not a second ancestor) and reads from the root.
            chain = _with_when((), field, "")
            for child in field.get("children", []):
                _walk(child, base, index, chain)
        else:
            _walk(field, "", index)
    return index


def array_items(descriptor: dict) -> dict:
    """`{array_path: item_descriptor}` for every repeatable field in
    `descriptor`, including arrays nested inside another array's row (keyed
    under the row template)."""
    return _build(descriptor).arrays


def conditions(descriptor: dict) -> dict:
    """`{condition_key: when}` for every `when`-gated node in `descriptor`,
    leaf, nested group, subsection, card `anchor` and `step-<anchor>`, plus the
    row-template keys of anything inside a repeatable row."""
    return _build(descriptor).conditions


def applicability_index(descriptor: dict) -> dict:
    """Inherited `when` clauses and their scopes, keyed by leaf template:
    `{leaf_template: ((when, scope_template), ...)}`. An absent or empty chain
    means the leaf is unconditional. Scope templates are prefixes of the leaf
    template, with `*` where a row id goes."""
    return _build(descriptor).applicability


def applicability_for(index: dict, path: str) -> tuple:
    """The chain for a CONCRETE `path`, each scope bound to that path's row
    ids: exact key first, then the row-normalized template, and every `*` in a
    scope template replaced by the segment at the same position of `path` (so
    `rows.*` binds to `rows.7` for `rows.7.details.value`, and a scope inside a
    nested row keeps each supplied row segment)."""
    if not index:
        return ()
    chain = index.get(path)
    if chain is None:
        chain = index.get(normalize_path(path)) or ()
    if not chain:
        return chain
    segments = (path or "").split(".")
    bound = []
    for when, scope in chain:
        if not scope:
            bound.append((when, ""))
            continue
        parts = [
            actual if template == ROW_WILDCARD else template
            for template, actual in zip(scope.split("."), segments)
        ]
        bound.append((when, ".".join(parts)))
    return tuple(bound)


def leaf_index(descriptor: dict) -> dict:
    """`{path: leaf_field}` for every non-group, non-array field in `descriptor`.

    Keyed by the same canonical path the form engine renders the leaf at, with
    repeatable rows collapsed to the `*` row template, so a concrete row's key
    resolves through `normalize_path` exactly as `condition_for` does. This is
    what lets a validator read a leaf's `label`, `kind`, `required`, `options`
    and `vocabulary` for an arbitrary dotted path WITHOUT a second, hand-written
    copy of the descriptor's metadata.
    """
    return _build(descriptor).leaves


def leaf_for(leaves: dict, path: str):
    """The leaf descriptor for `path`: an exact match first, then the
    row-normalized template. None when the path isn't a descriptor leaf."""
    if not leaves:
        return None
    leaf = leaves.get(path)
    if leaf is not None:
        return leaf
    return leaves.get(normalize_path(path))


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
    of person-reference discovery; there is no hand-maintained path list."""
    return tuple(_build(descriptor).persons)
