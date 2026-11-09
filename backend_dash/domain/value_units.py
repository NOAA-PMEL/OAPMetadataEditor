"""The value/unit pair convention, and the units the schema pins.

A `value_unit` descriptor leaf is ONE leaf with TWO stored keys: the quantity's
text at the leaf's own dotted path and, when the unit is editable, the unit at
`unit_path(path)` ("<path>.units"). The serializer writes that unit as the
element's `units` ATTRIBUTE and the importer reads it back from there, so both
halves stay one descriptor leaf and one canonical value path everywhere: the
form engine renders them, the tab snapshots capture them as ordinary dotted
values, the validator pairs them, Overview shows them together.

Numeric text is text throughout: nothing here (or in the importer) converts a
value through floating point, changes a unit, or infers a unit from another
field. A missing unit is simply absent and is reported, never invented.

Schema-FIXED units are a different thing: `depth_m` / `altitude_m` pin
`units="meters"`, `flow_rate` pins "liters/minute" and `degrees_c` pins
"degrees C". Those are labels the editor shows (a `value_unit` leaf with
`unit_mode: "fixed"`), never stored values; the serializer writes the constant
and the importer checks a supplied unit against it instead of storing it.

Pure and dependency-free: imported by the form engine, the importer, the
serializer, the validator and Overview.
"""

UNIT_KEY = "units"


def unit_path(path: str) -> str:
    """Where a `value_unit` leaf keeps its editable unit: a sibling key under
    the value's own path."""
    return f"{path}.{UNIT_KEY}"


# Fixed unit values the schema itself pins. Writing them is not inventing data:
# the element cannot legally carry any other unit.
UNITS_METERS = "meters"
UNITS_LITERS_PER_MINUTE = "liters/minute"
UNITS_DEGREES_C = "degrees C"
