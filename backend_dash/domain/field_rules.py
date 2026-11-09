"""Pure descriptor field rules: dotted-path joining, `when` / `requiredWhen`
condition evaluation, and the single requiredness predicate.

Dash-free, so the validator and the descriptor indexes use the SAME rules the
form renderer (`frontend_dash/shared/form_engine.py`, which re-exports these
names) applies for visibility and the required asterisk.
"""


def join_path(base: str, name: str | None) -> str:
    if not name:
        return base
    return f"{base}.{name}" if base else name


def evaluate_condition(cond: dict, get) -> bool:
    if cond is None:
        return True
    if "and" in cond:
        return all(evaluate_condition(c, get) for c in cond["and"])
    if "or" in cond:
        return any(evaluate_condition(c, get) for c in cond["or"])
    if "not" in cond:
        return not evaluate_condition(cond["not"], get)
    if "eq" in cond:
        return get(cond["eq"][0]) == cond["eq"][1]
    if "ne" in cond:
        return get(cond["ne"][0]) != cond["ne"][1]
    if "in" in cond:
        return get(cond["in"][0]) in cond["in"][1]
    if "truthy" in cond:
        return bool(get(cond["truthy"]))
    return True


def condition_reader(values: dict, path: str | None = None, *, scope: str | None = None):
    """The `get` a `when` / `requiredWhen` condition is evaluated through.

    An ordinary condition path is ABSOLUTE, from the form root, and reads
    `values` directly. A path written `./name` is RELATIVE to the leaf's own
    parent, which is the only way a child of a repeatable row can depend on a
    sibling in the SAME row: the row id is not known when the descriptor is
    authored, so it is supplied here from the leaf's concrete path.

    `scope` names that parent explicitly instead (a container's condition
    reads from the container's scope, not the leaf's; see
    `descriptor_index.applicability_for`). With neither, a relative condition
    simply finds nothing and reads as unsatisfied.
    """
    values = values or {}
    if scope is None:
        if not path:
            return values.get
        scope = path.rsplit(".", 1)[0] if "." in path else ""
    base = scope

    def get(key: str):
        if key.startswith("./"):
            sibling = key[2:]
            return values.get(f"{base}.{sibling}" if base else sibling)
        return values.get(key)

    return get


def is_required(field: dict, values: dict, path: str | None = None) -> bool:
    """Whether a leaf is required GIVEN the values currently in force.

    The single requiredness predicate: the render path uses it for the asterisk
    and `backend_dash/services/validation.py` uses it for the reported issue, so the two can
    never disagree about a conditionally required field.

    `required: True` is unconditional. `requiredWhen` is an ordinary `when`
    condition (same operators, same absolute dotted paths) that turns the field
    required only while the optional parent, branch or sibling it depends on is
    actually populated _ which is what keeps a child of an optional XML structure
    from being demanded when that structure isn't there at all.

    Row-scoped requiredness uses the `./sibling` form (see `condition_reader`)
    resolved against `path`, the leaf's concrete path. That is only for a child
    of a POPULATED sub-structure inside a row: the validator still skips a row
    whose every leaf is blank, so an untouched placeholder row demands nothing
    while a partially filled one is completed in full.
    """
    if field.get("required"):
        return True
    cond = field.get("requiredWhen")
    if cond is None:
        return False
    return evaluate_condition(cond, condition_reader(values, path))
