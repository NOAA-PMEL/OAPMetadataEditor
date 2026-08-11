"""Generic "Observed property" variable form descriptor — OCADS v4.9,
xsi:type="std_observed_variable".

Field set drawn from Metadata_template_4.9.xlsx ("Observed property
(repeatable)" section, rows 126-172), cross-checked against LQ_Variables.xml's
`std_observed_variable` block for XML element names/nesting (that sample's
xsi:type matches the docx/code value exactly here — no name mismatch, unlike
DIC/TA/pH). This is the generic slot for variables that aren't a dedicated
carbon-system parameter (Temperature, Dissolved Oxygen, Nitrate, Salinity,
Phosphate, Silicate, etc.) — a user-added list, not a fixed universe.

Same overall shape as DIC (shared base variable fields, sampling/preservation,
a fuller analyzing-instrument card with calibration_history +
sensor_data_conversion) MINUS DIC's top-level blank-correction card, which is
carbon-system-specific and doesn't apply here. Unlike most other variable
types, this section requires BOTH the standard name AND units (template col7 =
Y on both rows 127 and 128). Named groups keep the v4.9 JSON nesting; `when`
uses absolute dotted paths from the form root. Researcher identity is entered
once in the Investigators tab and referenced here by object_id (personSelect)
— never re-typed.
"""

STD_OBSERVED_VARIABLE_DESCRIPTOR = {
    "id": "std_observed_variable",
    "title": "Observed property",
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
                                 "vocabulary": "std_standard_name", "required": True,
                                 "placeholder": "e.g., Temperature"},
                            ],
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., T, T_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "required": True, "placeholder": "e.g., T"},
                                ],
                            },
                        },
                        {"kind": "text", "name": "units", "label": "Units",
                         "help": "Units of the variable, e.g., oC, umol/kg SW.",
                         "placeholder": "e.g., oC", "required": True},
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
                        {"kind": "select", "name": "discrete_or_continuous",
                         "label": "Discrete or continuous", "vocabulary": "discrete_or_continuous"},
                        {"kind": "select", "name": "reporting_method", "label": "Measured or calculated",
                         "help": "Whether the variable is measured directly, or calculated from other variables.",
                         "options": [
                             {"value": "measured", "label": "Measured"},
                             {"value": "calculated", "label": "Calculated"},
                         ]},
                    ],
                },
            ],
        },

        # === Sampling & preservation (card) — measured only ============
        {
            "kind": "group",
            "name": "measured",
            "anchor": "measurement",
            "label": "Sampling & preservation",
            "when": {"eq": ["reporting_method", "measured"]},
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

        # === Analysis & standardization (card) — measured only =========
        {
            "kind": "group",
            "name": "analysis",
            "anchor": "analysis",
            "label": "Analysis & standardization",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {
                    "kind": "group",
                    "name": "analyzing_instrument",
                    "label": "Analyzing instrument",
                    "children": [
                        {"kind": "vocab", "name": "type", "label": "Analyzing instrument type",
                         "vocabulary": "analyzing_instrument_type"},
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
                                {
                                    "kind": "group",
                                    "name": "certified_reference_material",
                                    "label": "Certified reference material (CRM)",
                                    "children": [
                                        {"kind": "text", "name": "manufacturer", "label": "CRM manufacturer"},
                                        {"kind": "text", "name": "batch_number", "label": "Batch number"},
                                    ],
                                },
                                {"kind": "checkbox", "name": "reported_values_adjusted_to_crm",
                                 "label": "Reported values adjusted to CRM?"},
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
                {
                    "kind": "group",
                    "name": "sensor_data_conversion",
                    "label": "Sensor data conversion (autonomous sensors only)",
                    "children": [
                        {"kind": "text", "name": "conversion_calculation_method",
                         "label": "Method to calculate reported values from raw data"},
                        {
                            "kind": "group",
                            "name": "conversion_software",
                            "label": "Conversion software",
                            "children": [
                                {"kind": "text", "name": "version",
                                 "label": "Software version used for the calculation"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === Calculation (card) — calculated variables only ============
        {
            "kind": "group",
            "name": "calculated",
            "anchor": "calculation",
            "label": "Calculation",
            "when": {"eq": ["reporting_method", "calculated"]},
            "children": [
                {
                    "kind": "group",
                    "name": "calculation",
                    "label": "Calculation method",
                    "children": [
                        {
                            "kind": "group",
                            "name": "calculation_method",
                            "label": "Method & parameters",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Calculation method and parameters",
                                 "help": "e.g., a MATLAB version of CO2SYS with the dissociation constants of Lueker et al., 2000."},
                            ],
                        },
                    ],
                },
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
