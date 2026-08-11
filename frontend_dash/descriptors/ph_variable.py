"""pH variable form descriptor — OCADS v4.9, xsi:type="pH".

Field set restored to the FULL v4.9 template field set (rows 271-324 of
Metadata_template_4.9.xlsx, pH section) — NOT the old trimmed Grails-era set
that used to live here. Cross-checked against LQ_Variables.xml's `pH_measured`
block (lines 400-523) for XML element names/nesting only (that sample uses the
older `pH_measured` xsi:type name; the docx/code value is `pH`). Same overall
shape as DIC/TA (shared base variable fields) plus pH-specific pieces: pH scale
+ two report/measurement temperatures, a `pH_standards` array and
`pH_indicator_dye` sub-group inside calibration, and no units field (pH is
dimensionless) and no certified_reference_material (pH has no CRM in the
template). Named groups keep the v4.9 JSON nesting; `when` uses absolute
dotted paths from the form root. Researcher identity is entered once in the
Investigators tab and referenced here by object_id (personSelect) — never
re-typed.
"""

PH_VARIABLE_DESCRIPTOR = {
    "id": "pH",
    "title": "pH",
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
                                 "vocabulary": "ph_standard_name", "required": True,
                                 "placeholder": "e.g., pH"},
                            ],
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., pH, pH_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "placeholder": "e.g., pH"},
                                ],
                            },
                        },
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
                        {"kind": "select", "name": "discrete_or_continuous", "label": "Discrete or continuous",
                         "vocabulary": "discrete_or_continuous"},
                        {"kind": "select", "name": "reporting_method", "label": "Measured or calculated",
                         "help": "Whether the variable is measured directly, or calculated from other variables. For example, pH can be calculated from DIC and TA.",
                         "options": [
                             {"value": "measured", "label": "Measured"},
                             {"value": "calculated", "label": "Calculated"},
                         ]},
                    ],
                },
                {
                    "kind": "group",
                    "label": "pH scale & temperature",
                    "children": [
                        {"kind": "vocab", "name": "ph_scale", "label": "pH scale",
                         "vocabulary": "ph_scale",
                         "help": "The pH scale for the reported pH results, e.g., total scale, seawater scale, NBS scale."},
                        {"kind": "text", "name": "ph_report_temperature",
                         "label": "At what temperature was pH reported",
                         "help": 'A constant value, or e.g. "in-situ temperature", "temperature of analysis".'},
                        {"kind": "text", "name": "measurement_temperature",
                         "label": "Temperature of pH measurement",
                         "help": "Temperature at which the samples were measured."},
                        {"kind": "text", "name": "temperature_correction_method",
                         "label": "Temperature correction method",
                         "help": "How the temperature effect was corrected."},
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
                                 "label": "Calibration technique description",
                                 "help": "Description of the pH calibration procedures."},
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
                                {
                                    "kind": "array",
                                    "name": "pH_standards",
                                    "label": "pH values of the standards",
                                    "help": "e.g., 4.0, 7.0, 10.0.",
                                    "itemLabel": "standard",
                                    "addLabel": "Add standard",
                                    "item": {
                                        "kind": "group",
                                        "children": [
                                            {"kind": "text", "name": "value", "label": "Standard value"},
                                        ],
                                    },
                                },
                                {"kind": "text", "name": "temperature_calibration",
                                 "label": "Temperature of calibration"},
                                {"kind": "text", "name": "calibration_certificate_info",
                                 "label": "Calibration certificate info"},
                                {
                                    "kind": "group",
                                    "name": "pH_indicator_dye",
                                    "label": "pH indicator dye",
                                    "children": [
                                        {"kind": "text", "name": "type", "label": "Type of pH dye"},
                                        {"kind": "text", "name": "manufacturer",
                                         "label": "Manufacture of pH dye"},
                                        {"kind": "select", "name": "purified", "label": "Purified?",
                                         "options": [
                                             {"value": "Yes", "label": "Yes"},
                                             {"value": "No", "label": "No"},
                                         ]},
                                        {"kind": "text", "name": "unpurified_correction",
                                         "label": "Correction for unpurified dye"},
                                        {"kind": "text", "name": "dye_correction_method",
                                         "label": "Dye correction method"},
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
