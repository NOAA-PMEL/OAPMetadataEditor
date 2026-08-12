"""v4.9 variable-type registry: single source of truth for the Variables tab.

In OCADS v4.9 every variable is one polymorphic `<variable xsi:type="...">`. DIC,
TALK, pH, the two pCO2 types and the generic std_observed_variable share the same
base fields and differ only in a few type-specific elements, so there is ONE
Variables tab: the user adds variables, each carrying a type, and edits each with
its own descriptor.

`xsi_type` strings are taken verbatim from the V2.0 docx; do not alter them. All
six types carry a descriptor authored at full Metadata_template_4.9.xlsx density.
`std_observed_variable` maps to the template's "Observed property (repeatable)"
section, the generic slot for variables that are not a dedicated carbon-system
parameter (Temperature, Dissolved Oxygen, Nitrate, Salinity, and so on), hence
the "Observed property" label below.
"""

from descriptors.co2_continuous_variable import CO2_CONTINUOUS_VARIABLE_DESCRIPTOR
from descriptors.co2_discrete_variable import CO2_DISCRETE_VARIABLE_DESCRIPTOR
from descriptors.dic_variable import DIC_VARIABLE_DESCRIPTOR
from descriptors.ph_variable import PH_VARIABLE_DESCRIPTOR
from descriptors.std_observed_variable import STD_OBSERVED_VARIABLE_DESCRIPTOR
from descriptors.ta_variable import TA_VARIABLE_DESCRIPTOR

VARIABLE_TYPES = [
    {"xsi_type": "std_observed_variable", "label": "Observed property",
     "descriptor": STD_OBSERVED_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"}},
    {"xsi_type": "DIC", "label": "DIC - Dissolved inorganic carbon", "descriptor": DIC_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"}},
    {"xsi_type": "TALK", "label": "TA -Total alkalinity", "descriptor": TA_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"}},
    {"xsi_type": "pH", "label": "pH", "descriptor": PH_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"}},
    {"xsi_type": "co2_discrete_variable", "label": "pCO2 (discrete)",
     "descriptor": CO2_DISCRETE_VARIABLE_DESCRIPTOR},
    {"xsi_type": "co2_continuous_variable", "label": "pCO2 (continuous / autonomous)",
     "descriptor": CO2_CONTINUOUS_VARIABLE_DESCRIPTOR,
     "defaults": {"reporting_method": "measured"}},
]

VARIABLE_TYPE_BY_XSI = {t["xsi_type"]: t for t in VARIABLE_TYPES}


def variable_type(xsi_type: str) -> dict | None:
    return VARIABLE_TYPE_BY_XSI.get(xsi_type)


def picker_options() -> list[dict]:
    return [{"value": t["xsi_type"], "label": t["label"]} for t in VARIABLE_TYPES]
