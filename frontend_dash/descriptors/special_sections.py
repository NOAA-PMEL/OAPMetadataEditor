"""Special Sections tab descriptor — optional v4.9 specialized modules.

Five independent, optional modules for datasets that need them: biological
observations tied to a variable's subject organism, physiological response
(manipulation) studies, mCDR field trials, model output, and sediment
studies. Per the V2.0 docx, only Biological Subjects is repeatable (a dataset
may study several organisms/communities); the other four (Physiological
Response Study, Field Trial (mCDR), Model Output, Sediment Studies) describe
a single study design each, so they are single blocks, not arrays.

Element `name` values are taken VERBATIM from
`designref/OCADS_XML_Schema__V2_0_.docx` (authoritative for element names and
nesting); labels/help text/controlled vocabularies are drawn from
`designref/Metadata_template_4_9.xlsx`. Do not alter the `name` strings.

Each top-level anchored group = one content card + one left-navbar step, same
as `CITATION_DESCRIPTOR`. Rendered via shared.form_engine.render_editor_body
(..., ns="special") so its ids don't collide with the other tabs.
"""

SPECIAL_SECTIONS_DESCRIPTOR = {
    "id": "special_sections",
    "title": "Special Sections",
    "fields": [
        # === Sediment Studies (card) — single block =======================
        {
            "kind": "group",
            "anchor": "sediment",
            "label": "Sediment Studies",
            "children": [
                {
                    "kind": "group",
                    "children": [
                        {"kind": "select", "name": "sediment_floor_setting",
                         "label": "Sediment floor setting",
                         "vocabulary": "sediment_floor_setting",
                         "help": "A choice of River, Estuary, Continental Shelf, "
                                 "Slope, or Abyssal Plain."},
                        {"kind": "select", "name": "sediment_type",
                         "label": "Sediment type",
                         "vocabulary": "sediment_type",
                         "help": "A choice of Mud, Clay, Silt, Sand, Gravel, Ooze, "
                                 "Mixed, or Other."},
                        {"kind": "select", "name": "sediment_sampling_method",
                         "label": "Sediment sampling method",
                         "vocabulary": "sediment_sampling_method",
                         "help": "A choice of Core, Grab, Dredging, Drilling, or Other."},
                    ],
                },
            ],
        },

        # === Biological Subjects (card) — repeatable =====================
        {
            "kind": "group",
            "anchor": "biological",
            "label": "Biological Subjects",
            "children": [
                {
                    "kind": "array",
                    "name": "biological_subjects",
                    "label": "Biological subjects",
                    "help": "Add one entry per organism or community studied.",
                    "itemLabel": "subject",
                    "addLabel": "Add biological subject",
                    "item": {
                        "kind": "group",
                        "children": [
                            {"kind": "textarea", "name": "organism_description",
                             "label": "Organism or community",
                             "help": "State the taxonomy (a specific species/genus or a "
                                     "community) upon which the variable is studied — e.g., "
                                     "if you study the growth rate of a certain type of "
                                     "salmon, the variable is growth rate and the biological "
                                     "subject is that salmon type."},
                            {"kind": "text", "name": "species_identifier",
                             "label": "Species identification code",
                             "help": "Recommended reference databases: ITIS (itis.gov), "
                                     "WoRMS (marinespecies.org), Catalogue of Life "
                                     "(catalogueoflife.org), or PBDB (paleobiodb.org)."},
                            {"kind": "vocab", "name": "taxonomic_code_system",
                             "label": "Taxonomic code system used",
                             "vocabulary": "taxonomic_code_system",
                             "help": "The taxonomic system used for the species "
                                     "identification code, e.g., ITIS, WoRMS, COL, PBDB."},
                            {"kind": "vocab", "name": "life_stage", "label": "Life stage",
                             "vocabulary": "life_stage",
                             "help": "The organism's developmental stage, e.g., egg, "
                                     "embryo, larva, juvenile, adult."},
                            {"kind": "text", "name": "collection_location",
                             "label": "Location where biological subject was collected",
                             "placeholder": "e.g., Puget Sound"},
                        ],
                    },
                },
            ],
        },

        # === Physiological Response Study (card) — single block ==========
        {
            "kind": "group",
            "anchor": "physiological",
            # Section-scoped `name`: every leaf below it is stored under
            # `physiological_response_study.<...>`, so the three field names this
            # module shares with Field Trial (experiment_description,
            # site_description, additional_details) no longer collide on one
            # dotted path. Labels, anchors, cards and XML element names are
            # unchanged — only the canonical value paths are namespaced.
            "name": "physiological_response_study",
            "label": "Physiological Response Study",
            "children": [
                {
                    "kind": "group",
                    "children": [
                        {"kind": "textarea", "name": "experiment_description",
                         "label": "Experiment description"},
                        {"kind": "textarea", "name": "manipulation_method",
                         "label": "Manipulation method",
                         "help": "Details about how the seawater chemistry is manipulated."},
                        {"kind": "text", "name": "targeted_acidity_or_alkalinity_levels",
                         "label": "Targeted acidity or alkalinity levels",
                         "placeholder": "e.g., pCO2 levels of 400, 600, and 800 uatm"},
                        {"kind": "select", "name": "seawater_source",
                         "label": "Natural vs artificial seawater",
                         "vocabulary": "seawater_source"},
                        {"kind": "select", "name": "seawater_treatment",
                         "label": "Is the seawater filtered, sterilized, or UVed?",
                         "vocabulary": "seawater_treatment"},
                        {"kind": "textarea", "name": "site_description",
                         "label": "Location where the experiment was carried out",
                         "help": "Descriptive words about where the experiment was "
                                 "carried out, e.g., a natural analogue site, or a "
                                 "water tank inside the lab."},
                        {
                            "kind": "group",
                            "name": "treatment_duration",
                            "label": "Treatment duration",
                            "children": [
                                {"kind": "text", "name": "start_time",
                                 "label": "Start date and time (UTC)",
                                 "placeholder": "YYYY-MM-DDTHH:MM:SSZ"},
                                {"kind": "text", "name": "end_time",
                                 "label": "End date and time (UTC)",
                                 "placeholder": "YYYY-MM-DDTHH:MM:SSZ"},
                            ],
                        },
                        {"kind": "textarea", "name": "additional_details",
                         "label": "Additional details"},
                    ],
                },
            ],
        },

        # === Field Trial (mCDR) (card) — single block =====================
        {
            "kind": "group",
            "anchor": "field_trial",
            # Section-scoped `name`, same reason as Physiological Response Study
            # above: leaves land under `field_trial.<...>` and the permits array
            # under `field_trial.permits`.
            "name": "field_trial",
            "label": "Field Trial (mCDR)",
            "children": [
                {
                    "kind": "group",
                    "children": [
                        {"kind": "textarea", "name": "experiment_description",
                         "label": "Experiment description",
                         "help": "What were the project's goals and research questions? "
                                 "What were the key stakeholders/organizers? Was this "
                                 "building on a previous project or new?"},
                        {"kind": "vocab", "name": "mcdr_pathway", "label": "mCDR pathway",
                         "vocabulary": "mcdr_pathway"},
                        {"kind": "select", "name": "oae_treatment_type",
                         "label": "OAE treatment type", "vocabulary": "oae_treatment_type"},
                        {"kind": "select", "name": "phase",
                         "label": "Experiment phase",
                         "vocabulary": "field_trial_phase",
                         "help": "Baseline (pre-intervention reference conditions), "
                                 "control (unaffected comparison area), or intervention "
                                 "(the applied treatment)."},
                        {"kind": "textarea", "name": "site_description",
                         "label": "Site description"},
                        {"kind": "textarea", "name": "previous_mcdr_research_in_the_area",
                         "label": "Previous mCDR research in the area",
                         "help": "If previous or on-going mCDR field operations have "
                                 "occurred in the study domain, describe them here — or, "
                                 "if the study exists as a dataset, publication, etc., "
                                 "give its DOI or other identifying information."},
                        {"kind": "textarea", "name": "co-located_operations",
                         "label": "Co-located operations",
                         "help": "Nearby operations that may influence baseline waters, "
                                 "e.g. another mCDR project or a facility discharging water "
                                 "with different characteristics."},
                        {"kind": "textarea", "name": "meteorological_and_tidal_conditions",
                         "label": "Meteorological and tidal conditions"},
                        {"kind": "vocab", "name": "alkalinity_feedstock_type",
                         "label": "Alkalinity feedstock type",
                         "vocabulary": "alkalinity_feedstock_type",
                         "help": "See the full list at ncei.noaa.gov/access/"
                                 "ocean-carbon-acidification-data-system/vocabularies/"
                                 "alkalinization-types.html"},
                        {"kind": "textarea", "name": "alkalinity_feedstock_description",
                         "label": "Alkalinity feedstock description",
                         "help": "Feedstock source, characteristics, concentration, "
                                 "impurities, dilution prior to dosing, trace metal "
                                 "composition, particulate grain size."},
                        {"kind": "textarea", "name": "dosing_location",
                         "label": "Dosing location",
                         "help": "For a point source, provide lat/long in decimal degrees. "
                                 "For dispersal, provide the max/min lat/long bounds."},
                        {"kind": "number", "name": "dosing_depth",
                         "label": "Dosing depth (meters)"},
                        {
                            "kind": "group",
                            "name": "dosing_duration",
                            "label": "Dosing duration",
                            "children": [
                                {"kind": "text", "name": "start_time",
                                 "label": "Start date and time (UTC)"},
                                {"kind": "text", "name": "end_time",
                                 "label": "End date and time (UTC)"},
                            ],
                        },
                        {"kind": "text", "name": "dosing_mechanism",
                         "label": "Dosing mechanism",
                         "placeholder": "e.g., point source, outflow from pipe, coastal "
                                        "distribution"},
                        {"kind": "text", "name": "dosing_effluent_density",
                         "label": "Dosing effluent density"},
                        {"kind": "textarea", "name": "dosing_regimen",
                         "label": "Dosing regimen",
                         "help": "The schedule and timeline of dosing: time between doses, "
                                 "treatment duration, and amount used each time."},
                        {"kind": "textarea", "name": "dosing_rate_data",
                         "label": "Dosing rate data"},
                        {"kind": "text", "name": "total_alkalinity_feedstock_added",
                         "label": "Total alkalinity feedstock added"},
                        {
                            "kind": "array",
                            "name": "permits",
                            "label": "Permits",
                            "itemLabel": "permit",
                            "addLabel": "Add permit",
                            "item": {
                                "kind": "group",
                                "children": [
                                    {"kind": "text", "name": "number",
                                     "label": "Permit number"},
                                    {
                                        "kind": "group",
                                        "name": "document",
                                        "children": [
                                            {"kind": "text", "name": "uri",
                                             "label": "Permit approval document URI",
                                             "placeholder": "https://..."},
                                            {"kind": "text", "name": "description",
                                             "label": "Permit approval document"},
                                        ],
                                    },
                                    {"kind": "text", "name": "permitting_authority",
                                     "label": "Permitting authority"},
                                ],
                            },
                        },
                        {"kind": "textarea", "name": "data_conflicts_and_unreported_data",
                         "label": "Data conflicts and unreported data"},
                        {"kind": "textarea", "name": "additional_details",
                         "label": "Additional details"},
                    ],
                },
            ],
        },

        # === Model Output (card) — single block ============================
        {
            "kind": "group",
            "anchor": "model_output",
            "label": "Model Output",
            "children": [
                {
                    "kind": "group",
                    "children": [
                        {"kind": "text", "name": "model_name", "label": "Model name",
                         "placeholder": "e.g., GFDL-ESM4.1"},
                        {"kind": "text", "name": "model_version", "label": "Model version"},
                        {"kind": "text", "name": "physics_component_name_and_version",
                         "label": "Physics component name and version",
                         "help": "e.g. ECCO, CESM2, LiveOcean"},
                        {"kind": "text", "name": "bgc_component_name_and_version",
                         "label": "BGC component name and version",
                         "help": "e.g. ECCO, CESM2, LiveOcean"},
                        {"kind": "textarea", "name": "input_data_description",
                         "label": "Description of input data"},
                        {
                            "kind": "group",
                            "name": "grid_resolution",
                            "label": "Grid resolution",
                            "children": [
                                {"kind": "text", "name": "longitudinal_resolution",
                                 "label": "Longitudinal resolution"},
                                {"kind": "text", "name": "latitudinal_resolution",
                                 "label": "Latitudinal resolution"},
                                {"kind": "text", "name": "vertical_resolution",
                                 "label": "Vertical resolution"},
                                {"kind": "text", "name": "temporal_resolution",
                                 "label": "Temporal resolution"},
                            ],
                        },
                        # The next eight elements each wrap their text in a
                        # <description> child per the V2.0 docx (e.g.
                        # <model_configuration><description>…</description>
                        # </model_configuration>), so each is a `group` with a
                        # single `description` leaf — the same shape
                        # `codebase_link` below already uses. The label/help stay
                        # on the leaf and the group is left unlabelled, so the
                        # visible control is still just the textarea.
                        {
                            "kind": "group",
                            "name": "model_configuration",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Model configuration",
                                 "help": "Info or links to model configuration files (e.g. "
                                         "roms_application.h, roms.in, build_roms.sh for a ROMS "
                                         "simulation)."},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "boundary_conditions",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Boundary conditions",
                                 "help": "Data source for boundary conditions (include links if "
                                         "available)."},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "atmospheric_forcing",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Atmospheric forcing"},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "tidal_forcing",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Tidal forcing"},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "other_model_forcing_details",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "Other model forcing details"},
                            ],
                        },
                        {
                            "kind": "group",
                            "name": "river_and_sediment_flux_details",
                            "children": [
                                {"kind": "textarea", "name": "description",
                                 "label": "River and sediment flux details"},
                            ],
                        },
                        {"kind": "textarea", "name": "spin_up_protocol",
                         "label": "Spin up protocol",
                         "help": "How the spin up process for model initiation was "
                                 "chosen, including how appropriate spin up was defined "
                                 "to be achieved."},
                        {"kind": "textarea", "name": "description_of_acid_or_alkalinity_addition",
                         "label": "Description of acid or alkalinity addition",
                         "help": "How alkalinity perturbation was applied in the model, "
                                 "e.g. point source addition, applied as a surface flux in "
                                 "a single grid cell."},
                        {"kind": "textarea", "name": "output_data_description",
                         "label": "Description of output data"},
                        {
                            "kind": "group",
                            "name": "codebase_link",
                            "children": [
                                {"kind": "text", "name": "uri", "label": "Codebase link",
                                 "placeholder": "http://..."},
                            ],
                        },
                        {"kind": "textarea", "name": "additional_details",
                         "label": "Additional details"},
                    ],
                },
            ],
        },
    ],
}
