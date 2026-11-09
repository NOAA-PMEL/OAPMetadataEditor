"""Generic "Calculated variable" form descriptor: OCADS v4.9,
xsi:type="basic_calculated_variable".

`basic_calculated_variable` (variables.xsd) is the calculated-only counterpart of
`std_observed_variable`: the same generic identity fields, but its body is fixed
to `basic_calculated_observation_base`, so there is no measured branch and no
"Measured or calculated" selector. Real records use it for derived or
identifying columns such as a profile id, a deployment name, sea-water density
or a computed pH, several of which are unitless, so units are optional here.

The four cards reuse the shared builders in `variable_blocks.py` unchanged
except for two construction-time switches: the identity card is built in its
calculated-only form (required sampling mode, optional units, no selector), and
the Calculation card is built without its `reporting_method` condition so it
can never be hidden by another branch control. Field paths are identical to the
Observed property's calculated branch (`calculated.calculation.calculation_method
.description`, `overall_uncertainty.*`, `measurement_researcher.object_id`, and
so on), so import, capture, serialization and validation need no type-specific
handling. The `reporting_method="calculated"` branch value itself comes from the
registry default in `variable_types.py`.

Structured calculation parameters, calculation references and source-variable
references are not edited here; imported values on those paths are preserved
as non-visible values exactly as for the other types.
"""

from backend_dash.descriptors.variable_blocks import (
    calculation_card,
    generic_identity_card,
    quality_card,
    researchers_card,
)



def make_calculated_descriptor(*, type_id: str, title: str) -> dict:
    """A calculated-only editor for one `basic_calculated_observation_base`
    type. `basic_calculated_variable` and `co2_calculated_variable` share that
    schema body exactly (variables.xsd), so they share this construction; each
    call builds a fresh tree, and the field paths are the ones documented
    above whatever `type_id` is."""
    return {
        "id": type_id,
        "title": title,
        "fields": [
            # === Identity & units (card) ===================================
            generic_identity_card(
                units_required=False,
                calculated_only=True,
            ),

            # === Calculation (card) - always visible =========================
            calculation_card(conditional=False),

            # === Uncertainty & QC (card) ===================================
            quality_card(),

            # === Researchers (card) =========================================
            researchers_card(),
        ],
    }


BASIC_CALCULATED_VARIABLE_DESCRIPTOR = make_calculated_descriptor(
    type_id="basic_calculated_variable",
    title="Calculated variable",
)

# The calculated CO2 counterpart of the two measured pCO2 editors: the SAME
# calculated body, its own explicit discrete/continuous sampling (a calculated
# CO2 record says which it was; nothing is implied from the type name), and the
# concrete xsi:type the continuous editor's calculated branch also exports to,
# so a generated calculated CO2 record reopens here.
CO2_CALCULATED_VARIABLE_DESCRIPTOR = make_calculated_descriptor(
    type_id="co2_calculated_variable",
    title="Calculated pCO2",
)
