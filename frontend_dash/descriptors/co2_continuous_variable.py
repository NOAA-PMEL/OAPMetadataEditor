"""xCO2/pCO2/fCO2 (continuous) variable form descriptor — OCADS v4.9,
xsi:type="co2_continuous_variable".

Field set drawn from Metadata_template_4.9.xlsx (xCO2/pCO2/fCO2 continuous
section, rows 325-408) cross-checked against LQ_Variables.xml's
`co2_continuous_variable` block (lines 659-846) for XML element names/nesting.
This is the richest of the new v4.9 variable types: an equilibrator block, three
near-identical pressure/temperature sensor sub-blocks (equilibrator temperature,
equilibrator pressure, atmospheric pressure), a gas detector + calibration block
(with a standard-gases array), an "atm_co2" (CO2 in marine air) block, and a
calculation block for calculated variables.

Structure: each top-level anchored group is a content card; its direct child
groups become numbered sub-sections and left-navbar steps, while direct child
fields (not groups) render inline in the card without their own sub-section
number (see `_render_card` in shared/form_engine.py). Named groups add real
v4.9 JSON nesting; unnamed groups are visual only. `when` uses absolute dotted
paths from the form root. Researcher identity is entered once in the
Investigators tab and referenced here by object_id (personSelect) — never
re-typed.

The three pressure/temperature sensor sub-blocks share an identical shape (a
sensor location, a nested instrument/calibration sub-block, and comments), so
`_sensor_block` builds each from its name/label/accuracy-label/precision-label
rather than repeating the dict three times.
"""


def _sensor_block(name: str, label: str, accuracy_label: str, precision_label: str) -> dict:
    """One of the three pressure/temperature sensor sub-sections (equilibrator
    temperature, equilibrator pressure, atmospheric pressure) — identically
    shaped, differing only in JSON name, sub-section label, and the units on
    the accuracy/precision labels."""
    return {
        "kind": "group",
        "name": name,
        "label": label,
        "children": [
            {"kind": "text", "name": "sensor_location", "label": "Location"},
            {
                "kind": "group",
                "name": "sensor",
                "label": "Sensor",
                "children": [
                    {"kind": "text", "name": "manufacturer", "label": "Manufacturer"},
                    {"kind": "text", "name": "model", "label": "Model"},
                    {"kind": "text", "name": "serial", "label": "Serial number"},
                    {"kind": "text", "name": "accuracy", "label": accuracy_label},
                    {"kind": "text", "name": "precision", "label": precision_label},
                    {
                        "kind": "group",
                        "name": "calibration",
                        "children": [
                            {"kind": "text", "name": "description", "label": "Calibration"},
                        ],
                    },
                ],
            },
            {"kind": "text", "name": "comments", "label": "Comments"},
        ],
    }


CO2_CONTINUOUS_VARIABLE_DESCRIPTOR = {
    "id": "co2_continuous_variable",
    "title": "xCO2/pCO2/fCO2 (continuous)",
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
                                 "placeholder": "e.g., Fugacity of CO2 (fCO2)"},
                            ],
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., fCO2, fCO2_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "placeholder": "e.g., fCO2"},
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

        # === Reporting temperature & corrections (card) — root-level scalars
        {
            "kind": "group",
            "anchor": "reporting",
            "label": "Reporting temperature & corrections",
            "children": [
                {"kind": "text", "name": "co2_report_temperature",
                 "label": "At what temperature was fCO2 reported",
                 "help": 'A constant value, or e.g. "in-situ temperature", "temperature of analysis".'},
                {"kind": "text", "name": "water_vapor_correction_method",
                 "label": "Water vapor correction method",
                 "help": "How the water vapor pressure inside the equilibrator was determined."},
                {"kind": "text", "name": "temperature_correction_method",
                 "label": "Temperature correction method",
                 "help": "How the temperature effect was corrected."},
                {"kind": "text", "name": "co2_drying_method",
                 "label": "Drying method for CO2 gas",
                 "help": "The method used to dry the gas coming out of the CO2 equilibrator, before it is pumped into the CO2 sensor."},
                {"kind": "text", "name": "xco2_pco2_calculation_method",
                 "label": "Method to calculate pCO2 from xCO2"},
                {"kind": "text", "name": "pco2_fco2_calculation_method",
                 "label": "Method to calculate fCO2 from pCO2"},
            ],
        },

        # === Seawater intake (card) — measured only ====================
        {
            "kind": "group",
            "name": "measured",
            "anchor": "measurement",
            "label": "Seawater intake",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {"kind": "text", "name": "collection_method", "label": "Sampling method"},
                {
                    "kind": "group",
                    "name": "sampling",
                    "label": "Intake",
                    "children": [
                        {
                            "kind": "group",
                            "name": "intake",
                            "children": [
                                {"kind": "text", "name": "location",
                                 "label": "Location of seawater intake"},
                                {"kind": "text", "name": "depth",
                                 "label": "Depth of seawater intake"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === Equilibrator (card) — measured only ========================
        {
            "kind": "group",
            "name": "equilibrator",
            "anchor": "equilibrator",
            "label": "Equilibrator",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {
                    "kind": "group",
                    "label": "Equilibrator",
                    "children": [
                        {"kind": "vocab", "name": "type", "label": "Equilibrator type",
                         "vocabulary": "equilibrator_type"},
                        {"kind": "text", "name": "volume", "label": "Equilibrator volume (L)"},
                        {"kind": "checkbox", "name": "vented", "label": "Vented"},
                        {"kind": "text", "name": "water_flow_rate", "label": "Water flow rate (L/min)"},
                        {"kind": "text", "name": "gas_flow_rate", "label": "Headspace gas flow rate (L/min)"},
                    ],
                },
            ],
        },

        # === Pressure & temperature sensors (card) — measured only ======
        # Unnamed card: the three named child groups below stay root-level.
        {
            "kind": "group",
            "anchor": "sensors",
            "label": "Pressure & temperature sensors",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                _sensor_block("eq_temperature_measurement", "Equilibrator temperature sensor",
                              "Accuracy (degrees C)", "Precision (degrees C)"),
                _sensor_block("eq_pressure_measurement", "Equilibrator pressure sensor",
                              "Accuracy (hPa)", "Precision (hPa)"),
                _sensor_block("atm_pressure_measurement", "Atmospheric pressure sensor",
                              "Accuracy (hPa)", "Precision (hPa)"),
            ],
        },

        # === Gas detector & method (card) — measured only ===============
        {
            "kind": "group",
            "name": "analysis",
            "anchor": "analysis",
            "label": "Gas detector & method",
            "when": {"eq": ["reporting_method", "measured"]},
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
                        {"kind": "text", "name": "measurement_frequency", "label": "Measurement frequency"},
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
                                 "label": "Calibration temperature"},
                                {
                                    "kind": "group",
                                    "name": "standard_gases",
                                    "label": "Standard gas information",
                                    "children": [
                                        {
                                            "kind": "array",
                                            "name": "gases",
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
                {
                    "kind": "group",
                    "name": "sensor_data_conversion",
                    "label": "Sensor data conversion",
                    "children": [
                        {"kind": "text", "name": "conversion_calculation_method",
                         "label": "Method to calculate reported values from raw data"},
                        {
                            "kind": "group",
                            "name": "conversion_software",
                            "children": [
                                {"kind": "text", "name": "version",
                                 "label": "Software version used for the calculation"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === CO2 in marine air (card) — measured only ===================
        {
            "kind": "group",
            "name": "atm_co2",
            "anchor": "atm_co2",
            "label": "CO2 in marine air",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {
                    "kind": "group",
                    "label": "CO2 in marine air",
                    "children": [
                        {"kind": "select", "name": "measured", "label": "Measured?",
                         "options": [
                             {"value": "true", "label": "Yes"},
                             {"value": "false", "label": "No"},
                         ]},
                        {"kind": "text", "name": "measurement_interval", "label": "Measurement interval"},
                        {"kind": "text", "name": "location", "label": "Location"},
                        {"kind": "text", "name": "height", "label": "Height (m)"},
                        {"kind": "text", "name": "drying_method", "label": "Drying method"},
                    ],
                },
            ],
        },

        # === Calculation (card) — calculated variables only =============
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
                                {
                                    "kind": "group",
                                    "name": "reference",
                                    "children": [
                                        {"kind": "textarea", "name": "description", "label": "Reference"},
                                    ],
                                },
                                {"kind": "textarea", "name": "description",
                                 "label": "Calculation method and parameters description"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === Uncertainty & QC (card) =====================================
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

        # === Researchers (card) ==========================================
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
