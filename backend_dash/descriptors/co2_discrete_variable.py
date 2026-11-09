"""pCO2/fCO2 (discrete) variable form descriptor: OCADS v4.9, xsi:type="co2_discrete_variable".

Field set drawn from `designref/Metadata_template_4_9.xlsx` (pCO2/fCO2 discrete section,
rows 409-458) cross-checked against `designref/LQ_Variables.xml`'s `co2_discrete_variable`
block (lines 529-649) for XML element names/nesting.

Unlike DIC/TALK/pH, the discrete pCO2/fCO2 section has NO measured/calculated split in the
v4.9 schema: there is no `<calculated>` block for this type in the sample XML, so this
descriptor has no `reporting_method` field, no `when` gating, and no "Calculation" card.
"Discrete vs continuous" is likewise not a form field; it is fixed structurally by which
xsi:type and descriptor the user picked when adding the variable.

Structure: each top-level anchored group is a content card; its direct child groups become
numbered sub-sections and left-navbar steps. Named groups add real v4.9 JSON nesting;
unnamed groups are visual only. Researcher identity is entered once in the Investigators
tab and referenced here by object_id (personSelect).
"""

from backend_dash.descriptors.variable_blocks import (
    quality_card,
    related_variables_field,
    researchers_card,
    standard_name_fields,
)
from backend_dash.descriptors.vocab import boolean_select

CO2_DISCRETE_VARIABLE_DESCRIPTOR = {
    "id": "co2_discrete_variable",
    "title": "pCO2/fCO2 (discrete)",
    "fields": [
        # === Identity & units (card) ===================================
        {
            "kind": "group",
            "anchor": "identity",
            "label": "Identity & units",
            "hideRequiredBadge": True,
            "children": [
                {
                    "kind": "group",
                    "label": "Variable identity",
                    "children": [
                        {
                            "kind": "group",
                            "name": "standard_name",
                            "label": "Variable full name",
                            "help": "Controlled-vocabulary full name of the variable.",
                            "children": standard_name_fields(
                                {"kind": "vocab", "name": "term", "label": "Full variable name",
                                 "vocabulary": "co2_standard_name", "required": True,
                                 "placeholder": "e.g., Partial pressure of CO2 (pCO2)"}
                            ),
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., pCO2, pCO2_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "required": True, "placeholder": "e.g., pCO2"},
                                ],
                            },
                        },
                        {"kind": "text", "name": "units", "label": "Units",
                         "help": "Units of the variable, e.g., uatm.",
                         "placeholder": "e.g., uatm"},
                        {
                            "kind": "array",
                            "name": "observation_types",
                            "label": "Observation type",
                            "itemLabel": "observation type",
                            "addLabel": "Add observation type",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "vocab", "name": "term", "label": "Observation type",
                                     "vocabulary": "observation_type", "required": True},
                                ],
                            },
                        },
                        related_variables_field(),
                    ],
                },
            ],
        },

        # === Reporting temperature & corrections (card) - root-level scalars
        {
            "kind": "group",
            "anchor": "reporting",
            "label": "Reporting temperature & corrections",
            "children": [
                {
                    "kind": "group",
                    "label": "Temperature & corrections",
                    "children": [
                        # co2_measured_base makes all three correction/report
                        # fields REQUIRED, and this type has no calculated branch
                        # to exempt them. <measurement_temperature> is the one
                        # optional member: measured_value, so its unit is the
                        # editor's own, without degrees_c's fixed restriction.
                        {"kind": "text", "name": "co2_report_temperature",
                         "label": "At what temperature was pCO2 reported", "required": True,
                         "help": 'A constant value, or e.g. "in-situ temperature", "temperature of analysis".'},
                        {"kind": "value_unit", "name": "measurement_temperature",
                         "label": "Temperature of measurement", "unit_mode": "editable",
                         "help": "Temperature at which the samples were analyzed."},
                        {"kind": "text", "name": "water_vapor_correction_method",
                         "label": "Water vapor correction method", "required": True,
                         "help": "How the water vapor pressure inside the equilibrator was determined."},
                        {"kind": "text", "name": "temperature_correction_method",
                         "label": "Temperature correction method", "required": True,
                         "help": "How the temperature effect was corrected."},
                    ],
                },
            ],
        },

        # === Sampling & preservation (card) =============================
        {
            "kind": "group",
            "name": "measured",
            "anchor": "measurement",
            "label": "Sampling & preservation",
            "children": [
                {
                    "kind": "group",
                    "label": "Sampling",
                    "children": [
                        {"kind": "text", "name": "collection_method", "label": "Sampling method"},
                        {"kind": "vocab", "name": "collection_instrument_type",
                         "label": "Sampling instrument", "vocabulary": "sampling_instrument_type"},
                    ],
                },
                {
                    "kind": "group",
                    "name": "sampling",
                    "label": "Sample handling",
                    "children": [
                        {"kind": "text", "name": "field_replicate_info",
                         "label": "Field replicate information"},
                        {
                            "kind": "group",
                            "name": "sample_preservation",
                            "label": "Sample preservation",
                            "children": [
                                {"kind": "text", "name": "preservative",
                                 "label": "How were the samples preserved (e.g., Mercury Chloride)"},
                                {"kind": "text", "name": "volume",
                                 "label": "Preservative volume/concentration"},
                                {"kind": "text", "name": "correction_description",
                                 "label": "Preservative correction description"},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "sample_storage",
                            "label": "Sample storage",
                            "children": [
                                {"kind": "text", "name": "method_description",
                                 "label": "Storage method description"},
                                {"kind": "text", "name": "container_volume",
                                 "label": "Container volume"},
                                {"kind": "text", "name": "headspace_volume",
                                 "label": "Headspace volume"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === Gas detector & method (card) ================================
        {
            "kind": "group",
            "name": "analysis",
            "anchor": "analysis",
            "label": "Gas detector & method",
            "children": [
                {
                    "kind": "group",
                    "name": "gas_detector",
                    "label": "Gas detector",
                    "children": [
                        {"kind": "vocab", "name": "type", "label": "Detector type",
                         "vocabulary": "co2_detector_type"},
                        {"kind": "text", "name": "manufacturer", "label": "Manufacturer"},
                        {"kind": "text", "name": "model", "label": "Model"},
                        {"kind": "text", "name": "serial", "label": "Serial number"},
                        {"kind": "value_unit", "name": "precision", "label": "Precision",
                         "unit_mode": "editable"},
                        {"kind": "value_unit", "name": "accuracy", "label": "Accuracy",
                         "unit_mode": "editable"},
                        {
                            "kind": "group",
                            "name": "calibration",
                            "label": "Calibration",
                            "children": [
                                {"kind": "text", "name": "type",
                                 "label": "Factory/lab/field calibration"},
                                {"kind": "textarea", "name": "description",
                                 "label": "Calibration technique description"},
                                {
                                    "kind": "group",
                                    "name": "method_reference",
                                    "label": "Method reference",
                                    "children": [
                                        {"kind": "text", "name": "description",
                                         "label": "Calibration method reference"},
                                    ],
                                },
                                {"kind": "text", "name": "frequency",
                                 "label": "Frequency of calibration"},
                                {
                                    "kind": "array",
                                    "name": "calibration_history",
                                    "label": "Calibration history",
                                    "help": "Prior calibration records for this detector.",
                                    "itemLabel": "entry",
                                    "addLabel": "Add calibration record",
                                    "item": {
                                        "kind": "group",
                                        "children": [
                                            {"kind": "text", "name": "description", "label": "Description"},
                                            # calibration_event/date is xs:dateTime.
                                            {"kind": "text", "name": "date", "label": "Date and time",
                                             "xml_format": "dateTime",
                                             "placeholder": "YYYY-MM-DDThh:mm:ss"},
                                            {"kind": "select", "name": "location", "label": "Location",
                                             "vocabulary": "calibration_location"},
                                        ],
                                    },
                                },
                                {"kind": "text", "name": "calibration_certificate_info",
                                 "label": "Calibration certificate info"},
                                # calibration_temperature is degrees_c: the XSD
                                # pins its unit to "degrees C", so the unit is
                                # shown rather than typed.
                                {"kind": "value_unit", "name": "calibration_temperature",
                                 "label": "Temperature of calibration",
                                 "unit_mode": "fixed", "fixed_unit": "degrees C"},
                                {
                                    "kind": "group",
                                    "name": "standard_gases",
                                    "label": "Standard gas information",
                                    "children": [
                                        {
                                            "kind": "array",
                                            "name": "gases",
                                            "label": "Standard gases",
                                            "itemLabel": "gas",
                                            "addLabel": "Add standard gas",
                                            "item": {
                                                "kind": "group",
                                                "children": [
                                                    {"kind": "text", "name": "manufacturer",
                                                     "label": "Manufacturer of standard gas",
                                                     "required": True},
                                                    {"kind": "value_unit", "name": "concentration",
                                                     "label": "Concentration", "unit_mode": "editable",
                                                     "required": True},
                                                    {"kind": "value_unit", "name": "uncertainty",
                                                     "label": "Uncertainty", "unit_mode": "editable",
                                                     "required": True},
                                                ],
                                            },
                                        },
                                        boolean_select("wmo_traceable",
                                         "Traceable to WMO standards",
                                         requiredWhen={"or": [
                                             {"truthy": "analysis.gas_detector.calibration.type"},
                                             {"truthy": "analysis.gas_detector.calibration.description"},
                                             {"truthy": "analysis.gas_detector.calibration.method_reference.description"},
                                             {"truthy": "analysis.gas_detector.calibration.frequency"},
                                             {"truthy": "analysis.gas_detector.calibration.calibration_certificate_info"},
                                             {"truthy": "analysis.gas_detector.calibration.calibration_temperature"},
                                         ]}),
                                    ],
                                },
                            ],
                        },
                    ],
                },
                {
                    "kind": "group",
                    "name": "method",
                    "label": "Method",
                    "children": [
                        {"kind": "textarea", "name": "description",
                         "label": "Analyzing method description"},
                        {"kind": "text", "name": "reference", "label": "Method reference (citation)"},
                    ],
                },
                {"kind": "text", "name": "deviations_from_method", "label": "Deviations from method"},
            ],
        },

        # === Uncertainty & QC (card) ===================================
        quality_card(),

        # === Researchers (card) =========================================
        researchers_card(),
    ],
}
