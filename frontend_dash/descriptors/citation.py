"""Citation & Funding tab descriptor — OCADS v4.9 dataset-level documentation.

Combines the legacy Citation and Funding tabs into one modern tab, plus the v4.9
extras the mentor asked for (DOI, keywords, experiment IDs, related datasets).
Field set was reconciled against the V2.0 docx + Metadata_template_4.9.xlsx +
LQ_All_except_variables.xml. Notable mappings from the old app:
  - old "References"  -> publications[] (each a free-text description)
  - old "Research Projects" -> research_projects[] {title}
  - old "Section" field -> DROPPED (no v4.9 element)
  - cited authors -> NOT here; entered once in the Investigators tab and assigned
    the cited-author role there (no redundant re-typing).
v4.9 changes baked in: EXPOCODE / cruise / experiment ids are repeatable; funding
is the richer repeatable funding_source; data_license is a controlled vocab.
Also folds in Time and Location (data_coverage: temporal/spatial/depth extents,
gridded-product resolution, sections & geographic names) and Platforms.

Each top-level anchored group = one content card + one left-navbar step. Named
groups/arrays keep the v4.9 JSON nesting. Rendered via shared.form_engine
.render_editor_body(..., ns="citation") so its ids don't collide with Variables.
"""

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
                                        {"kind": "number", "name": "western_bound", "label": "Westernmost longitude",
                                         "required": True, "help": "Decimal degrees; negative for western hemisphere."},
                                        {"kind": "number", "name": "eastern_bound", "label": "Easternmost longitude",
                                         "required": True, "help": "Decimal degrees; negative for western hemisphere."},
                                        {"kind": "number", "name": "northern_bound", "label": "Northernmost latitude",
                                         "required": True, "help": "Decimal degrees; negative for southern hemisphere."},
                                        {"kind": "number", "name": "southern_bound", "label": "Southernmost latitude",
                                         "required": True, "help": "Decimal degrees; negative for southern hemisphere."},
                                    ],
                                },
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "depth_extents",
                            "label": "Depth",
                            "children": [
                                {"kind": "number", "name": "min_depth", "label": "Minimum depth (m)",
                                 "required": True, "help": "Minimum sampling depth across stations, in meters."},
                                {"kind": "number", "name": "max_depth", "label": "Maximum depth (m)",
                                 "required": True, "help": "Maximum sampling depth across stations, in meters."},
                            ],
                        },
                    ],
                },
                {
                    "kind": "group",
                    "name": "gridded_product",
                    "label": "Grid resolution (gridded products only)",
                    "children": [
                        {
                            "kind": "group",
                            "name": "grid_resolution",
                            "children": [
                                {"kind": "text", "name": "longitudinal_resolution", "label": "Longitudinal resolution",
                                 "placeholder": "e.g., 0.25 degree"},
                                {"kind": "text", "name": "latitudinal_resolution", "label": "Latitudinal resolution",
                                 "placeholder": "e.g., 0.25 degree"},
                                {"kind": "text", "name": "vertical_resolution", "label": "Depth levels",
                                 "placeholder": "e.g., 10, 50, 100, 500"},
                                {"kind": "text", "name": "temporal_resolution", "label": "Temporal resolution",
                                 "placeholder": "e.g., Daily, Monthly, Yearly"},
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
                            "kind": "array",
                            "name": "platforms",
                            "label": "Platform info",
                            "help": "One entry per platform — ship, mooring, saildrone, etc.",
                            "itemLabel": "platform",
                            "addLabel": "Add platform",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "name", "label": "Platform name",
                                 "placeholder": "e.g., RV Ronald Brown, Saildrone#0132"},
                                {"kind": "text", "name": "identifier", "label": "Platform ID",
                                 "help": "ICES platform code, e.g. 33RO."},
                                {"kind": "text", "name": "type", "label": "Platform type",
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
                                    {"kind": "text", "name": "name", "label": "Funder name",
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
                    "item": {"kind": "group", "children": [
                        {"kind": "text", "name": "title", "label": "Project title"}]},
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
                        {
                            "kind": "array",
                            "name": "publications",
                            "label": "References / publications",
                            "help": "Publications that describe or use this dataset.",
                            "itemLabel": "publication",
                            "addLabel": "Add reference",
                            "item": {"kind": "group", "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Reference / citation"}]},
                        },
                        {
                            "kind": "array",
                            "name": "related_datasets",
                            "label": "Related datasets (cross-link)",
                            "help": "Datasets that should be cross-linked to this one.",
                            "itemLabel": "dataset",
                            "addLabel": "Add related dataset",
                            "item": {"kind": "group", "children": [
                                {"kind": "text", "name": "description", "label": "Description"},
                                {"kind": "text", "name": "doi", "label": "DOI / link",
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
