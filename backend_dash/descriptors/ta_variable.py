"""TA (Total Alkalinity) variable form descriptor: OCADS v4.9, xsi:type="TALK".

Field set drawn from Metadata_template_4.9.xlsx (Total Alkalinity section, rows
221-270), cross-checked against LQ_Variables.xml's `TA_measured` block for XML
element names/nesting only (that sample uses the older `TA_measured` xsi:type
name; the docx/code value is `TALK`). Same overall shape as DIC/pH (shared base
variable fields) with the TA-specific pieces: a fuller analyzing-instrument card
(manufacturer/model/serial/precision/accuracy + calibration_history +
sensor_data_conversion, matching the richer v4.9 analysis block, identical to
DIC's); and a separate top-level titration card (cell_type / curve_fitting /
blank_correction) in place of DIC's standalone blank-correction card, because
TA's titration cell type and curve-fitting method belong alongside its blank
correction rather than on their own. Named groups keep the v4.9 JSON nesting;
`when` uses absolute dotted paths from the form root. Researcher identity is
entered once in the Investigators tab and referenced here by object_id
(personSelect).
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

TA_VARIABLE_DESCRIPTOR = {
    "id": "TALK",
    "title": "Total alkalinity (TA)",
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
                                 "vocabulary": "ta_standard_name", "required": True,
                                 "placeholder": "e.g., Total Alkalinity"}
                            ),
                        },
                        {
                            "kind": "array",
                            "name": "dataset_variable_names",
                            "label": "Variable abbreviation(s) in data files",
                            "help": "Column header name(s) of the variable in the data files, e.g., TALK, TALK_flag.",
                            "itemLabel": "name",
                            "addLabel": "Add variable name",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "term", "label": "Column header",
                                     "required": True, "placeholder": "e.g., TALK"},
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

        # === Titration details (card) - measured only ===================
        # Unnamed card so this stays top-level (sibling of `analysis`) in the JSON.
        {
            "kind": "group",
            "anchor": "titration",
            "label": "Titration details",
            "when": {"eq": ["reporting_method", "measured"]},
            "children": [
                {
                    "kind": "group",
                    "label": "Titration method",
                    "children": [
                        # TA_measured adds <cell_type> and <curve_fitting> as
                        # REQUIRED elements after the DIC-measured content; the
                        # card's own `when` already keeps them out of the
                        # calculated branch, which has neither.
                        {"kind": "select", "name": "cell_type", "label": "Cell type (open or closed)",
                         "required": True,
                         "help": "Whether the titration cell is open or closed.",
                         "options": [
                             {"value": "open", "label": "Open"},
                             {"value": "closed", "label": "Closed"},
                         ]},
                        {"kind": "text", "name": "curve_fitting", "label": "Curve fitting method",
                         "required": True,
                         "help": "Curve fitting method used to determine the alkalinity."},
                        {"kind": "text", "name": "blank_correction", "label": "Magnitude of blank correction",
                         "help": "Please specify whether the reported variables were corrected for "
                                 "blank, and if so, how they were corrected."},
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
