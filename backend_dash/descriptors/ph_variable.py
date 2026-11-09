"""pH variable form descriptor: OCADS v4.9, xsi:type="pH".

Field set from Metadata_template_4.9.xlsx (pH section, rows 271-324),
cross-checked against LQ_Variables.xml's `pH_measured` block (lines 400-523) for
XML element names and nesting only. That sample uses the older `pH_measured`
xsi:type name; the docx and code value is `pH`.

Same overall shape as DIC and TA (shared base variable fields) plus the
pH-specific pieces: pH scale and two report/measurement temperatures, a
`pH_standards` array and `pH_indicator_dye` sub-group inside calibration, no
units field (pH is dimensionless) and no certified_reference_material (pH has no
CRM in the template). Named groups keep the v4.9 JSON nesting; `when` uses
absolute dotted paths from the form root. Researcher identity is entered once in
the Investigators tab and referenced here by object_id (personSelect).
"""

from backend_dash.descriptors.variable_blocks import (
    calculation_card,
    quality_card,
    related_variables_field,
    researchers_card,
    sampling_card,
    standard_name_fields,
)
from backend_dash.descriptors.vocab import boolean_select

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
                            "children": standard_name_fields(
                                {"kind": "vocab", "name": "term", "label": "Full variable name",
                                 "vocabulary": "ph_standard_name", "required": True,
                                 "placeholder": "e.g., pH"}
                            ),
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
                                     "required": True, "placeholder": "e.g., pH"},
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
                                     "vocabulary": "observation_type", "required": True},
                                ],
                            },
                        },
                        related_variables_field(),
                        {"kind": "select", "name": "discrete_or_continuous", "label": "Discrete or continuous",
                         "vocabulary": "discrete_or_continuous",
                         "requiredWhen": {"truthy": "reporting_method"}},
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
                        # pH_measured requires <ph_report_temperature>; the
                        # calculated branch has no such element at all.
                        {"kind": "text", "name": "ph_report_temperature",
                         "label": "At what temperature was pH reported",
                         "requiredWhen": {"eq": ["reporting_method", "measured"]},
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

        # === Sampling & preservation (card) - measured only ============
        sampling_card(),

        # === Analysis & standardization (card) - measured only =========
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
                                            # calibration_event/date is xs:dateTime.
                                            {"kind": "text", "name": "date", "label": "Date and time",
                                             "xml_format": "dateTime",
                                             "placeholder": "YYYY-MM-DDThh:mm:ss"},
                                            {"kind": "select", "name": "location", "label": "Location",
                                             "vocabulary": "calibration_location"},
                                        ],
                                    },
                                },
                                {
                                    "kind": "array",
                                    # Display copy only: `pH_standards` and its
                                    # `value` child are the canonical store keys,
                                    # the repeated-row shape and the XML elements,
                                    # and none of them change with these labels.
                                    "name": "pH_standards",
                                    "label": "pH calibration standards",
                                    "help": "Add the certified pH value for each calibration "
                                            "standard, for example 4.0, 7.0, or 10.0.",
                                    "itemLabel": "standard",
                                    "addLabel": "Add pH standard",
                                    "item": {
                                        "kind": "group",
                                        "children": [
                                            # <standard><value> is xs:decimal.
                                            {"kind": "text", "name": "value", "label": "pH value",
                                             "xml_format": "decimal", "required": True},
                                        ],
                                    },
                                },
                                # calibration_temperature is degrees_c: the XSD
                                # pins its unit to "degrees C", so the unit is
                                # shown rather than typed.
                                {"kind": "value_unit", "name": "temperature_calibration",
                                 "label": "Temperature of calibration",
                                 "unit_mode": "fixed", "fixed_unit": "degrees C"},
                                {"kind": "text", "name": "calibration_certificate_info",
                                 "label": "Calibration certificate info"},
                                {
                                    "kind": "group",
                                    "name": "pH_indicator_dye",
                                    "label": "pH indicator dye",
                                    # `indicator_dye_information` is not optional
                                    # in a pH_calibration, and a pH_measured
                                    # variable's <analysis> _ and so its
                                    # instrument's <calibration> _ is required in
                                    # turn (variables.xsd, instrumentation.xsd,
                                    # calibration.xsd). So dye type, manufacturer
                                    # and purified are required for the whole
                                    # measured branch, not merely once one of
                                    # them is filled in;
                                    # correction_for_unpurified_dye stays optional.
                                    # The card's own `when` already hides all of
                                    # this for a calculated pH.
                                    "children": [
                                        {"kind": "text", "name": "type", "label": "Type of pH dye",
                                         "requiredWhen": {"eq": ["reporting_method", "measured"]}},
                                        {"kind": "text", "name": "manufacturer",
                                         "label": "Manufacture of pH dye",
                                         "requiredWhen": {"eq": ["reporting_method", "measured"]}},
                                        # <purified> is an xs:boolean: the import
                                        # holds True/False, the three-state select
                                        # renders/captures it through bool_text.
                                        boolean_select("purified", "Purified?",
                                         requiredWhen={"eq": ["reporting_method", "measured"]}),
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

        # === Calculation (card) - calculated variables only ============
        calculation_card(),

        # === Uncertainty & QC (card) ===================================
        quality_card(),

        # === Researchers (card) =========================================
        researchers_card(),
    ],
}
