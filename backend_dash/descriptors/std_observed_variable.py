"""Generic "Observed property" variable form descriptor: OCADS v4.9,
xsi:type="std_observed_variable".

Field set drawn from Metadata_template_4.9.xlsx ("Observed property
(repeatable)" section, rows 126-172), cross-checked against LQ_Variables.xml's
`std_observed_variable` block for XML element names/nesting (that sample's
xsi:type matches the docx and code value exactly here, with none of the name
mismatch DIC/TA/pH have). This is the generic slot for variables that are not a
dedicated carbon-system parameter (Temperature, Dissolved Oxygen, Nitrate,
Salinity, Phosphate, Silicate), a user-added list, not a fixed universe.

Same overall shape as DIC (shared base variable fields, sampling/preservation,
a fuller analyzing-instrument card with calibration_history and
sensor_data_conversion) MINUS DIC's top-level blank-correction card, which is
carbon-system-specific and does not apply here. Unlike most other variable
types, this section requires BOTH the standard name AND units (template col7 =
Y on both rows 127 and 128). Named groups keep the v4.9 JSON nesting; `when`
uses absolute dotted paths from the form root. Researcher identity is entered
once in the Investigators tab and referenced here by object_id (personSelect).
"""

from backend_dash.descriptors.variable_blocks import (
    analysis_card,
    calculation_card,
    generic_identity_card,
    quality_card,
    researchers_card,
    sampling_card,
)

STD_OBSERVED_VARIABLE_DESCRIPTOR = {
    "id": "std_observed_variable",
    "title": "Observed property",
    "fields": [
        # === Identity & units (card) ===================================
        # Shared with basic_calculated_variable; the defaults reproduce this
        # type's card exactly (required units, measured/calculated selector).
        generic_identity_card(),

        # === Sampling & preservation (card) - measured only ============
        sampling_card(),

        # === Analysis & standardization (card) - measured only =========
        analysis_card(),

        # === Calculation (card) - calculated variables only ============
        calculation_card(),

        # === Uncertainty & QC (card) ===================================
        quality_card(),

        # === Researchers (card) =========================================
        researchers_card(),
    ],
}
