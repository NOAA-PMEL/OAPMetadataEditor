"""DIC (Dissolved Inorganic Carbon) variable form descriptor: OCADS v4.9,
xsi:type="DIC".

Field set drawn from Metadata_template_4.9.xlsx (DIC section, rows 173-220),
cross-checked against LQ_Variables.xml's `DIC_measured` block for XML element
names/nesting only (that sample uses the older `DIC_measured` xsi:type name;
the docx/code value is `DIC`). Same overall shape as TA/pH (shared base
variable fields) with the DIC-specific pieces: a sample-storage sub-group
alongside sample-preservation; a fuller analyzing-instrument card
(manufacturer/model/serial/precision/accuracy + calibration_history +
sensor_data_conversion, matching the richer v4.9 analysis block); and a
separate top-level blank-correction card. Named groups keep the v4.9 JSON
nesting; `when` uses absolute dotted paths from the form root. Researcher
identity is entered once in the Investigators tab and referenced here by
object_id (personSelect).
"""

from backend_dash.descriptors.variable_blocks import (
    analysis_card,
    calculation_card,
    quality_card,
    related_variables_field,
    researchers_card,
    sampling_card,
    standard_name_fields,
)

DIC_VARIABLE_DESCRIPTOR = {
    "id": "DIC",
    "title": "Dissolved inorganic carbon (DIC)",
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
                                 "vocabulary": "dic_standard_name", "required": True,
                                 "placeholder": "e.g., Dissolved Inorganic Carbon"}
                            ),
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., DIC, DIC_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "required": True, "placeholder": "e.g., DIC"},
                                ],
                            },
                        },
                        {"kind": "text", "name": "units", "label": "Units",
                         "help": "Units of the variable, e.g., umol/kg.",
                         "placeholder": "e.g., umol/kg"},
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
                         "help": "Whether the variable is measured directly, or calculated from other variables.",
                         "options": [
                             {"value": "measured", "label": "Measured"},
                             {"value": "calculated", "label": "Calculated"},
                         ]},
                    ],
                },
            ],
        },

        # === Sampling & preservation (card) - measured only ============
        sampling_card(),

        # === Analysis & standardization (card) - measured only =========
        analysis_card(),

        # === Blank correction (card) - measured only ====================
        # Unnamed card so this stays top-level (sibling of `analysis`) in the JSON.
        {
            "kind": "group",
            "anchor": "blank",
            "label": "Blank correction",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {
                    "kind": "group",
                    "label": "Blank correction",
                    "children": [
                        {"kind": "text", "name": "blank_correction",
                         "label": "Magnitude of blank correction"},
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
