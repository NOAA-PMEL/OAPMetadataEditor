"""pCO2/fCO2 (discrete) variable form descriptor — OCADS v4.9, xsi:type="co2_discrete_variable".

Field set drawn from `designref/Metadata_template_4_9.xlsx` (pCO2/fCO2 discrete section,
rows 409-458) cross-checked against `designref/LQ_Variables.xml`'s `co2_discrete_variable`
block (lines 529-649) for XML element names/nesting.

Unlike DIC/TALK/pH, the discrete pCO2/fCO2 section has NO measured/calculated split in the
v4.9 schema — there is no `<calculated>` block for this type in the sample XML, so this
descriptor has no `reporting_method` field, no `when` gating, and no "Calculation" card.
"Discrete vs continuous" is likewise not a form field — it's fixed structurally by which
xsi:type/descriptor the user picked when adding the variable.

Structure: each top-level anchored group is a content card; its direct child groups become
numbered sub-sections and left-navbar steps. Named groups add real v4.9 JSON nesting;
unnamed groups are visual only. Researcher identity is entered once in the Investigators
tab and referenced here by object_id (personSelect) — never re-typed.
"""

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
                            "children": [
                                {"kind": "vocab", "name": "term", "label": "Full variable name",
                                 "vocabulary": "co2_standard_name", "required": True,
                                 "placeholder": "e.g., Partial pressure of CO2 (pCO2)"},
                            ],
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
                                     "placeholder": "e.g., pCO2"},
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
                                     "vocabulary": "observation_type"},
                                ],
                            },
                        },
                    ],
                },
            ],
        },

        # === Reporting temperature & corrections (card) — root-level scalars
        {
            "kind": "group",
            "anchor": "reporting",
            "label": "Reporting temperature & corrections",
            "children": [
                {
                    "kind": "group",
                    "label": "Temperature & corrections",
                    "children": [
                        {"kind": "text", "name": "co2_report_temperature",
                         "label": "At what temperature was pCO2 reported",
                         "help": 'A constant value, or e.g. "in-situ temperature", "temperature of analysis".'},
                        {"kind": "text", "name": "measurement_temperature",
                         "label": "Temperature of measurement",
                         "help": "Temperature at which the samples were analyzed."},
                        {"kind": "text", "name": "water_vapor_correction_method",
                         "label": "Water vapor correction method",
                         "help": "How the water vapor pressure inside the equilibrator was determined."},
                        {"kind": "text", "name": "temperature_correction_method",
                         "label": "Temperature correction method",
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
                        {"kind": "text", "name": "precision", "label": "Precision"},
                        {"kind": "text", "name": "accuracy", "label": "Accuracy"},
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
                                            {"kind": "text", "name": "date", "label": "Date"},
                                            {"kind": "text", "name": "location", "label": "Location"},
                                        ],
                                    },
                                },
                                {"kind": "text", "name": "calibration_certificate_info",
                                 "label": "Calibration certificate info"},
                                {"kind": "text", "name": "calibration_temperature",
                                 "label": "Temperature of calibration"},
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
                                                     "label": "Manufacturer of standard gas"},
                                                    {"kind": "text", "name": "concentration",
                                                     "label": "Concentration"},
                                                    {"kind": "text", "name": "uncertainty",
                                                     "label": "Uncertainty"},
                                                ],
                                            },
                                        },
                                        {"kind": "checkbox", "name": "wmo_traceable",
                                         "label": "Traceable to WMO standards"},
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
        {
            "kind": "group",
            "anchor": "quality",
            "label": "Uncertainty & QC",
            "children": [
                {
                    "kind": "group",
                    "name": "overall_uncertainty",
                    "label": "Overall uncertainty",
                    "children": [
                        {"kind": "text", "name": "value", "label": "Uncertainty"},
                        {"kind": "text", "name": "uncertainty_description",
                         "label": "How was the uncertainty defined"},
                    ],
                },
                {"kind": "vocab", "name": "appropriate_use_quality", "label": "Weather or climate quality",
                 "vocabulary": "appropriate_use_quality"},
                {
                    "kind": "group",
                    "label": "Quality control",
                    "children": [
                        {"kind": "textarea", "name": "qc_steps_taken",
                         "label": "QC steps taken"},
                    ],
                },
                {"kind": "textarea", "name": "additional_information",
                 "label": "Other detailed information"},
            ],
        },

        # === Researchers (card) =========================================
        {
            "kind": "group",
            "anchor": "researchers",
            "label": "Researchers",
            "children": [
                {
                    "kind": "group",
                    "name": "measurement_researcher",
                    "label": "Researcher who measured this variable",
                    "children": [
                        {"kind": "personSelect", "name": "object_id", "label": "Person",
                         "help": "Choose a person added in the Investigators tab."},
                        {"kind": "text", "name": "role", "label": "Role"},
                        {"kind": "text", "name": "comment", "label": "Comment"},
                    ],
                },
                {
                    "kind": "group",
                    "name": "qc_researcher",
                    "label": "Researcher who QCed this variable",
                    "children": [
                        {"kind": "personSelect", "name": "object_id", "label": "Person",
                         "help": "Choose a person added in the Investigators tab."},
                        {"kind": "text", "name": "role", "label": "Role"},
                        {"kind": "text", "name": "comment", "label": "Comment"},
                    ],
                },
            ],
        },
    ],
}
