"""v4.9 variable-type registry: single source of truth for the Variables tab.

In OCADS v4.9 every variable is one polymorphic `<variable xsi:type="...">`. DIC,
TALK, pH, the two pCO2 types and the generic std_observed_variable share the same
base fields and differ only in a few type-specific elements, so there is ONE
Variables tab: the user adds variables, each carrying a type, and edits each with
its own descriptor.

`xsi_type` strings are taken verbatim from the V2.0 docx; do not alter them. All
eight types carry a descriptor authored at full Metadata_template_4.9.xlsx density.
`std_observed_variable` maps to the template's "Observed property (repeatable)"
section, the generic slot for variables that are not a dedicated carbon-system
parameter (Temperature, Dissolved Oxygen, Nitrate, Salinity, and so on), hence
the "Observed property" label below. `basic_calculated_variable` is its
calculated-only sibling (variables.xsd) for derived or identifying columns; its
registry default pins the `reporting_method` branch to `calculated` because that
editor has no selector for it.
"""

from typing import NamedTuple

from backend_dash.descriptors.basic_calculated_variable import (
    BASIC_CALCULATED_VARIABLE_DESCRIPTOR,
    CO2_CALCULATED_VARIABLE_DESCRIPTOR,
)
from backend_dash.descriptors.co2_continuous_variable import CO2_CONTINUOUS_VARIABLE_DESCRIPTOR
from backend_dash.descriptors.co2_discrete_variable import CO2_DISCRETE_VARIABLE_DESCRIPTOR
from backend_dash.descriptors.dic_variable import DIC_VARIABLE_DESCRIPTOR
from backend_dash.descriptors.ph_variable import PH_VARIABLE_DESCRIPTOR
from backend_dash.descriptors.std_observed_variable import STD_OBSERVED_VARIABLE_DESCRIPTOR
from backend_dash.descriptors.ta_variable import TA_VARIABLE_DESCRIPTOR

# `schema_types` is the ONE statement of which concrete `xsi:type` each editor
# type writes per `reporting_method` branch (variables.xsd): the "Big 5" split
# into <type>_measured / <type>_calculated, the generic and continuous CO2
# editors' calculated branches resolve to the schema's calculated-only types,
# and a calculated-only or measured-only editor lists just its one branch. The
# importer, the serializer and the validator all read this table through
# `resolve_variable_schema_type` / `editor_type_for_schema_type` below, so no
# second alias or dispatch table exists anywhere.
VARIABLE_TYPES = [
    {"xsi_type": "std_observed_variable", "label": "Observed property",
     "descriptor": STD_OBSERVED_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"},
     "schema_types": {"measured": "std_observed_variable",
                      "calculated": "basic_calculated_variable"}},
    {"xsi_type": "basic_calculated_variable", "label": "Calculated variable",
     "descriptor": BASIC_CALCULATED_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "calculated"},
     "schema_types": {"calculated": "basic_calculated_variable"}},
    {"xsi_type": "DIC", "label": "DIC - Dissolved inorganic carbon", "descriptor": DIC_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"},
     "schema_types": {"measured": "DIC_measured", "calculated": "DIC_calculated"}},
    {"xsi_type": "TALK", "label": "TA -Total alkalinity", "descriptor": TA_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"},
     "schema_types": {"measured": "TA_measured", "calculated": "TA_calculated"}},
    {"xsi_type": "pH", "label": "pH", "descriptor": PH_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"},
     "schema_types": {"measured": "pH_measured", "calculated": "pH_calculated"}},
    {"xsi_type": "co2_discrete_variable", "label": "pCO2 (discrete)",
     "descriptor": CO2_DISCRETE_VARIABLE_DESCRIPTOR,
     "schema_types": {"measured": "co2_discrete_variable"}},
    {"xsi_type": "co2_continuous_variable", "label": "pCO2 (continuous / autonomous)",
     "descriptor": CO2_CONTINUOUS_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"},
     "schema_types": {"measured": "co2_continuous_variable",
                      "calculated": "co2_calculated_variable"}},
    {"xsi_type": "co2_calculated_variable", "label": "pCO2 (calculated)",
     "descriptor": CO2_CALCULATED_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "calculated"},
     "schema_types": {"calculated": "co2_calculated_variable"}},
]

VARIABLE_TYPE_BY_XSI = {t["xsi_type"]: t for t in VARIABLE_TYPES}

MEASURED = "measured"
CALCULATED = "calculated"


class SchemaTypeResolution(NamedTuple):
    """Which concrete `xsi:type` one variable writes, and on which branch.

    `conflict` is non-empty when the stored `reporting_method` names a branch
    the editor type cannot write (a calculated discrete pCO2, a measured
    calculated-only type): unrepresentable, so the serializer refuses it and
    the preflight reports it, rather than either side quietly picking a branch.
    """

    schema_type: str
    reporting_method: str
    conflict: str = ""


def resolve_variable_schema_type(editor_type: str, values: dict | None) -> SchemaTypeResolution:
    """The concrete schema type for `editor_type` with the stored `values`.

    The stored `reporting_method` is read as text and NEVER defaulted through
    truthiness: a blank one on a two-branch type keeps the established
    behaviour (the measured branch, exactly as `== "calculated"` decided it
    before), a blank one on a single-branch type is that branch, and a stated
    branch the type does not have is a conflict. An unregistered editor type
    resolves to its own name so an unknown record still round-trips.
    """
    registered = variable_type(editor_type) or {}
    schema_types = registered.get("schema_types") or {}
    method = (values or {}).get("reporting_method")
    method = method.strip() if isinstance(method, str) else ""
    if not schema_types:
        return SchemaTypeResolution(editor_type, method)
    if method in schema_types:
        return SchemaTypeResolution(schema_types[method], method)
    if not method:
        branch = MEASURED if MEASURED in schema_types else next(iter(schema_types))
        return SchemaTypeResolution(schema_types[branch], branch)
    return SchemaTypeResolution(
        "",
        method,
        f"{registered.get('label') or editor_type} cannot be exported as a {method} "
        f"variable; it supports only: {', '.join(schema_types)}.",
    )


def editor_type_for_schema_type(schema_type: str) -> tuple[str, str] | None:
    """`(editor_type, reporting_method)` for an imported concrete `xsi:type`,
    or None when no registered editor writes it.

    An EXACT registered editor id wins over a branch mapping: an exported
    `basic_calculated_variable` (which the Observed property's calculated
    branch also writes) reopens in the dedicated calculated editor, never in an
    observed-property editor with a flipped selector. The returned method is
    "" for a two-branch editor named by its own id (the importer reads the
    branch from the record's <measured>/<calculated> structure), and the sole
    branch for a single-branch one.
    """
    exact = variable_type(schema_type)
    if exact is not None:
        branches = exact.get("schema_types") or {}
        method = next(iter(branches)) if len(branches) == 1 else ""
        return schema_type, method
    for entry in VARIABLE_TYPES:
        for method, concrete in (entry.get("schema_types") or {}).items():
            if concrete == schema_type:
                return entry["xsi_type"], method
    return None


def variable_type(xsi_type: str) -> dict | None:
    return VARIABLE_TYPE_BY_XSI.get(xsi_type)


def picker_options() -> list[dict]:
    return [{"value": t["xsi_type"], "label": t["label"]} for t in VARIABLE_TYPES]
