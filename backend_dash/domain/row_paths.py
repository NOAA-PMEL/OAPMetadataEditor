"""Row-template path arithmetic, shared by the validator and the Overview review.

`shared/descriptor_index.py` keys everything inside a repeatable group under the
ROW TEMPLATE (`biological_subjects.*.organism_description`), so a lookup never
depends on which row ids happen to exist. Reading a template back out of a real
record means splitting it at its wildcard and substituting the ids the record
actually holds, and that arithmetic was written out inline in three places.

Pure string/lookup helpers only: no `dash` imports, no component construction, no
side effects and no state. Row DISCOVERY is not reimplemented here;
`document_assembler.row_ids_for` remains the single owner of that policy
(explicit structure verbatim, including an explicitly empty `row_ids`, else rows
derived from the values' own numeric segments), and these helpers only call it.

`template_array_path` and `path_for_row` work on ONE wildcard at a time, the
first; `concrete_paths` applies them repeatedly, so an array nested inside
another array's row expands over both levels (`publications.*.reference.parts.*`
-> `publications.3.reference.parts.0`). Every level is discovered through the
same `row_ids_for`, so a nested group's explicit structure, its explicitly empty
row list and its stored row order are honoured exactly as a top-level group's
are.

Import direction: this module sits ABOVE `descriptor_index` and
`document_assembler` and must never be imported back by them.
"""

from backend_dash.domain.descriptor_index import ROW_WILDCARD
from backend_dash.services.document_assembler import row_ids_for


def template_array_path(template: str):
    """The array path a row template belongs to: the segment run before its FIRST
    wildcard. None when `template` carries no wildcard, i.e. it is an ordinary
    scalar path that needs no expansion.

    Callers use the None case to split descriptor leaves into scalars and
    row leaves, so `None` and `""` must stay distinguishable.
    """
    if ROW_WILDCARD not in template.split("."):
        return None
    return template.split(f".{ROW_WILDCARD}.", 1)[0]


def path_for_row(template: str, array_path: str, row_id) -> str:
    """`template` with the FIRST row wildcard of `array_path` replaced by
    `row_id`: the concrete key the record stores that leaf under.

    `row_id` is a real stored row id, never a display position: rows `[0, 7]`
    stay `0` and `7` however they are numbered on screen.
    """
    return template.replace(
        f"{array_path}.{ROW_WILDCARD}.",
        f"{array_path}.{row_id}.",
        1,
    )


def concrete_paths(template: str, values: dict, arrays: dict | None):
    """Every existing key `template` resolves to, IN ROW ORDER.

    A scalar template yields itself once. A row template yields one path per row
    id `row_ids_for` reports, in that helper's order, which is already filtered
    and ordered; nothing here re-sorts, de-duplicates, or invents a fallback row.

    Recursive, one wildcard per step: a template inside a NESTED array is
    expanded over the outer array's rows and then, for each of those rows, over
    that row's own nested rows, so the nested ids come from the structure the
    record actually stores under the concrete nested path rather than from the
    outer row's. Substituting only the first wildcard would leave a `*` in the
    key and the leaf would read as absent.

    A generator, so a caller can `enumerate(..., start=1)` for display numbering
    without that numbering ever reaching a data path.
    """
    array_path = template_array_path(template)
    if array_path is None:
        yield template
        return

    for row_id in row_ids_for(array_path, values, arrays):
        yield from concrete_paths(path_for_row(template, array_path, row_id), values, arrays)
