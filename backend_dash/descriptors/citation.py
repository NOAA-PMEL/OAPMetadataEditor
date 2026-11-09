"""Dataset Information tab descriptor: OCADS v4.9 dataset-level documentation.

Covers title and abstract, dataset identifiers (EXPOCODE, cruise and experiment
ids, all repeatable), Time and Location (data_coverage: temporal, spatial and
depth extents, sections and geographic names), Platforms, the repeatable
funding_source, the controlled-vocabulary data_license, and references and
keywords.

`gridded_product` is NOT here. It is one of the root-level mutually exclusive
specialized dataset sections, so it lives in descriptors/special_sections.py and
its values are owned by the Special Sections store. The ordinary `dataset_type`
field below keeps its "Gridded product" option and is independent of that
selector.

Cited authors are deliberately NOT here: a person is entered once in the
Investigators tab and given the cited-author role there.

Element `name` values and nesting come from
`designref/OCADS_XML_Schema__V2_0_.docx`; labels, help text and controlled
vocabularies from `designref/Metadata_template_4_9.xlsx`. Do not alter the `name`
strings.

Submission information is NOT here. The archive owns the official events, dates
and versions: an imported root `<initial_submission>` / `<revision>`, like
imported `<archival_info>`, is immutable source information preserved by
`shared/provenance.py`, and the editor authors none of it. The Data Submitter role
in Investigators is retained as local submission-workflow information only.

Each top-level anchored group is one content card plus one left-navbar step.
Rendered via shared.form_engine.render_editor_body(..., ns="citation") so its ids
don't collide with the other descriptor-driven tabs.
"""

from backend_dash.domain import organization_fields
from backend_dash.domain import reference_fields


def _organization_reference_fields(prefix: str, label: str, help_text: str) -> list:
    """The controls for ONE dataset-level organization relationship, built fresh
    per call so the two prefixes never share a dict.

    A branch select decides whether the relationship exists at all (the same
    descriptor-driven visibility every other `when` uses), and the group under it
    holds the organization's own definition (name, `typed_pid` identifier and its
    type, description) plus THIS reference's optional role/comment. The field names
    are `shared/organization_fields.py`'s, the same vocabulary an investigator's
    affiliation row uses, so one planner defines each organization once however it
    is referenced.

    "Not specified" is an explicit omission: the relationship is not written and
    its fields stay exactly as they are, ready to be selected again.
    """
    return [
        {
            "kind": "select",
            "name": organization_fields.mode_path(prefix),
            "label": label,
            "branch": True,
            "options": organization_fields.MODE_OPTIONS,
            "placeholder": "Not specified",
            "help": help_text,
        },
        {
            "kind": "group",
            "name": prefix,
            "when": {
                "eq": [
                    organization_fields.mode_path(prefix),
                    organization_fields.MODE_ORGANIZATION,
                ]
            },
            "children": [
                {"kind": "text", "name": organization_fields.NAME,
                 "label": "Organization name",
                 "placeholder": "e.g. NOAA National Centers for Environmental Information"},
                {"kind": "text", "name": organization_fields.IDENTIFIER_TYPE,
                 "label": "Identifier type", "placeholder": "e.g. ROR",
                 "help": "The identifier's own scheme, kept as written; only an "
                         "identifier typed ROR is treated as one."},
                {"kind": "text", "name": organization_fields.IDENTIFIER_VALUE,
                 "label": "Organization identifier",
                 "placeholder": "https://ror.org/04r0wrp59"},
                {"kind": "textarea", "name": organization_fields.DESCRIPTION,
                 "label": "Organization description",
                 "help": "About the organization itself; exported with its definition."},
                {"kind": "text", "name": organization_fields.ROLE,
                 "label": "Reference role description",
                 "help": "About this relationship, not the organization."},
                {"kind": "textarea", "name": organization_fields.COMMENT,
                 "label": "Reference comment"},
            ],
        },
    ]


CITATION_DESCRIPTOR = {
    "id": "citation",
    "title": "Dataset Information",
    "fields": [
        # === Title & abstract (card) ===================================
        {
            "kind": "group",
            "anchor": "title",
            "label": "Title & abstract",
            "hideRequiredBadge": True,
            "children": [
                {
                    "kind": "group",
                    "label": "Dataset description",
                    "children": [
                        {"kind": "text", "name": "dataset_title", "label": "Dataset title",
                         "required": True, "fullWidth": True,
                         "placeholder": "e.g., Dissolved inorganic carbon and pH from the WCOA2011 cruise"},
                        {"kind": "textarea", "name": "dataset_description", "label": "Abstract",
                         "required": True,
                         "help": "A summary of the dataset: what was measured, where, when and how."},
                        {"kind": "textarea", "name": "dataset_purpose", "label": "Purpose",
                         "help": "The research purpose or goals of the expedition."},
                    ],
                },
                {
                    "kind": "group",
                    "label": "Dataset classification",
                    "children": [
                        {"kind": "select", "name": "dataset_type", "label": "Data product type",
                         "required": True, "vocabulary": "dataset_type"},
                        {"kind": "select", "name": "dataset_data_type", "label": "Dataset data type",
                         "required": True, "vocabulary": "dataset_data_type"},
                        # <dataset_observation_types><observation_type>: how the
                        # DATASET as a whole was observed. Free text on purpose _
                        # the schema type is a union that ends in xs:string, and
                        # supplied values such as the lowercase "profile" must
                        # survive a round trip unchanged. It is independent of
                        # each variable's own observation type and is never
                        # derived from them.
                        {
                            "kind": "array",
                            "name": "dataset_observation_types",
                            "label": "Dataset observation type(s)",
                            "help": "How the dataset was observed, e.g. profile, "
                                    "timeseries, trajectory, laboratory experiment.",
                            "itemLabel": "observation type",
                            "addLabel": "Add observation type",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "observation_type",
                                 "label": "Observation type",
                                 "placeholder": "e.g., profile"}]},
                        },
                        {"kind": "select", "name": "mcdr", "label": "mCDR study",
                         "required": True, "vocabulary": "mcdr",
                         "help": "Whether this dataset is part of a marine carbon dioxide "
                                 "removal (mCDR) study."},
                    ],
                },
            ],
        },

        # === Dataset identifiers (card) ================================
        {
            "kind": "group",
            "anchor": "identifiers",
            "label": "Dataset identifiers",
            "children": [
                {
                    "kind": "group",
                    "label": "Identifiers",
                    "children": [
                        {
                            "kind": "array",
                            "name": "expocodes",
                            "label": "EXPOCODE(s)",
                            "help": "4-digit ICES platform code + start date (YYYYMMDD).",
                            "itemLabel": "expocode",
                            "addLabel": "Add EXPOCODE",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "expocode", "label": "EXPOCODE",
                                 "placeholder": "e.g., 33RO20150525"}]},
                        },
                        {
                            "kind": "array",
                            "name": "cruise_ids",
                            "label": "Cruise ID(s)",
                            "itemLabel": "cruise",
                            "addLabel": "Add cruise ID",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "cruise_id", "label": "Cruise ID"}]},
                        },
                        {
                            "kind": "array",
                            "name": "experiment_ids",
                            "label": "Experiment ID(s)",
                            "itemLabel": "experiment",
                            "addLabel": "Add experiment ID",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "experiment_id", "label": "Experiment ID"}]},
                        },
                        # The two SINGLE root-level context identifiers
                        # (dataset_base_fields). Deliberately separate from the
                        # repeatable Experiment ID(s) above: one names the study
                        # this record belongs to, the other is the collection's
                        # own list, and neither is derived from the other, from a
                        # research-project title, or from a funding identifier.
                        {"kind": "text", "name": "project_id", "label": "Project ID",
                         "help": "The single project identifier recorded for this dataset.",
                         "placeholder": "e.g., PROJECT-123"},
                        {"kind": "text", "name": "experiment_id", "label": "Experiment ID",
                         "help": "The single experiment identifier recorded for this dataset, "
                                 "separate from the Experiment ID(s) list above.",
                         "placeholder": "e.g., EXPERIMENT-456"},
                        {"kind": "text", "name": "doi", "label": "DOI",
                         "placeholder": "http://doi.org/..."},
                    ],
                },
            ],
        },

        # === Time and Location (card) ==================================
        {
            "kind": "group",
            "anchor": "time_location",
            "label": "Time and Location",
            "hideRequiredBadge": True,
            "children": [
                {
                    "kind": "group",
                    "name": "data_coverage",
                    "label": "Temporal, spatial & depth coverage",
                    "children": [
                        {
                            "kind": "group",
                            "name": "temporal_extents",
                            "label": "Temporal extent",
                            "children": [
                                {"kind": "text", "name": "start_date", "label": "Start date",
                                 "required": True, "placeholder": "YYYY-MM-DD",
                                 "help": "Date the first sample was collected."},
                                {"kind": "text", "name": "end_date", "label": "End date",
                                 "required": True, "placeholder": "YYYY-MM-DD",
                                 "help": "Date the last sample was collected."},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "geospatial_extents",
                            "children": [
                                {
                                    "kind": "group",
                                    "name": "bounds",
                                    "label": "Bounding box",
                                    "children": [
                                        # longitude_180 and latitude carry the
                                        # XSD's own bounds; a coordinate is
                                        # signed, never forced positive.
                                        {"kind": "number", "name": "western_bound", "label": "Westernmost longitude",
                                         "required": True, "min": -180, "max": 180,
                                         "help": "Decimal degrees; negative for western hemisphere."},
                                        {"kind": "number", "name": "eastern_bound", "label": "Easternmost longitude",
                                         "required": True, "min": -180, "max": 180,
                                         "help": "Decimal degrees; negative for western hemisphere."},
                                        {"kind": "number", "name": "northern_bound", "label": "Northernmost latitude",
                                         "required": True, "min": -90, "max": 90,
                                         "help": "Decimal degrees; negative for southern hemisphere."},
                                        {"kind": "number", "name": "southern_bound", "label": "Southernmost latitude",
                                         "required": True, "min": -90, "max": 90,
                                         "help": "Decimal degrees; negative for southern hemisphere."},
                                    ],
                                },
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "depth_extents",
                            "label": "Depth",
                            "children": [
                                # depth_m is a NON-NEGATIVE decimal in meters
                                # (positive values down).
                                {"kind": "number", "name": "min_depth", "label": "Minimum depth (m)",
                                 "required": True, "min": 0,
                                 "help": "Minimum sampling depth across stations, in meters."},
                                {"kind": "number", "name": "max_depth", "label": "Maximum depth (m)",
                                 "required": True, "min": 0,
                                 "help": "Maximum sampling depth across stations, in meters."},
                            ],
                        },
                    ],
                },
                {
                    "kind": "group",
                    "label": "Sections & geographic names",
                    "children": [
                        {
                            "kind": "array",
                            "name": "sections",
                            "label": "Sections",
                            "help": "Predetermined transects the vessel followed, e.g. P16N.",
                            "itemLabel": "section",
                            "addLabel": "Add section",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "section", "label": "Section",
                                 "placeholder": "e.g., P16N"}]},
                        },
                        {
                            "kind": "array",
                            "name": "geographic_names",
                            "label": "Geographic names",
                            "help": "Named seas or regions covered, e.g. Gulf of Mexico, Baltic Sea.",
                            "itemLabel": "geographic name",
                            "addLabel": "Add geographic name",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "term", "label": "Name",
                                 "placeholder": "e.g., Gulf of Mexico"},
                                {"kind": "text", "name": "uri", "label": "Vocabulary URI",
                                 "placeholder": "https://vocab.nerc.ac.uk/collection/C16/current/..."},
                                {"kind": "text", "name": "description", "label": "Description"},
                            ]},
                        },
                    ],
                },
            ],
        },

        # === Platforms (card) ===========================================
        {
            "kind": "group",
            "anchor": "platforms",
            "label": "Platforms",
            "children": [
                {
                    "kind": "group",
                    "label": "Platforms",
                    "children": [
                        {
                            # The <platforms> choice's type-only arm: a bare
                            # <platform_type> with no name/identifier. Kept as
                            # its own simple list beside the full platform
                            # entries, never merged into one.
                            "kind": "array",
                            "name": "platform_types",
                            "label": "Platform types",
                            "help": "A platform type on its own, when no specific platform is described.",
                            "itemLabel": "platform type",
                            "addLabel": "Add platform type",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "term", "label": "Platform type",
                                 "placeholder": "e.g., Research Vessel"}]},
                        },
                        {
                            "kind": "array",
                            "name": "platforms",
                            "label": "Platform info",
                            "help": "One entry per platform: ship, mooring, saildrone, etc.",
                            "itemLabel": "platform",
                            "addLabel": "Add platform",
                            # A `platform` row requires name, identifier and
                            # type; owner and country stay optional. (The
                            # separate `platform_type` arm of the schema's choice
                            # is the `platform_types` list above.)
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "name", "label": "Platform name",
                                 "required": True,
                                 "placeholder": "e.g., RV Ronald Brown, Saildrone#0132"},
                                {"kind": "text", "name": "identifier", "label": "Platform ID",
                                 "required": True,
                                 "help": "ICES platform code, e.g. 33RO."},
                                # <identifier type="…">: the scheme the id belongs
                                # to (typed_identifier), distinct from the
                                # platform's own <type> below. Free text; no
                                # scheme is assumed when it is left blank.
                                {"kind": "text", "name": "identifier_type",
                                 "label": "Platform ID scheme",
                                 "help": "The scheme used for this platform identifier, e.g. ICES.",
                                 "placeholder": "e.g., ICES"},
                                {"kind": "text", "name": "type", "label": "Platform type",
                                 "required": True,
                                 "placeholder": "e.g., Ship, Mooring, Autonomous surface vehicle"},
                                {"kind": "text", "name": "owner", "label": "Platform owner",
                                 "help": "Institution that owns the platform."},
                                {"kind": "group", "name": "country", "label": "Platform country", "children": [
                                    {"kind": "text", "name": "term", "label": "Country",
                                     "placeholder": "e.g., United States"}]},
                            ]},
                        },
                    ],
                },
            ],
        },

        # === Funding (card) ============================================
        {
            "kind": "group",
            "anchor": "funding",
            "label": "Funding",
            "children": [
                {
                    "kind": "array",
                    "name": "funding_source",
                    "label": "Funding sources",
                    "help": "Add one entry per funder / award. You may enter more than one.",
                    "itemLabel": "funding source",
                    "addLabel": "Add funding source",
                    "item": {
                        "kind": "group",
                        "children": [
                            {
                                "kind": "group",
                                "name": "funding_agency",
                                "label": "Funder",
                                "children": [
                                    # funding_agency and its <name> are required
                                    # inside a funding_source.
                                    {"kind": "text", "name": "name", "label": "Funder name",
                                     "required": True,
                                     "placeholder": "e.g., NOAA Ocean Acidification Program"},
                                    {"kind": "text", "name": "uri", "label": "Funder ID (ROR / DOI URI)",
                                     "placeholder": "e.g., https://ror.org/02bfn4816"},
                                    {
                                        "kind": "group",
                                        "name": "country",
                                        "label": "Funder country",
                                        "children": [
                                            {"kind": "text", "name": "term", "label": "Country"},
                                        ],
                                    },
                                ],
                            },
                            {"kind": "text", "name": "project_title", "label": "Project title"},
                            {"kind": "text", "name": "project_identifier",
                             "label": "Project ID / grant number"},
                            {
                                "kind": "group",
                                "name": "project_duration",
                                "label": "Project duration",
                                "children": [
                                    {"kind": "text", "name": "start_date", "label": "Project start date",
                                     "placeholder": "YYYY-MM-DD"},
                                    {"kind": "text", "name": "end_date", "label": "Project end date",
                                     "placeholder": "YYYY-MM-DD"},
                                ],
                            },
                        ],
                    },
                },
                {
                    "kind": "array",
                    "name": "research_projects",
                    "label": "Research projects",
                    "itemLabel": "project",
                    "addLabel": "Add research project",
                    # research_project requires <title>.
                    "item": {"kind": "group", "children": [
                        {"kind": "text", "name": "title", "label": "Project title",
                         "required": True},
                        {"kind": "textarea", "name": "description",
                         "label": "Project description"},
                        {"kind": "text", "name": "url", "label": "Project URL",
                         "placeholder": "https://"}]},
                },
            ],
        },

        # === Provider & dataset contact (card) =========================
        # The root <data_provider> and the ORGANIZATION arm of <dataset_contact>.
        # The person arm is an investigator with the Point of Contact role in
        # Investigators (with that person's own annotation fields): the schema
        # allows one contact, so naming both is reported and blocks the export.
        {
            "kind": "group",
            "anchor": "provider",
            "label": "Provider & dataset contact",
            "children": [
                {
                    "kind": "group",
                    "label": "Data provider",
                    "help": "The organization credited with providing the dataset.",
                    "children": _organization_reference_fields(
                        organization_fields.DATA_PROVIDER,
                        "Data provider",
                        "Whether the record credits a providing organization.",
                    ),
                },
                {
                    "kind": "group",
                    "label": "Dataset contact organization",
                    "help": "Use this only when the contact is an organization rather "
                            "than a person. A person contact is an investigator with "
                            "the Point of Contact role in Investigators; a record can "
                            "carry one contact, not both.",
                    "children": _organization_reference_fields(
                        organization_fields.ORGANIZATION_CONTACT,
                        "Dataset contact organization",
                        "Whether the dataset contact is an organization.",
                    ),
                },
            ],
        },

        # === License & use (card) ======================================
        {
            "kind": "group",
            "anchor": "license",
            "label": "License & use",
            "children": [
                {
                    "kind": "group",
                    "label": "Data license",
                    "children": [
                        {"kind": "select", "name": "data_license", "label": "Data license",
                         "help": "NOAA intramural PIs must use CC0-1.0; others may use CC0-1.0 or CC-BY-4.0.",
                         "options": [
                             {"value": "CC0-1.0", "label": "CC0-1.0 (public domain)"},
                             {"value": "CC-BY-4.0", "label": "CC-BY-4.0 (attribution)"},
                         ]},
                        {"kind": "checkbox", "name": "noaa_internal",
                         "label": "Internal NOAA source dataset (implies CC0-1.0)"},
                        {"kind": "textarea", "name": "fair_use_request", "label": "Fair data use request",
                         "help": "Any request for fair / proper attribution when the data are reused."},
                    ],
                },
                {
                    "kind": "group",
                    "label": "Data conventions",
                    "children": [
                        {
                            "kind": "group",
                            "name": "default_qc_flagging_scheme",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Default QC flagging scheme"},
                            ],
                        },
                        {"kind": "text", "name": "default_missing_value_indicator",
                         "label": "Default missing value indicator"},
                    ],
                },
            ],
        },

        # === References & keywords (card) ==============================
        {
            "kind": "group",
            "anchor": "references",
            "label": "References & keywords",
            "children": [
                {
                    "kind": "group",
                    "label": "References & discovery",
                    "children": [
                        # <publication> is reference_or_description: EITHER one
                        # free-text <description> OR a <reference> holding up to
                        # four ordered components. The format select is the branch
                        # control (shared/reference_fields.py owns the component
                        # kinds, the resolver and the XSD's limit); an unset format
                        # reads as the structured arm, which is what this field
                        # rendered before the select existed. Switching format or
                        # component type hides the other arm's fields but never
                        # clears them - re-selecting that format brings them back -
                        # and content left in both arms is reported at export
                        # rather than quietly dropped.
                        {
                            "kind": "array",
                            "name": "publications",
                            "label": "References / publications",
                            "help": "Publications that describe or use this dataset.",
                            "itemLabel": "publication",
                            "addLabel": "Add reference",
                            "item": {"kind": "group", "children": [
                                {"kind": "select", "name": reference_fields.KIND,
                                 "label": "Publication format",
                                 "branch": True,
                                 "options": reference_fields.KIND_OPTIONS,
                                 "placeholder": "Structured reference",
                                 "help": "A free-text description, or a structured "
                                         "reference built from DOI, link, citation "
                                         "and named-reference components."},
                                {"kind": "textarea", "name": reference_fields.DESCRIPTION,
                                 "label": "Text description",
                                 "when": {"eq": [f"./{reference_fields.KIND}",
                                                 reference_fields.KIND_DESCRIPTION]}},
                                {
                                    "kind": "group",
                                    "name": reference_fields.REFERENCE,
                                    "when": {"ne": [f"./{reference_fields.KIND}",
                                                    reference_fields.KIND_DESCRIPTION]},
                                    "children": [
                                        {
                                            "kind": "array",
                                            "name": reference_fields.PARTS,
                                            "label": "Reference components",
                                            "help": "Up to four, written in this order. "
                                                    "A named reference (name plus optional "
                                                    "description) counts as one.",
                                            "itemLabel": "component",
                                            "addLabel": "Add component",
                                            "item": {"kind": "group", "children": [
                                                {"kind": "select",
                                                 "name": reference_fields.PART_KIND,
                                                 "label": "Component type",
                                                 "branch": True,
                                                 "options": reference_fields.PART_KIND_OPTIONS,
                                                 "placeholder": "Select a type"},
                                                {"kind": "textarea",
                                                 "name": reference_fields.VALUE,
                                                 "label": "DOI, link or citation",
                                                 "when": {"in": [
                                                     f"./{reference_fields.PART_KIND}",
                                                     list(reference_fields.VALUE_PART_KINDS)]}},
                                                {"kind": "text",
                                                 "name": reference_fields.NAME,
                                                 "label": "Reference name",
                                                 "when": {"eq": [
                                                     f"./{reference_fields.PART_KIND}",
                                                     reference_fields.PART_NAMED]}},
                                                {"kind": "textarea",
                                                 "name": reference_fields.DESCRIPTION,
                                                 "label": "Reference description",
                                                 "when": {"eq": [
                                                     f"./{reference_fields.PART_KIND}",
                                                     reference_fields.PART_NAMED]}},
                                            ]},
                                        },
                                    ],
                                },
                            ]},
                        },
                        {
                            "kind": "array",
                            "name": "related_datasets",
                            "label": "Related datasets (cross-link)",
                            "help": "Datasets that should be cross-linked to this one.",
                            "itemLabel": "dataset",
                            "addLabel": "Add related dataset",
                            # described_uri requires its <uri>; the description
                            # is optional.
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "description", "label": "Description"},
                                {"kind": "text", "name": "doi", "label": "DOI / link",
                                 "required": True,
                                 "placeholder": "http://doi.org/..."}]},
                        },
                        {
                            "kind": "array",
                            "name": "keywords",
                            "label": "Keywords",
                            "help": "Free-text keywords to aid discovery.",
                            "itemLabel": "keyword",
                            "addLabel": "Add keyword",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "keyword", "label": "Keyword"}]},
                        },
                        {"kind": "textarea", "name": "supplemental_information",
                         "label": "Supplemental information"},
                    ],
                },
            ],
        },

    ],
}
