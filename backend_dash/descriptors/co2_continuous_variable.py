"""xCO2/pCO2/fCO2 (continuous) variable form descriptor: OCADS v4.9,
xsi:type="co2_continuous_variable".

Field set drawn from Metadata_template_4.9.xlsx (xCO2/pCO2/fCO2 continuous
section, rows 325-408) cross-checked against LQ_Variables.xml's
`co2_continuous_variable` block (lines 659-846) for XML element names/nesting.
This is the richest of the v4.9 variable types: an equilibrator block, three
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
Investigators tab and referenced here by object_id (personSelect).

The three pressure/temperature sensor sub-blocks share an identical shape (a
sensor location, a nested instrument/calibration sub-block, and comments), so
`_sensor_block` builds each from its name/label/accuracy-label/precision-label
rather than repeating the dict three times.
"""

from backend_dash.descriptors.variable_blocks import (
    quality_card,
    related_variables_field,
    researchers_card,
    standard_name_fields,
)
from backend_dash.descriptors.vocab import boolean_select


def _sensor_block(name: str, label: str, accuracy_label: str, precision_label: str) -> dict:
    """One of the three pressure/temperature sensor sub-sections (equilibrator
    temperature, equilibrator pressure, atmospheric pressure), identically
    shaped, differing only in JSON name, sub-section label, and the
    accuracy/precision labels."""
    # sensor_measurement is optional, but once the block holds anything the XSD
    # requires <sensor_location> and <comments> alongside the sensor itself, so
    # each of the block's fields turns the other two into requirements.
    def _populated_by(*others: str) -> dict:
        return {"or": [{"truthy": f"{name}.{other}"} for other in others]}

    sensor_fields = (
        "sensor.manufacturer",
        "sensor.model",
        "sensor.serial",
        "sensor.accuracy",
        "sensor.precision",
        "sensor.calibration.description",
    )
    return {
        "kind": "group",
        "name": name,
        "label": label,
        "children": [
            {"kind": "text", "name": "sensor_location", "label": "Location",
             "requiredWhen": _populated_by("comments", *sensor_fields)},
            {
                "kind": "group",
                "name": "sensor",
                "label": "Sensor",
                "children": [
                    {"kind": "text", "name": "manufacturer", "label": "Manufacturer"},
                    {"kind": "text", "name": "model", "label": "Model"},
                    {"kind": "text", "name": "serial", "label": "Serial number"},
                    {"kind": "value_unit", "name": "accuracy", "label": accuracy_label,
                     "unit_mode": "editable"},
                    {"kind": "value_unit", "name": "precision", "label": precision_label,
                     "unit_mode": "editable"},
                    {
                        "kind": "group",
                        "name": "calibration",
                        "children": [
                            {"kind": "text", "name": "description", "label": "Calibration"},
                        ],
                    },
                ],
            },
            {"kind": "text", "name": "comments", "label": "Comments",
             "requiredWhen": _populated_by("sensor_location", *sensor_fields)},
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
                            "children": standard_name_fields(
                                {"kind": "vocab", "name": "term", "label": "Full variable name",
                                 "vocabulary": "co2_standard_name", "required": True,
                                 "placeholder": "e.g., Fugacity of CO2 (fCO2)"}
                            ),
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
                                     "required": True, "placeholder": "e.g., fCO2"},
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

        # === Reporting temperature & corrections (card) - root-level scalars
        {
            "kind": "group",
            "anchor": "reporting",
            "label": "Reporting temperature & corrections",
            "children": [
                # co2_measured_base makes these three REQUIRED on the measured
                # branch; the calculated branch has none of them.
                {"kind": "text", "name": "co2_report_temperature",
                 "label": "At what temperature was fCO2 reported",
                 "requiredWhen": {"eq": ["reporting_method", "measured"]},
                 "help": 'A constant value, or e.g. "in-situ temperature", "temperature of analysis".'},
                {"kind": "text", "name": "water_vapor_correction_method",
                 "label": "Water vapor correction method",
                 "requiredWhen": {"eq": ["reporting_method", "measured"]},
                 "help": "How the water vapor pressure inside the equilibrator was determined."},
                {"kind": "text", "name": "temperature_correction_method",
                 "label": "Temperature correction method",
                 "requiredWhen": {"eq": ["reporting_method", "measured"]},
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

        # === Seawater intake (card) - measured only ====================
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
                                # continuous_var_sampling_info's two fields: once the
                                # intake object exists at all (either is entered),
                                # the XSD requires both.
                                {"kind": "text", "name": "location",
                                 "label": "Location of seawater intake",
                                 "requiredWhen": {"truthy": "measured.sampling.intake.depth"}},
                                # depth_m: a NON-NEGATIVE decimal in meters.
                                {"kind": "value_unit", "name": "depth",
                                 "label": "Depth of seawater intake", "unit_mode": "fixed",
                                 "fixed_unit": "meters", "min": 0,
                                 "requiredWhen": {"truthy": "measured.sampling.intake.location"}},
                            ],
                        },
                    ],
                },
            ],
        },

        # === Equilibrator (card) - measured only ========================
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
                        {"kind": "value_unit", "name": "volume", "label": "Equilibrator volume",
                         "unit_mode": "editable"},
                        boolean_select("vented", "Vented"),
                        {"kind": "value_unit", "name": "water_flow_rate", "label": "Water flow rate (L/min)",
                         "unit_mode": "fixed", "fixed_unit": "liters/minute"},
                        {"kind": "value_unit", "name": "gas_flow_rate",
                         "label": "Headspace gas flow rate (L/min)",
                         "unit_mode": "fixed", "fixed_unit": "liters/minute"},
                    ],
                },
            ],
        },

        # === Pressure & temperature sensors (card) - measured only ======
        # Unnamed card: the three named child groups below stay root-level.
        {
            "kind": "group",
            "anchor": "sensors",
            "label": "Pressure & temperature sensors",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                # accuracy/precision are dimensioned_quantity: the unit is the
                # editable input beside each value, so no unit is baked into
                # the label; the group label still says which sensor this is.
                _sensor_block("eq_temperature_measurement", "Equilibrator temperature sensor",
                              "Accuracy", "Precision"),
                _sensor_block("eq_pressure_measurement", "Equilibrator pressure sensor",
                              "Accuracy", "Precision"),
                _sensor_block("atm_pressure_measurement", "Atmospheric pressure sensor",
                              "Accuracy", "Precision"),
            ],
        },

        # === Gas detector & method (card) - measured only ===============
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
                                 "label": "Calibration temperature",
                                 "unit_mode": "fixed", "fixed_unit": "degrees C"},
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
                                {"kind": "text", "name": "package_name",
                                 "label": "Software package name",
                                 "requiredWhen": {
                                     "truthy": "analysis.sensor_data_conversion.conversion_software.version"
                                 }},
                                {"kind": "text", "name": "version",
                                 "label": "Software version used for the calculation"},
                            ],
                        },
                    ],
                },
            ],
        },

        # === CO2 in marine air (card) - measured only ===================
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
                        # atm_co2/@measured is a REQUIRED attribute whenever the
                        # element exists at all; the serializer only emits
                        # <atm_co2> once this is answered (see
                        # xml_serializer._write_co2_tail), so leaving it blank
                        # while a sibling field is filled would silently drop
                        # that data rather than exporting an invalid attribute.
                        {"kind": "select", "name": "measured", "label": "Measured?",
                         "options": [
                             {"value": "true", "label": "Yes"},
                             {"value": "false", "label": "No"},
                         ],
                         "requiredWhen": {"or": [
                             {"truthy": "atm_co2.location"},
                             {"truthy": "atm_co2.height"},
                             {"truthy": "atm_co2.drying_method"},
                             {"truthy": "atm_co2.measurement_interval"},
                         ]}},
                        # atm_co2's location / height / drying_method /
                        # measurement_interval are ONE optional sequence: absent
                        # as a whole, but once any of them is entered the first
                        # three are required together. `measured="true"` alone
                        # does not make the sequence mandatory.
                        {"kind": "text", "name": "measurement_interval", "label": "Measurement interval"},
                        {"kind": "text", "name": "location", "label": "Location",
                         "requiredWhen": {"or": [
                             {"truthy": "atm_co2.height"},
                             {"truthy": "atm_co2.drying_method"},
                             {"truthy": "atm_co2.measurement_interval"},
                         ]}},
                        # altitude_m: xs:decimal (signed _ positive is up), with
                        # its unit fixed to "meters" by the schema.
                        {"kind": "text", "name": "height", "label": "Height (m)",
                         "xml_format": "decimal",
                         "requiredWhen": {"or": [
                             {"truthy": "atm_co2.location"},
                             {"truthy": "atm_co2.drying_method"},
                             {"truthy": "atm_co2.measurement_interval"},
                         ]}},
                        {"kind": "text", "name": "drying_method", "label": "Drying method",
                         "requiredWhen": {"or": [
                             {"truthy": "atm_co2.location"},
                             {"truthy": "atm_co2.height"},
                             {"truthy": "atm_co2.measurement_interval"},
                         ]}},
                    ],
                },
            ],
        },

        # === Calculation (card) - calculated variables only =============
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
        quality_card(),

        # === Researchers (card) ==========================================
        researchers_card(),
    ],
}
