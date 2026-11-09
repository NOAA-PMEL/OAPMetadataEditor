"""Card definitions shared verbatim by several v4.9 variable descriptors.

Five top-level cards were byte-identical across the variable descriptor modules,
so each is authored once here as a zero-argument builder. Every builder returns a
COMPLETE, ordinary card dictionary (the same shape `shared/form_engine.py`
already renders): nothing here introduces a new descriptor syntax, and no
consumer of a descriptor needs to know a card came from this module.

Each call constructs fresh dicts and lists all the way down, so the eight
descriptors keep independent, mutable trees exactly as they did when every card
was written out inline. Nothing is cached and no template is shared.

Which descriptor uses which builder:

    generic_identity_card() - std_observed / basic_calculated / co2_calculated
    researchers_card()      - all eight types
    quality_card()          - all eight types
    sampling_card()         - std_observed / DIC / TA / pH
    calculation_card()      - std_observed / DIC / TA / pH / both calculated types
    analysis_card()         - std_observed / DIC / TA

The types left out of a row keep their own type-specific card in place (pH and
both CO2 types have their own Analysis card, the CO2 types their own
sampling/measurement card, and continuous CO2 its own Calculation card).

No `dash` import and no import of the concrete descriptor modules or
`variable_types.py`: those import THIS module, never the other way round.
"""

from backend_dash.descriptors.vocab import boolean_select


def standard_name_fields(term_field: dict) -> list:
    """The children of a `<standard_name>` group: the type's own term control,
    then the rest of the vocabulary item.

    `<standard_name>` is a `vocabulary_item_reference` (common_types.xsd): an
    optional `<uri>`, `<term>` and `<description>`, all belonging to ONE
    vocabulary item. The editor used to render only the term, so a source
    record's URI and description were read and written by nobody; these two
    controls are what keeps them with the term they describe.

    `term_field` is passed through as a fresh copy, so each type keeps its own
    vocabulary, label, requiredness, help and placeholder exactly as it declared
    them. Every call returns fresh dicts; nothing is cached or shared.
    """
    return [
        dict(term_field),
        {"kind": "text", "name": "uri", "label": "Vocabulary URI",
         "help": "URI of the vocabulary entry this full name comes from, if the "
                 "source record supplies one.",
         "placeholder": "e.g., https://vocab.nerc.ac.uk/collection/P07/current/..."},
        {"kind": "textarea", "name": "description", "label": "Vocabulary description",
         "help": "Description of the vocabulary entry, as supplied by the source."},
    ]


def related_variables_field() -> dict:
    """The "Related variables" repeatable field.

    `<related_variables>` is the first member of `common_var_additional_fields`
    (variable_fields.xsd), so every registered variable type can carry it, and it
    is written immediately before `<observation_type>`.

    Each row is a `described_item`: a descriptive `name` ATTRIBUTE and an optional
    `<description>`. The name is deliberately NOT a reference _ it is not an
    xs:IDREF, it is never remapped with investigator/variable object ids, and it
    does not have to match a variable defined in this document.
    """
    return {
        "kind": "array",
        "name": "related_variables",
        "label": "Related variables",
        "help": "Other variables in the dataset this one relates to, by the name "
                "they use in the data files.",
        "itemLabel": "related variable",
        "addLabel": "Add related variable",
        "item": {
            "kind": "group",
            "children": [
                {"kind": "text", "name": "name", "label": "Related variable name",
                 "required": True, "placeholder": "e.g., DELHER"},
                {"kind": "text", "name": "description", "label": "Relationship description"},
            ],
        },
    }


def generic_identity_card(
    *,
    units_required: bool = True,
    calculated_only: bool = False,
) -> dict:
    """The generic "Identity & units" card (anchor `identity`) shared by the
    two schema-generic variable types.

    With defaults this is byte-for-byte the Observed property
    (`std_observed_variable`) card: units required, sampling mode required only
    once a reporting method is chosen, and a trailing "Measured or calculated"
    selector that drives the measured/calculated branch cards.

    `calculated_only=True` builds the card for `basic_calculated_variable`,
    which the schema defines as calculated-only (`basic_calculated_observation_base`):
    there is no branch selector, so "Discrete or continuous" is required
    outright, and units are optional because a calculated identifier (a profile
    id, a deployment name) can legitimately be unitless. The `reporting_method`
    value for that type is supplied by its registry default, never by a control.

    Every call returns a fresh tree; nothing here is cached or shared.
    """
    sampling_requiredness = (
        {"required": True}
        if calculated_only
        else {"requiredWhen": {"truthy": "reporting_method"}}
    )

    identity_children = [
        {
            "kind": "group",
            "name": "standard_name",
            "label": "Variable full name",
            "help": "Controlled-vocabulary full name of the variable.",
            "children": standard_name_fields(
                {"kind": "vocab", "name": "term", "label": "Full variable name",
                 "vocabulary": "std_standard_name", "required": True,
                 "placeholder": "e.g., Temperature"}
            ),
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
         "placeholder": "e.g., oC", "required": units_required},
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
        {"kind": "select", "name": "discrete_or_continuous",
         "label": "Discrete or continuous", "vocabulary": "discrete_or_continuous",
         **sampling_requiredness},
    ]

    if not calculated_only:
        identity_children.append(
            {"kind": "select", "name": "reporting_method", "label": "Measured or calculated",
             "help": "Whether the variable is measured directly, or calculated from other variables.",
             "options": [
                 {"value": "measured", "label": "Measured"},
                 {"value": "calculated", "label": "Calculated"},
             ]},
        )

    return {
        "kind": "group",
        "anchor": "identity",
        "label": "Identity & units",
        "hideRequiredBadge": True,
        "children": [
            {
                "kind": "group",
                "label": "Variable identity",
                "children": identity_children,
            },
        ],
    }


def sampling_card() -> dict:
    """The "Sampling & preservation" card (anchor `measurement`), shown for
    measured variables only."""
    return {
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
                        # sample_preservation is optional, but a populated one
                        # requires <preservative> and <correction_description>;
                        # <volume> is free text in this schema and stays optional.
                        "children": [
                            {"kind": "text", "name": "preservative",
                             "label": "How were the samples preserved (e.g., Mercury Chloride)",
                             "requiredWhen": {"or": [
                                 {"truthy": "measured.sampling.sample_preservation.volume"},
                                 {"truthy": "measured.sampling.sample_preservation.correction_description"},
                             ]}},
                            {"kind": "text", "name": "volume",
                             "label": "Preservative volume/concentration"},
                            {"kind": "text", "name": "correction_description",
                             "label": "Preservative correction description",
                             "requiredWhen": {"or": [
                                 {"truthy": "measured.sampling.sample_preservation.preservative"},
                                 {"truthy": "measured.sampling.sample_preservation.volume"},
                             ]}},
                        ],
                    },
                    {
                        "kind": "group",
                        "name": "sample_storage",
                        "label": "Sample storage",
                        # sample_storage is optional; once it holds anything, its
                        # <method_description> is required. The two volumes are
                        # free-text strings here, never decimals.
                        "children": [
                            {"kind": "text", "name": "method_description",
                             "label": "Storage method description",
                             "requiredWhen": {"or": [
                                 {"truthy": "measured.sampling.sample_storage.container_volume"},
                                 {"truthy": "measured.sampling.sample_storage.headspace_volume"},
                             ]}},
                            {"kind": "text", "name": "container_volume",
                             "label": "Container volume"},
                            {"kind": "text", "name": "headspace_volume",
                             "label": "Headspace volume"},
                        ],
                    },
                ],
            },
        ],
    }


def analysis_card() -> dict:
    """The "Analysis & standardization" card (anchor `analysis`), shown for
    measured variables only.

    The `requiredWhen` inside `sensor_data_conversion` uses an absolute dotted
    path from the form root, which resolves because every descriptor placing this
    card keeps its `analysis` name and top-level position.
    """
    return {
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
                                        # calibration_event/date is xs:dateTime,
                                        # not xs:date, so a bare day is not enough.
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
                            {
                                "kind": "group",
                                "name": "certified_reference_material",
                                "label": "Certified reference material (CRM)",
                                # crm_info is optional, but a populated one
                                # requires <manufacturer>; <batch_number> stays
                                # optional.
                                "children": [
                                    {"kind": "text", "name": "manufacturer", "label": "CRM manufacturer",
                                     "requiredWhen": {"truthy":
                                         "analysis.analyzing_instrument.calibration"
                                         ".certified_reference_material.batch_number"}},
                                    {"kind": "text", "name": "batch_number", "label": "Batch number"},
                                ],
                            },
                            boolean_select("reported_values_adjusted_to_crm",
                                           "Reported values adjusted to CRM?"),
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
    }


def calculation_card(*, conditional: bool = True) -> dict:
    """The "Calculation" card (anchor `calculation`).

    By default the card (and its rail step) is shown only while the type's
    "Measured or calculated" selector reads `calculated`. A calculated-only
    type has no such selector, so it passes `conditional=False` to drop the
    `when` entry at construction time and keep the card always visible; the
    field paths under `calculated.` are identical either way.
    """
    card = {
        "kind": "group",
        "name": "calculated",
        "anchor": "calculation",
        "label": "Calculation",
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
    }

    if conditional:
        card["when"] = {"eq": ["reporting_method", "calculated"]}

    return card


def quality_card() -> dict:
    """The "Uncertainty & QC" card (anchor `quality`), always visible."""
    return {
        "kind": "group",
        "anchor": "quality",
        "label": "Uncertainty & QC",
        "children": [
            {
                "kind": "group",
                "name": "overall_uncertainty",
                "label": "Overall uncertainty",
                "children": [
                    {"kind": "value_unit", "name": "value", "label": "Uncertainty", "unit_mode": "editable"},
                    {"kind": "text", "name": "uncertainty_description",
                     "label": "How was the uncertainty defined"},
                ],
            },
            {"kind": "vocab", "name": "appropriate_use_quality", "label": "Weather or climate quality",
             "vocabulary": "appropriate_use_quality"},
            {
                "kind": "group",
                "label": "Quality control",
                # Root-level leaves (the group is unnamed): plain xs:string
                # elements of common_var_additional_fields. A missing-value
                # indicator of "0" is a real answer; the QC flag variable names
                # a data-file column, not a metadata record.
                "children": [
                    {"kind": "text", "name": "missing_value_indicator",
                     "label": "Missing-value indicator",
                     "help": "The value used in the data files to mark a missing value, e.g., -999."},
                    {"kind": "text", "name": "qc_flag_variable",
                     "label": "QC flag variable",
                     "help": "The data-file variable holding this variable's QC flags, e.g., T_flag."},
                    {"kind": "textarea", "name": "qc_steps_taken",
                     "label": "QC steps taken"},
                ],
            },
            {"kind": "textarea", "name": "additional_information",
             "label": "Other detailed information"},
        ],
    }


def researchers_card() -> dict:
    """The "Researchers" card (anchor `researchers`), always visible.

    Both slots reference a person by object_id; identity itself is entered once
    in the Investigators tab (personSelect).
    """
    return {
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
    }
