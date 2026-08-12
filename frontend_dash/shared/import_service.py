"""Autofill import: parses OCADS v4.9 XML metadata records into the app's
document shape, and fetches those records by DOI or NCEI accession.

This is a backend-swappable seam, the same pattern as `orcid_service.lookup`:
everything the UI needs funnels through `import_metadata_from_xml` (parse) plus
`fetch_xml_by_accession` and `fetch_xml_by_doi` (locate). A small canned map of
sample records wins for the offline demo, mirroring
`orcid_service.MOCK_ORCID_RECORDS`; anything else attempts a best-effort real
fetch via stdlib `urllib`. When a real "import from accession/DOI" endpoint
exists, only the two `fetch_xml_by_*` functions, and eventually `OcadsXmlParser`
if parsing moves server-side, need to change; call sites stay the same.

`OcadsXmlParser` mirrors the architecture of the netCDF parser in
`designref/netcdf_parser.py` (`OceanSitesNetcdfParser`), adapted from netCDF to
XML: a field-name constants registry, one `read_*` method per document section, a
`create_*_dict` orchestrator, and a `peel_out_repeated` helper that pulls a known
repeatable shape out of the raw tree (the XML analogue of that parser's
`peel_out_required_var_attrs`).

Stdlib only: `xml.etree.ElementTree` (namespace-aware) and `urllib`, the same
stack as the rest of the app, so this adds no dependencies.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path
from xml.etree import ElementTree as ET

# The Variables tab's own pure model, imported so an imported variable's
# `instance_id` comes from the same helper manual "Add variable" uses, rather
# than this module inventing a second identity format. `sections/variables/
# model.py` has no imports of its own, so this can't cycle back here.
from sections.variables import model as variables_model

from . import import_identity, mock_data

NS = "https://ncei.noaa.gov/ocads/v4.9"

# TODO(patrick): confirm the real v4.9 web-accessible folder base URL. This is
# carried over from the legacy (pre-v4.9) accession-XML pattern and is unverified
# for the new schema.
NCEI_XML_BASE_URL = "https://www.ncei.noaa.gov/data/oceans/ncei/ocads/metadata/xml/{accn}.xml"

_SAMPLE_DIR = Path(__file__).parent / "sample_records"

# Canned accession -> sample file, the same offline-demo precedent as
# orcid_service.MOCK_ORCID_RECORDS.
_MOCK_ACCESSIONS = {
    "0242068": "newxml1.xml",
    "0300467": "newxml2.xml",
}

# Canned DOI -> sample file.
_MOCK_DOIS = {
    "10.25921/8bs1-0q97": "newxml1.xml",
    "10.25921/tggy-x849": "newxml2.xml",
}


def _q(tag: str) -> str:
    """Namespace-qualify a local tag name for ElementTree lookups."""
    return f"{{{NS}}}{tag}"


def _text(parent: ET.Element | None, tag: str) -> str:
    """Find `tag` under `parent` and return its stripped text, or "" if the
    parent, the child, or its text is missing."""
    if parent is None:
        return ""
    child = parent.find(_q(tag))
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _own_text(el: ET.Element | None) -> str:
    """Return `el`'s own stripped text, or "" if el or its text is missing.

    Complements `_text`, which reads a *child's* text. Used for repeatable
    elements that hold their value directly, e.g. <expocode>32KZ...</expocode>.
    """
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def _find(parent: ET.Element | None, *tags: str) -> ET.Element | None:
    """Walk parent/tag/tag/... via sequential namespace-qualified .find() calls.

    Returns None as soon as `parent` or any intermediate element is missing,
    so callers can chain a multi-level lookup without a null-check per level.
    """
    el = parent
    for tag in tags:
        if el is None:
            return None
        el = el.find(_q(tag))
    return el


def _load_sample(filename: str) -> str:
    return (_SAMPLE_DIR / filename).read_text(encoding="utf-8")


def _path_text(parent: ET.Element | None, path: str) -> str:
    """Text of the element at a "/"-separated path below `parent` ("" if absent)."""
    return _own_text(_find(parent, *path.split("/")))


def _path_attr(parent: ET.Element | None, path: str, attr: str) -> str:
    """An attribute of the element at a "/"-separated path below `parent`."""
    el = _find(parent, *path.split("/"))
    return (el.get(attr) or "").strip() if el is not None else ""


def _tri_state(text: str):
    """A yes/no XML text as a bool for a checkbox field, or None when the text
    isn't a recognizable yes/no (in which case the field is left unpopulated
    rather than guessed at)."""
    value = (text or "").strip().lower()
    if value in ("true", "yes", "y", "1"):
        return True
    if value in ("false", "no", "n", "0"):
        return False
    return None


# Exact schema option spellings for the two new Dataset classification
# selects (descriptors/citation.py), used to normalize case-only sample
# spellings (e.g. "Individual Data Collection") to the option the
# select actually offers.
DATASET_TYPE_OPTIONS = ("Individual data collection", "Data compilation", "Gridded product")
DATASET_DATA_TYPE_OPTIONS = ("Natural", "Manipulated", "Model Output", "Social")


def _normalize_option(text: str, options) -> str:
    """`text` matched case-insensitively against `options` (a select field's
    exact schema values) and returned as the CANONICAL spelling the select
    actually offers. Falls back to `text` unchanged when nothing matches, so
    an unrecognized value is still stored (and simply renders unselected)
    rather than silently dropped.
    """
    text = (text or "").strip()
    if not text:
        return ""
    for option in options:
        if option.casefold() == text.casefold():
            return option
    return text


def _normalize_for_compare(text: str) -> str:
    """Trim, collapse internal whitespace and casefold, for COMPARISON only:
    never the value actually stored (see _select_standard_name_term)."""
    return " ".join(text.split()).casefold()


def _select_standard_name_term(variable_el: ET.Element, dataset_names: list[str]) -> str:
    """Pick the "Full variable name" value out of a <standard_name>'s <term>s.

    <standard_name> can carry more than one <term>, and source records don't
    consistently put the human-readable name first or second, so this cannot
    reuse the generic `_find`/`_path_text` helpers (first-match). Instead:
    prefer whichever term is NOT a duplicate of a <dataset_variable_name> (the
    short machine code), keeping the first XML-order match among whichever set
    applies. Returns "" if <standard_name> has no nonempty <term>.
    """
    standard_name_el = variable_el.find(_q("standard_name"))
    if standard_name_el is None:
        return ""
    terms = [_own_text(el) for el in standard_name_el.findall(_q("term"))]
    terms = [t for t in terms if t]
    if not terms:
        return ""
    dataset_normalized = {_normalize_for_compare(n) for n in dataset_names if n}
    unmatched = [t for t in terms if _normalize_for_compare(t) not in dataset_normalized]
    return unmatched[0] if unmatched else terms[0]


# --- Variables: descriptor path <- XML path -------------------------------
# LEFT is the dotted path the form engine renders from (descriptors/*.py);
# RIGHT is the "/"-separated element path under <variable>. Both verified
# against designref/OCADS_XML_Schema__V2_0_.docx's `std_observed_variable`
# example and the sample records. Every variable type shares this base set.
VARIABLE_SCALARS = (
    # standard_name.term is handled separately by _select_standard_name_term
    # (a <standard_name> can carry more than one <term>; see read_variable_values).
    # observation_type is handled separately too: it is a REPEATABLE element
    # (see read_variable_values), not a scalar.
    ("units", "units"),
    ("qc_steps_taken", "qc_steps_taken"),
    ("appropriate_use_quality", "appropriate_use_quality"),
    ("overall_uncertainty.value", "overall_uncertainty/value"),
    ("overall_uncertainty.uncertainty_description", "overall_uncertainty/uncertainty_description"),
    # Sampling & preservation
    ("measured.collection_method", "measured/collection_method"),
    ("measured.collection_instrument_type", "measured/collection_instrument_type"),
    ("measured.sampling.field_replicate_info", "measured/sampling/field_replicate_info"),
    (
        "measured.sampling.sample_preservation.preservative",
        "measured/sampling/sample_preservation/preservative",
    ),
    (
        "measured.sampling.sample_preservation.volume",
        "measured/sampling/sample_preservation/volume",
    ),
    (
        "measured.sampling.sample_preservation.correction_description",
        "measured/sampling/sample_preservation/correction_description",
    ),
    (
        "measured.sampling.sample_storage.method_description",
        "measured/sampling/sample_storage/method_description",
    ),
    (
        "measured.sampling.sample_storage.container_volume",
        "measured/sampling/sample_storage/container_volume",
    ),
    (
        "measured.sampling.sample_storage.headspace_volume",
        "measured/sampling/sample_storage/headspace_volume",
    ),
    # Analysis & standardization
    ("analysis.analyzing_instrument.type", "analysis/analyzing_instrument/type"),
    ("analysis.analyzing_instrument.manufacturer", "analysis/analyzing_instrument/manufacturer"),
    ("analysis.analyzing_instrument.model", "analysis/analyzing_instrument/model"),
    ("analysis.analyzing_instrument.serial", "analysis/analyzing_instrument/serial"),
    ("analysis.analyzing_instrument.precision", "analysis/analyzing_instrument/precision"),
    ("analysis.analyzing_instrument.accuracy", "analysis/analyzing_instrument/accuracy"),
    (
        "analysis.analyzing_instrument.calibration.type",
        "analysis/analyzing_instrument/calibration/type",
    ),
    (
        "analysis.analyzing_instrument.calibration.description",
        "analysis/analyzing_instrument/calibration/description",
    ),
    (
        "analysis.analyzing_instrument.calibration.method_reference.description",
        "analysis/analyzing_instrument/calibration/method_reference/description",
    ),
    # <frequency> is a sibling of <method_reference> in the XML, and the
    # descriptor now stores it at the matching sibling dotted path.
    (
        "analysis.analyzing_instrument.calibration.frequency",
        "analysis/analyzing_instrument/calibration/frequency",
    ),
    (
        "analysis.analyzing_instrument.calibration.calibration_certificate_info",
        "analysis/analyzing_instrument/calibration/calibration_certificate_info",
    ),
    (
        "analysis.analyzing_instrument.calibration.certified_reference_material.manufacturer",
        "analysis/analyzing_instrument/calibration/certified_reference_material/manufacturer",
    ),
    (
        "analysis.analyzing_instrument.calibration.certified_reference_material.batch_number",
        "analysis/analyzing_instrument/calibration/certified_reference_material/batch_number",
    ),
    ("analysis.method.description", "analysis/method/description"),
    ("analysis.deviations_from_method", "analysis/deviations_from_method"),
    (
        "analysis.sensor_data_conversion.conversion_calculation_method",
        "analysis/sensor_data_conversion/conversion_calculation_method",
    ),
    (
        "analysis.sensor_data_conversion.conversion_software.version",
        "analysis/sensor_data_conversion/conversion_software/version",
    ),
    # Calculation (calculated variables)
    (
        "calculated.calculation.calculation_method.description",
        "calculated/calculation/calculation_method/description",
    ),
)

# Type-specific scalars. Each is a root-level leaf in the type's descriptor
# (pH / TALK / DIC / the two pCO2 types) whose `name` IS the element name, so
# path == element. A type that doesn't declare one simply never renders it.
VARIABLE_TYPE_SCALARS = (
    "ph_scale",
    "ph_report_temperature",
    "measurement_temperature",
    "temperature_correction_method",
    "co2_report_temperature",
    "water_vapor_correction_method",
    "co2_drying_method",
    "xco2_pco2_calculation_method",
    "pco2_fco2_calculation_method",
    "cell_type",
    "curve_fitting",
    "blank_correction",
)

# The two person references every variable type carries (personSelect + role +
# comment). The id itself is the element's @object_id ATTRIBUTE.
VARIABLE_RESEARCHERS = ("measurement_researcher", "qc_researcher")

# --- Special Sections: descriptor path <- XML path ------------------------
# Element names + nesting verified against the V2.0 docx's own XML skeleton.
# The keys below are the leaf paths RELATIVE to their module: Physiological
# Response Study and Field Trial carry a section-scoped descriptor `name`
# (`physiological_response_study.` / `field_trial.`), which `read_special_sections`
# prefixes on, keeping the field names the two modules share on distinct paths.
# Sediment Studies and Model Output stay root-level, as their descriptor cards do.
SEDIMENT_SCALARS = (
    ("sediment_floor_setting", "sediment_floor_setting"),
    ("sediment_type", "sediment_type"),
    ("sediment_sampling_method", "sediment_sampling_method"),
)
PHYSIOLOGICAL_SCALARS = (
    ("experiment_description", "experiment_description"),
    ("manipulation_method", "manipulation_method"),
    ("targeted_acidity_or_alkalinity_levels", "targeted_acidity_or_alkalinity_levels"),
    ("seawater_source", "seawater_source"),
    ("seawater_treatment", "seawater_treatment"),
    ("site_description", "site_description"),
    ("treatment_duration.start_time", "treatment_duration/start_time"),
    ("treatment_duration.end_time", "treatment_duration/end_time"),
    ("additional_details", "additional_details"),
)
FIELD_TRIAL_SCALARS = (
    ("experiment_description", "experiment_description"),
    ("mcdr_pathway", "mcdr_pathway"),
    ("oae_treatment_type", "oae_treatment_type"),
    ("phase", "phase"),
    ("site_description", "site_description"),
    ("previous_mcdr_research_in_the_area", "previous_mcdr_research_in_the_area"),
    ("co-located_operations", "co-located_operations"),
    ("meteorological_and_tidal_conditions", "meteorological_and_tidal_conditions"),
    ("alkalinity_feedstock_type", "alkalinity_feedstock_type"),
    ("alkalinity_feedstock_description", "alkalinity_feedstock_description"),
    ("dosing_location", "dosing_location"),
    ("dosing_depth", "dosing_depth"),
    ("dosing_duration.start_time", "dosing_duration/start_time"),
    ("dosing_duration.end_time", "dosing_duration/end_time"),
    ("dosing_mechanism", "dosing_mechanism"),
    ("dosing_effluent_density", "dosing_effluent_density"),
    ("dosing_regimen", "dosing_regimen"),
    ("dosing_rate_data", "dosing_rate_data"),
    ("total_alkalinity_feedstock_added", "total_alkalinity_feedstock_added"),
    ("data_conflicts_and_unreported_data", "data_conflicts_and_unreported_data"),
    ("additional_details", "additional_details"),
)
MODEL_OUTPUT_SCALARS = (
    ("model_name", "model_name"),
    ("model_version", "model_version"),
    ("physics_component_name_and_version", "physics_component_name_and_version"),
    ("bgc_component_name_and_version", "bgc_component_name_and_version"),
    ("input_data_description", "input_data_description"),
    ("output_data_description", "output_data_description"),
    ("grid_resolution.longitudinal_resolution", "grid_resolution/longitudinal_resolution"),
    ("grid_resolution.latitudinal_resolution", "grid_resolution/latitudinal_resolution"),
    ("grid_resolution.vertical_resolution", "grid_resolution/vertical_resolution"),
    ("grid_resolution.temporal_resolution", "grid_resolution/temporal_resolution"),
    ("model_configuration.description", "model_configuration/description"),
    ("boundary_conditions.description", "boundary_conditions/description"),
    ("atmospheric_forcing.description", "atmospheric_forcing/description"),
    ("tidal_forcing.description", "tidal_forcing/description"),
    ("other_model_forcing_details.description", "other_model_forcing_details/description"),
    ("river_and_sediment_flux_details.description", "river_and_sediment_flux_details/description"),
    # These two are DIRECT text (no nested <description> child), unlike the
    # reference_or_description groups above.
    ("spin_up_protocol", "spin_up_protocol"),
    ("description_of_acid_or_alkalinity_addition", "description_of_acid_or_alkalinity_addition"),
    ("codebase_link.uri", "codebase_link/uri"),
    ("additional_details", "additional_details"),
)


def _map_person(person_el: ET.Element) -> dict:
    """Map one <person> element to the empty_person() shape.

    Every lookup is defensive: a well-formed but sparse record (e.g. newxml2's
    Paul McElhany, which has only name/organization/email/role) must map cleanly
    with the remaining fields left at their empty_person() defaults.

    The element's own @object_id is carried through as-is; `import_identity`
    decides whether it can be kept (see read_people).
    """
    person = mock_data.empty_person((person_el.get("object_id") or "").strip())

    name = _text(person_el, "name")
    if name:
        # Heuristic split (same as mock_data._map_orcid_record's credit-name
        # fallback): first whitespace token -> first_name, the rest -> last_name.
        # Accepted limitation: no smarter middle-name detection is attempted.
        parts = name.split()
        person["first_name"] = parts[0]
        person["last_name"] = " ".join(parts[1:])

    # Affiliations are a one-to-many CHILD relationship: every <organization> /
    # <affiliation> child of THIS <person> becomes one row of this person's
    # affiliations array, in document order. Walking the element's children
    # (rather than findall per tag) keeps the two spellings interleaved in the
    # order the document wrote them, and, critically, the person record is
    # built once, outside this loop, so repeated children can never turn one
    # source person into several investigators. Absent entirely, the canonical
    # empty affiliation row from empty_person() is left untouched.
    affiliations: list[dict] = []
    for child in person_el:
        if child.tag not in (_q("organization"), _q("affiliation")):
            continue
        name_text = _text(child, "name") or _own_text(child)
        ror_uri = _text(child, "uri")
        if name_text or ror_uri:
            affiliations.append({"name": name_text, "ror_uri": ror_uri})
    if affiliations:
        person["affiliations"] = affiliations

    address_el = person_el.find(_q("address"))
    person["address1"] = _text(address_el, "delivery_point")
    person["city"] = _text(address_el, "city")
    person["state"] = _text(address_el, "administrative_area")
    person["zip"] = _text(address_el, "postal_code")
    person["country"] = _text(address_el, "country")

    person["phone"] = _text(person_el, "phone")
    person["email"] = _text(person_el, "email")

    # The record's authoritative source-person URL (e.g. the OAS person-details
    # page). Carried as parse-time identity data ONLY; `import_identity` uses it
    # to recognize two <person> elements that are the same real investigator, and
    # strips it before the record reaches the people store, so it never becomes
    # an Investigator field.
    person[import_identity.SOURCE_URL_KEY] = _text(person_el, "url")

    # Researcher IDs are the other repeatable child array: every <identifier>
    # of THIS person becomes one row, in document order, again without the
    # person record itself being created more than once.
    researcher_ids = [
        {"type": (el.get("type") or "").strip(), "value": _own_text(el)}
        for el in person_el.findall(_q("identifier"))
        if _own_text(el)
    ]
    if researcher_ids:
        person["researcher_ids"] = researcher_ids

    # The record's OWN person-level role (<person><role>), kept when it already
    # matches the editor's role vocabulary: `Investigator`, which every sample
    # record uses, maps exactly. A role outside the vocabulary is left off rather
    # than guessed into a chip that means something else.
    #
    # Contextual roles are deliberately NOT read here: `Data Submitter`,
    # `Author` and `Point of Contact` describe a document-level RELATIONSHIP, not
    # the person record, so they come from the reference elements `read_people`
    # reports and are merged onto the final canonical person (after id
    # normalization and source-URL consolidation) by
    # `import_identity.apply_reference`.
    person["roles"] = mock_data.merge_roles(
        [r for r in (_text(person_el, "role"),) if r in mock_data.ROLE_OPTIONS]
    )

    return person


class OcadsXmlParser:
    """Parses one OCADS v4.9 XML metadata record into this app's document dict.

    Mirrors `OceanSitesNetcdfParser` (designref/netcdf_parser.py): class
    constants for known field names, one `read_*` method per document section,
    a `create_document_dict` orchestrator, and a `peel_out_repeated` helper for
    the document's repeatable/array-shaped elements.
    """

    # --- Root document guard / top-level identifiers ---------------------
    DATASET_METADATA = "dataset_metadata"
    DOI = "doi"
    ACCN = "accn"

    # --- People / investigators (read_people) -----------------------------
    PEOPLE = "people"
    PERSON = "person"
    DATA_SUBMITTER = "data_submitter"
    CITED_AUTHORS = "cited_authors"
    AUTHOR = "author"
    DATASET_CONTACT = "dataset_contact"

    # --- Citation: scalar output keys (dotted paths match
    # descriptors/citation.py's field names) ------------------------------
    DATASET_TITLE = "dataset_title"
    DATASET_DESCRIPTION = "dataset_description"
    DATASET_PURPOSE = "dataset_purpose"
    DATA_LICENSE = "data_license"
    DATASET_TYPE = "dataset_type"
    DATASET_DATA_TYPE = "dataset_data_type"
    MCDR = "mcdr"
    DEFAULT_QC_FLAGGING_SCHEME = "default_qc_flagging_scheme"
    DEFAULT_MISSING_VALUE_INDICATOR = "default_missing_value_indicator"
    SUPPLEMENTAL_INFORMATION = "supplemental_information"
    KEY_START_DATE = "data_coverage.temporal_extents.start_date"
    KEY_END_DATE = "data_coverage.temporal_extents.end_date"
    KEY_WESTERN_BOUND = "data_coverage.geospatial_extents.bounds.western_bound"
    KEY_EASTERN_BOUND = "data_coverage.geospatial_extents.bounds.eastern_bound"
    KEY_NORTHERN_BOUND = "data_coverage.geospatial_extents.bounds.northern_bound"
    KEY_SOUTHERN_BOUND = "data_coverage.geospatial_extents.bounds.southern_bound"
    KEY_MIN_DEPTH = "data_coverage.depth_extents.min_depth"
    KEY_MAX_DEPTH = "data_coverage.depth_extents.max_depth"

    # --- Citation: repeatable containers (raw tag name; doubles as the
    # output array's dotted-path prefix, since the two always match here) --
    EXPOCODES = "expocodes"
    EXPOCODE = "expocode"
    CRUISE_IDS = "cruise_ids"
    CRUISE_ID = "cruise_id"
    SECTIONS = "sections"
    SECTION = "section"
    KEYWORDS = "keywords"
    KEYWORD = "keyword"
    GEOGRAPHIC_NAMES = "geographic_names"
    GEOGRAPHIC_NAME_ITEM = "name"  # wrapper element is <name>, not the container tag
    PLATFORMS = "platforms"
    PLATFORM = "platform"
    FUNDING = "funding"
    FUNDING_SOURCE = "funding_source"
    PUBLICATIONS = "publications"
    PUBLICATION = "publication"
    RESEARCH_PROJECTS = "research_projects"
    RESEARCH_PROJECT = "research_project"
    RELATED_DATASETS = "related_datasets"
    RELATED_DATASET_ITEM = "dataset"

    # --- Variables (read_variables) ---------------------------------------
    # The docx container is <variables_by_type>; both sample records use
    # <variables>. Either is accepted, the docx name first.
    VARIABLES_BY_TYPE = "variables_by_type"
    VARIABLES = "variables"
    VARIABLE = "variable"
    XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
    # The LQ-era sample spellings for the three types the docx renamed (see
    # CLAUDE.md: the docx wins, and variable_types.py uses the docx names).
    XSI_TYPE_ALIASES = {"pH_measured": "pH", "TA_measured": "TALK", "DIC_measured": "DIC"}
    DATASET_VARIABLE_NAMES = "dataset_variable_names"  # docx: container of <term>
    DATASET_VARIABLE_NAME = "dataset_variable_name"  # samples: repeated element
    TERM = "term"
    ADDITIONAL_INFORMATION = "additional_information"
    CALIBRATION_HISTORY_PATH = "analysis/analyzing_instrument/calibration/calibration_history"
    CALIBRATION = "calibration"

    # --- Special sections (read_special_sections) -------------------------
    SEDIMENT_STUDY = "sediment_study"
    BIOLOGICAL_SUBJECTS = "biological_subjects"
    BIOLOGICAL_SUBJECT = "subject"
    PHYSIOLOGICAL_RESPONSE_STUDY = "physiological_response_study"
    FIELD_TRIAL = "field_trial"
    MODEL_OUTPUT = "model_output"
    PERMITS = "permits"
    PERMIT = "permit"

    def __init__(self, xml_str: str):
        self.root = self.read_xml(xml_str)
        self.document = self.create_document_dict() if self.root is not None else None

    def read_xml(self, xml_str: str) -> ET.Element | None:
        """Parse `xml_str` into its root Element.

        Returns None if the XML doesn't parse, or isn't a recognizable
        dataset_metadata document (mirrors read_netcdf's try/except-and-guard
        shape, adapted to XML parsing, with no logger dependency needed here).
        """
        try:
            root = ET.fromstring(xml_str)
        except ET.ParseError:
            return None
        if root.tag != _q(self.DATASET_METADATA):
            return None
        return root

    def create_document_dict(self) -> dict:
        """
        Creates a dictionary of the parsed OCADS XML metadata. To be used by
        the Autofill tab. Looks like:
            {
                "doi": str,             # from /dataset_metadata/doi, "" if absent
                "accn": str,            # from /dataset_metadata/accn, "" if absent
                "people": [ <empty_person()-shaped dict>, ... ],
                "people_references": [   # every confirmed person reference:
                    #   document-level (data_submitter / cited_authors /
                    #   dataset_contact) and each variable's
                    #   measurement_researcher / qc_researcher. A `target` says
                    #   what to apply once the ids are normalized: a payload
                    #   value to rewrite, or (document-level) the contextual role
                    #   to add to the final canonical person.
                    {"path": str, "object_id": str, "target": {...}}, ...
                ],
                "citation": {
                    "dataset_title": str,
                    "data_coverage.temporal_extents.start_date": str,
                    "expocodes.0.expocode": str,
                    ... # flat dotted-path keys, see read_citation
                },
                "special_sections": {   # see read_special_sections
                    "values": {dotted_path: value},
                    "arrays": {array_path: {"row_ids": [...], "next_seq": int}},
                },
                "variables": {          # see build_variables_payload
                    "store": {"variables": [{"instance_id", "xsi_type"}], "next_seq": int},
                    "values": {instance_id: {dotted_path: value}},
                },
            }

        Object ids are left exactly as the document wrote them; normalization
        (and the `next_seq` the people store needs) happens in
        `shared/import_identity.py`, via `import_metadata_from_xml` below.
        """
        people, people_references = self.read_people()
        parsed_variables, variable_references = self.read_variables()
        variables = self.build_variables_payload(parsed_variables, variable_references)
        return {
            self.DOI: _text(self.root, self.DOI),
            self.ACCN: _text(self.root, self.ACCN),
            "people": people,
            "people_references": people_references + variable_references,
            "citation": self.read_citation(),
            "special_sections": self.read_special_sections(),
            "variables": variables,
        }

    def build_variables_payload(self, parsed: list[dict], references: list[dict]) -> dict:
        """Turn parsed variables into the Variables tab's own state shape.

        Identity comes from the tab's model helper (`add_types`), never from the
        XML position or @object_id, so imported variables get exactly the ids
        manual "Add variable" would have produced. Each reference's `target` is
        then re-pointed from its parse-time index to the minted `instance_id`, so
        remapping writes into the right variable's values.

        Returns `{"store": {"variables": [...], "next_seq": n},
                  "values": {instance_id: {dotted_path: value}}}`. `store` is
        exactly what STORE_VARIABLES holds today.
        """
        empty = {"store": {"variables": [], "next_seq": 1}, "values": {}}
        if not parsed:
            return empty
        store, _first = variables_model.add_types(
            {"variables": [], "next_seq": 1}, [v["xsi_type"] for v in parsed]
        )
        instance_ids = [v["instance_id"] for v in store["variables"]]
        values = {iid: v["values"] for iid, v in zip(instance_ids, parsed)}
        for reference in references:
            target = reference.get("target") or {}
            index = target.pop("variable_index", None)
            if index is not None and 0 <= index < len(instance_ids):
                target["instance_id"] = instance_ids[index]
        return {"store": store, "values": values}

    def read_people(self) -> tuple[list[dict], list[dict]]:
        """Reads the registry's people, plus the document-level references to them.

        EVERY <people>/<person> element is mapped, in document order, including
        records whose @object_id is missing or duplicated and records nothing
        references; nothing is indexed away, deduplicated or re-sequenced here.
        `shared/import_identity.py` is what decides which ids can be kept, so it
        has to see the source records as written.

        The returned references are the document-level ones (data_submitter,
        each cited_authors/author, and dataset_contact/person); `read_variables`
        reports its own. A reference with no matching <person> is still reported,
        so the import fails loudly instead of silently losing it.

        Each of these three carries a `person_role` target, so once the ids are
        normalized `import_identity.apply_reference` can add the contextual role
        (`Data Submitter` / `Author` / `Point of Contact`) to the FINAL canonical
        person the reference resolves to, combined with, never replacing, that
        person's own role. Nothing here creates a person: a reference only ever
        points at an existing <people>/<person> record, so one investigator named
        in several relationships still yields exactly one People-list entry.

        Author ORDER is deliberately not carried: cited-author order is the
        People-list order (see `sections/investigators/model.cited_authors`), so
        the enumerate index below is used only to build a diagnostic path.
        """
        root = self.root

        people: list[dict] = []
        people_el = root.find(_q(self.PEOPLE))
        if people_el is not None:
            people = [_map_person(el) for el in people_el.findall(_q(self.PERSON))]

        references: list[dict] = []

        def _role_target(role: str) -> dict:
            return {"kind": "person_role", "role": role}

        data_submitter_el = root.find(_q(self.DATA_SUBMITTER))
        if data_submitter_el is not None:
            object_id = data_submitter_el.get("object_id")
            if object_id:
                references.append(
                    {
                        "path": self.DATA_SUBMITTER,
                        "object_id": object_id,
                        "target": _role_target(mock_data.ROLE_DATA_SUBMITTER),
                    }
                )

        cited_authors_el = root.find(_q(self.CITED_AUTHORS))
        if cited_authors_el is not None:
            for i, author_el in enumerate(cited_authors_el.findall(_q(self.AUTHOR))):
                object_id = author_el.get("object_id")
                if object_id:
                    references.append(
                        {
                            "path": f"{self.CITED_AUTHORS}.{self.AUTHOR}[{i}]",
                            "object_id": object_id,
                            "target": _role_target(mock_data.ROLE_AUTHOR),
                        }
                    )

        # dataset_contact is optional in the schema and carries the person as a
        # child element rather than on the container itself.
        contact_el = _find(root, self.DATASET_CONTACT, self.PERSON)
        if contact_el is not None:
            object_id = contact_el.get("object_id")
            if object_id:
                references.append(
                    {
                        "path": f"{self.DATASET_CONTACT}.{self.PERSON}",
                        "object_id": object_id,
                        "target": _role_target(mock_data.ROLE_POINT_OF_CONTACT),
                    }
                )

        return people, references

    def read_special_sections(self) -> dict:
        """Reads the five optional Special Sections modules into the tab's shape.

        Returns `{"values": {dotted_path: value}, "arrays": {path: entry}}`,
        `values` is the same flat dotted-path contract the Citation tab already
        uses, and `arrays` is `STORE_EXTENSIONS_ARRAYS`'s
        `{"row_ids": [...], "next_seq": n}` structure so repeated blocks render
        with the right number of rows. An absent module contributes nothing (no
        phantom rows, no empty keys).
        """
        root = self.root
        values: dict[str, str] = {}
        arrays: dict[str, dict] = {}

        def _read_block(container_tag: str, scalars, prefix: str = "") -> dict:
            el = root.find(_q(container_tag))
            if el is None:
                return {}
            found = {}
            for key, xml_path in scalars:
                text = _path_text(el, xml_path)
                if text:
                    found[f"{prefix}.{key}" if prefix else key] = text
            return found

        sediment = _read_block(self.SEDIMENT_STUDY, SEDIMENT_SCALARS)
        model_output = _read_block(self.MODEL_OUTPUT, MODEL_OUTPUT_SCALARS)
        # Physiological Response Study and Field Trial each carry a section-scoped
        # descriptor `name`, so their leaves land under their own prefix. The three
        # field names they share (experiment_description, site_description,
        # additional_details) are therefore distinct paths and BOTH modules import
        # in full, with nothing suppressed as ambiguous. Model Output's own
        # root-level `additional_details` is distinct from both.
        physiological = _read_block(
            self.PHYSIOLOGICAL_RESPONSE_STUDY,
            PHYSIOLOGICAL_SCALARS,
            prefix=self.PHYSIOLOGICAL_RESPONSE_STUDY,
        )
        field_trial = _read_block(self.FIELD_TRIAL, FIELD_TRIAL_SCALARS, prefix=self.FIELD_TRIAL)

        for block in (sediment, model_output, physiological, field_trial):
            values.update(block)

        # Biological Subjects: repeatable <subject> entries.
        subjects_el = root.find(_q(self.BIOLOGICAL_SUBJECTS))
        if subjects_el is not None:
            subjects = subjects_el.findall(_q(self.BIOLOGICAL_SUBJECT))
            for i, subject_el in enumerate(subjects):
                prefix = f"{self.BIOLOGICAL_SUBJECTS}.{i}"
                for name in (
                    "organism_description",
                    "species_identifier",
                    "life_stage",
                    "collection_location",
                ):
                    text = _path_text(subject_el, name)
                    if text:
                        values[f"{prefix}.{name}"] = text
                # The taxonomic system is the species_identifier's `type`
                # ATTRIBUTE in the XML; the descriptor gives it its own field.
                code_system = _path_attr(subject_el, "species_identifier", "type")
                if code_system:
                    values[f"{prefix}.taxonomic_code_system"] = code_system
            if subjects:
                arrays[self.BIOLOGICAL_SUBJECTS] = {
                    "row_ids": list(range(len(subjects))),
                    "next_seq": len(subjects),
                }

        # Field Trial permits: repeatable <permit> entries. The array lives under
        # the Field Trial section prefix, matching the descriptor's
        # `field_trial.permits` path.
        permits_path = f"{self.FIELD_TRIAL}.{self.PERMITS}"
        permits_el = _find(root, self.FIELD_TRIAL, self.PERMITS)
        if permits_el is not None:
            permits = permits_el.findall(_q(self.PERMIT))
            for i, permit_el in enumerate(permits):
                for key, xml_path in (
                    ("number", "number"),
                    ("document.uri", "document/uri"),
                    ("document.description", "document/description"),
                    ("permitting_authority", "permitting_authority"),
                ):
                    text = _path_text(permit_el, xml_path)
                    if text:
                        values[f"{permits_path}.{i}.{key}"] = text
            if permits:
                arrays[permits_path] = {
                    "row_ids": list(range(len(permits))),
                    "next_seq": len(permits),
                }

        return {"values": values, "arrays": arrays}

    def read_variables(self) -> tuple[list[dict], list[dict]]:
        """Reads every <variable> in document order.

        Returns `(variables, references)` where each variable is
        `{"xsi_type": str, "values": {dotted_path: value}}`, where `values` uses
        the same flat dotted-path contract the form engine renders from, and each
        reference is a `personSelect` pointer carrying the metadata path plus the
        `target` that says which variable value to rewrite once
        `import_identity` has normalized the investigator ids.

        The app-side `instance_id` is NOT assigned here: `create_document_dict`
        mints it with the Variables tab's own model helper.
        """
        root = self.root
        container = root.find(_q(self.VARIABLES_BY_TYPE))
        if container is None:
            container = root.find(_q(self.VARIABLES))
        if container is None:
            return [], []

        variables: list[dict] = []
        references: list[dict] = []
        for index, variable_el in enumerate(container.findall(_q(self.VARIABLE))):
            raw_type = (variable_el.get(self.XSI_TYPE) or "").strip()
            # Strip any namespace prefix ("oa:pH" -> "pH") before aliasing.
            raw_type = raw_type.split(":")[-1]
            xsi_type = self.XSI_TYPE_ALIASES.get(raw_type, raw_type)
            values = self.read_variable_values(variable_el)
            variables.append({"xsi_type": xsi_type, "values": values})
            for role in VARIABLE_RESEARCHERS:
                object_id = _path_attr(variable_el, role, "object_id")
                if object_id:
                    references.append(
                        {
                            "path": f"{self.VARIABLES}.{index}.{role}",
                            "object_id": object_id,
                            # Filled in with the minted instance_id by
                            # create_document_dict, which is where identity is assigned.
                            "target": {
                                "kind": "variable_value",
                                "variable_index": index,
                                "key": f"{role}.object_id",
                            },
                        }
                    )
        return variables, references

    def read_variable_values(self, variable_el: ET.Element) -> dict:
        """One <variable> element → the flat `{dotted_path: value}` the variable
        descriptors render from. Absent elements contribute no key at all."""
        values: dict = {}

        for key, xml_path in VARIABLE_SCALARS:
            text = _path_text(variable_el, xml_path)
            if text:
                values[key] = text
        for name in VARIABLE_TYPE_SCALARS:
            text = _path_text(variable_el, name)
            if text:
                values[name] = text

        # Variable abbreviations: <dataset_variable_names><term>… in the docx,
        # repeated <dataset_variable_name> elements in the sample records.
        # Computed here (ahead of standard_name.term below) since the "Full
        # variable name" selection needs these values to know which
        # <standard_name><term> is a duplicate short code, not the human name.
        names_el = variable_el.find(_q(self.DATASET_VARIABLE_NAMES))
        dataset_variable_names = (
            [_own_text(el) for el in names_el.findall(_q(self.TERM))]
            if names_el is not None
            else [_own_text(el) for el in variable_el.findall(_q(self.DATASET_VARIABLE_NAME))]
        )
        dataset_variable_names = [t for t in dataset_variable_names if t]
        for i, term in enumerate(dataset_variable_names):
            values[f"{self.DATASET_VARIABLE_NAMES}.{i}.{self.TERM}"] = term

        standard_name_term = _select_standard_name_term(variable_el, dataset_variable_names)
        if standard_name_term:
            values["standard_name.term"] = standard_name_term

        # Observation type: EVERY repeated <observation_type> element, in
        # document order, the same array-item shape (row.term) as
        # dataset_variable_names above, not a first-match scalar.
        obs_types = [_own_text(el) for el in variable_el.findall(_q("observation_type"))]
        obs_types = [t for t in obs_types if t]
        for i, obs_type in enumerate(obs_types):
            values[f"observation_types.{i}.term"] = obs_type

        # The <sampling type="discrete|continuous"> attribute populates the
        # visible root-level `discrete_or_continuous` field (std_observed/TA/pH/
        # DIC all expose it; the two CO2 types don't render it, so the key is
        # simply never read back for them, same as any other inapplicable
        # VARIABLE_TYPE_SCALARS entry).
        sampling_type = _path_attr(variable_el, "measured/sampling", "type")
        if sampling_type:
            values["discrete_or_continuous"] = sampling_type

        # The method reference is plain text in the docx and a nested
        # <reference><description> in the sample records; accept either.
        reference = _path_text(variable_el, "analysis/method/reference")
        if not reference:
            reference = _path_text(variable_el, "analysis/method/reference/description")
        if reference:
            values["analysis.method.reference"] = reference

        # A checkbox in the descriptor; only a recognizable yes/no is applied.
        # <reported_values_adjusted_to_crm> is a sibling of
        # <certified_reference_material> in the XML, and the descriptor now
        # stores it at the matching sibling dotted path.
        adjusted = _tri_state(
            _path_text(
                variable_el,
                "analysis/analyzing_instrument/calibration/reported_values_adjusted_to_crm",
            )
        )
        if adjusted is not None:
            values["analysis.analyzing_instrument.calibration.reported_values_adjusted_to_crm"] = (
                adjusted
            )

        # CO2 types only: <wmo_traceable> lives inside <standard_gases> (a
        # sibling of the repeatable <gas> rows), matching the descriptor's
        # `analysis.gas_detector.calibration.standard_gases.wmo_traceable`.
        # Absent for every other type, so this is a no-op there.
        wmo_traceable = _tri_state(
            _path_text(
                variable_el, "analysis/gas_detector/calibration/standard_gases/wmo_traceable"
            )
        )
        if wmo_traceable is not None:
            values["analysis.gas_detector.calibration.standard_gases.wmo_traceable"] = wmo_traceable

        # Repeated <additional_information> blocks share one textarea; joined so
        # nothing is dropped.
        extra = [_own_text(el) for el in variable_el.findall(_q(self.ADDITIONAL_INFORMATION))]
        extra = [text for text in extra if text]
        if extra:
            values[self.ADDITIONAL_INFORMATION] = "\n".join(extra)

        # Calibration history rows.
        history_el = _find(variable_el, *self.CALIBRATION_HISTORY_PATH.split("/"))
        if history_el is not None:
            base = "analysis.analyzing_instrument.calibration.calibration_history"
            for i, entry_el in enumerate(history_el.findall(_q(self.CALIBRATION))):
                for name in ("description", "date", "location"):
                    text = _path_text(entry_el, name)
                    if text:
                        values[f"{base}.{i}.{name}"] = text

        # Researcher role/comment (the object_id itself is remapped later, via
        # the reference `target` read_variables registers).
        for role in VARIABLE_RESEARCHERS:
            for name in ("role", "comment"):
                text = _path_text(variable_el, f"{role}/{name}")
                if text:
                    values[f"{role}.{name}"] = text

        return values

    def read_citation(self) -> dict:
        """Reads the dataset-level Citation/Dataset-Information fields into a
        FLAT dict of dotted-path keys matching descriptors/citation.py's field
        names (e.g. "data_coverage.temporal_extents.start_date",
        "expocodes.0.expocode"). Omits any key whose source element is absent
        or empty/whitespace-only. All values are left as strings, since the form
        engine's number inputs accept string values, so bounds/depths are not
        cast to float here.
        """
        root = self.root
        citation: dict[str, str] = {}

        def _set(key: str, value: str) -> None:
            if value:
                citation[key] = value

        # --- Scalar top-level fields. ---
        _set(self.DATASET_TITLE, _text(root, self.DATASET_TITLE))
        _set(self.DATASET_DESCRIPTION, _text(root, self.DATASET_DESCRIPTION))
        _set(self.DATASET_PURPOSE, _text(root, self.DATASET_PURPOSE))
        _set(self.DOI, _text(root, self.DOI))
        _set(self.SUPPLEMENTAL_INFORMATION, _text(root, self.SUPPLEMENTAL_INFORMATION))

        # data_license: the `type` ATTRIBUTE, not the element text.
        license_el = root.find(_q(self.DATA_LICENSE))
        if license_el is not None:
            _set(self.DATA_LICENSE, (license_el.get("type") or "").strip())

        # Dataset classification: case-only sample spellings (e.g.
        # "Individual Data Collection") are normalized to the exact select
        # option the descriptor offers.
        _set(
            self.DATASET_TYPE,
            _normalize_option(_text(root, self.DATASET_TYPE), DATASET_TYPE_OPTIONS),
        )
        _set(
            self.DATASET_DATA_TYPE,
            _normalize_option(_text(root, self.DATASET_DATA_TYPE), DATASET_DATA_TYPE_OPTIONS),
        )
        # <mcdr>true|false</mcdr> -> the select's exact "true"/"false" string
        # values. `is not None` (never truthiness) so a literal "false" is
        # preserved rather than treated as absent.
        mcdr_bool = _tri_state(_text(root, self.MCDR))
        if mcdr_bool is not None:
            citation[self.MCDR] = "true" if mcdr_bool else "false"

        # Default QC flagging scheme: the schema's reference_or_description
        # shape (<default_qc_flagging_scheme><description>…</description>…>),
        # with a direct-text fallback accepted defensively.
        qc_scheme_el = root.find(_q(self.DEFAULT_QC_FLAGGING_SCHEME))
        if qc_scheme_el is not None:
            qc_scheme_text = _text(qc_scheme_el, "description") or _own_text(qc_scheme_el)
            _set(f"{self.DEFAULT_QC_FLAGGING_SCHEME}.description", qc_scheme_text)
        _set(
            self.DEFAULT_MISSING_VALUE_INDICATOR, _text(root, self.DEFAULT_MISSING_VALUE_INDICATOR)
        )

        # --- Time & location (data_coverage). ---
        data_coverage_el = root.find(_q("data_coverage"))
        temporal_el = _find(data_coverage_el, "temporal_extents")
        _set(self.KEY_START_DATE, _text(temporal_el, "start_date"))
        _set(self.KEY_END_DATE, _text(temporal_el, "end_date"))

        bounds_el = _find(data_coverage_el, "geospatial_extents", "bounds")
        _set(self.KEY_WESTERN_BOUND, _text(bounds_el, "western_bound"))
        _set(self.KEY_EASTERN_BOUND, _text(bounds_el, "eastern_bound"))
        _set(self.KEY_NORTHERN_BOUND, _text(bounds_el, "northern_bound"))
        _set(self.KEY_SOUTHERN_BOUND, _text(bounds_el, "southern_bound"))

        depth_el = _find(data_coverage_el, "depth_extents")
        _set(self.KEY_MIN_DEPTH, _text(depth_el, "min_depth"))
        _set(self.KEY_MAX_DEPTH, _text(depth_el, "max_depth"))

        # --- Repeatable elements, each peeled out then flattened into
        # "{prefix}.{i}.{child}" keys. ---
        self._flatten_array(
            citation,
            self.EXPOCODES,
            self.peel_out_repeated(
                root.find(_q(self.EXPOCODES)),
                self.EXPOCODE,
                lambda el: {self.EXPOCODE: _own_text(el)},
            ),
        )
        self._flatten_array(
            citation,
            self.CRUISE_IDS,
            self.peel_out_repeated(
                root.find(_q(self.CRUISE_IDS)),
                self.CRUISE_ID,
                lambda el: {self.CRUISE_ID: _own_text(el)},
            ),
        )
        self._flatten_array(
            citation,
            self.SECTIONS,
            self.peel_out_repeated(
                root.find(_q(self.SECTIONS)),
                self.SECTION,
                lambda el: {self.SECTION: _own_text(el)},
            ),
        )
        self._flatten_array(
            citation,
            self.KEYWORDS,
            self.peel_out_repeated(
                root.find(_q(self.KEYWORDS)),
                self.KEYWORD,
                lambda el: {self.KEYWORD: _own_text(el)},
            ),
        )
        self._flatten_array(
            citation,
            self.GEOGRAPHIC_NAMES,
            self.peel_out_repeated(
                root.find(_q(self.GEOGRAPHIC_NAMES)),
                self.GEOGRAPHIC_NAME_ITEM,
                lambda el: {
                    "term": _text(el, "term"),
                    "uri": _text(el, "uri"),
                    "description": _text(el, "description"),
                },
            ),
        )
        self._flatten_array(
            citation,
            self.PLATFORMS,
            self.peel_out_repeated(
                root.find(_q(self.PLATFORMS)),
                self.PLATFORM,
                lambda el: {
                    "name": _text(el, "name"),
                    "identifier": _text(el, "identifier"),
                    "type": _text(el, "type"),
                    "owner": _text(el, "owner"),
                    "country.term": _text(el.find(_q("country")), "term"),
                },
            ),
        )
        self._flatten_array(
            citation,
            self.FUNDING_SOURCE,
            self.peel_out_repeated(
                root.find(_q(self.FUNDING)),
                self.FUNDING_SOURCE,
                lambda el: {
                    "funding_agency.name": _text(_find(el, "funding_agency"), "name"),
                    "funding_agency.uri": _text(_find(el, "funding_agency"), "uri"),
                    "funding_agency.country.term": _text(
                        _find(el, "funding_agency", "country"), "term"
                    ),
                    "project_title": _text(el, "project_title"),
                    "project_identifier": _text(el, "project_identifier"),
                    "project_duration.start_date": _text(
                        _find(el, "project_duration"), "start_date"
                    ),
                    "project_duration.end_date": _text(_find(el, "project_duration"), "end_date"),
                },
            ),
        )
        self._flatten_array(
            citation,
            self.PUBLICATIONS,
            self.peel_out_repeated(
                root.find(_q(self.PUBLICATIONS)),
                self.PUBLICATION,
                lambda el: {"description": _text(el, "description")},
            ),
        )
        self._flatten_array(
            citation,
            self.RESEARCH_PROJECTS,
            self.peel_out_repeated(
                root.find(_q(self.RESEARCH_PROJECTS)),
                self.RESEARCH_PROJECT,
                lambda el: {"title": _text(el, "title")},
            ),
        )
        # related_datasets/dataset/reference doesn't line up 1:1 with the
        # descriptor's own description/doi fields, a best-effort approximation:
        # the reference's `name` child -> description, `link` child -> doi.
        self._flatten_array(
            citation,
            self.RELATED_DATASETS,
            self.peel_out_repeated(
                root.find(_q(self.RELATED_DATASETS)),
                self.RELATED_DATASET_ITEM,
                lambda el: {
                    "description": _text(_find(el, "reference"), "name"),
                    "doi": _text(_find(el, "reference"), "link"),
                },
            ),
        )

        return citation

    def peel_out_repeated(self, parent: ET.Element | None, item_tag: str, mapper) -> list[dict]:
        """
        Finds every `item_tag` child of `parent` and maps each through `mapper`
        into a dict. Returns [] if `parent` is None or has no matching children.

        This is the XML analogue of `peel_out_required_var_attrs`: pull a
        known repeatable shape out of the raw tree into a clean list of dicts,
        one per occurrence, instead of hand-rolling the loop at each call site.

            parent:     The container element (e.g. <expocodes>), or None.
            item_tag:   The repeated child's local tag name (e.g. "expocode").
            mapper:     Callable(item_element) -> dict of extracted fields.
        """
        if parent is None:
            return []
        return [mapper(el) for el in parent.findall(_q(item_tag))]

    def _flatten_array(self, citation: dict, prefix: str, items: list[dict]) -> None:
        """Flattens a peel_out_repeated() list into "{prefix}.{i}.{child}" keys
        on `citation`, skipping any child value that's empty/whitespace-only."""
        for i, item in enumerate(items):
            for child, value in item.items():
                if value:
                    citation[f"{prefix}.{i}.{child}"] = value


def parse_ocads_document(xml_str: str) -> dict | None:
    """Parse an OCADS v4.9 XML string into a document dict.

    Returns None if the XML doesn't parse, or isn't a recognizable
    dataset_metadata document. On success returns the shape documented in
    `OcadsXmlParser.create_document_dict`.
    """
    return OcadsXmlParser(xml_str).document


def _normalize_accession(accn: str) -> str:
    accn = (accn or "").strip()
    if accn.isdigit():
        return accn.zfill(7)
    return accn


def fetch_xml_by_accession(accn: str) -> str | None:
    """Look up an OCADS XML record by NCEI accession number.

    Normalizes accn (strip whitespace; zero-pads purely-numeric input to 7
    digits). A small canned map wins for the offline demo; anything else
    attempts a real fetch via urllib. Never raises; returns None on any
    failure so the caller can show "not found".
    """
    accn = _normalize_accession(accn)
    if not accn:
        return None

    sample_file = _MOCK_ACCESSIONS.get(accn)
    if sample_file:
        return _load_sample(sample_file)

    url = NCEI_XML_BASE_URL.format(accn=accn)
    req = urllib.request.Request(
        url, headers={"Accept": "application/xml", "User-Agent": "sdis-metaeditor"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return None


def _normalize_doi(doi: str) -> str:
    doi = (doi or "").strip()
    for prefix in ("https://doi.org/", "http://dx.doi.org/", "doi.org/"):
        if doi.lower().startswith(prefix):
            doi = doi[len(prefix) :]
            break
    return doi


def fetch_xml_by_doi(doi: str) -> str | None:
    """Look up an OCADS XML record by DOI.

    Normalizes doi (strips a leading doi.org/dx.doi.org URL prefix, case-
    insensitive). A small canned map wins for the offline demo.

    # TODO(patrick): DOI -> XML resolution path is not yet defined; a DOI
    # resolves to a landing page, not directly to the XML file. Coordinate on
    # how/whether NCEI exposes this before attempting a real network fetch here.
    """
    doi = _normalize_doi(doi)
    if not doi:
        return None

    sample_file = _MOCK_DOIS.get(doi)
    if sample_file:
        return _load_sample(sample_file)

    return None


def import_metadata_from_xml(xml_str: str) -> import_identity.NormalizedImport:
    """The single call site UI callbacks should use: parse, then normalize.

    Every dataset-loading path (upload, DOI, NCEI accession) goes through here,
    so investigator identities and their references are repaired in exactly one
    place. Returns a `NormalizedImport`: `.ok` means `.document` is ready to
    apply wholesale; otherwise `.problems` says which reference couldn't be
    resolved and the caller must leave the current dataset untouched.

    Kept separate from the parser so a future swap to a real backend endpoint
    (POST the XML, get back the same parsed dict) only touches this function.
    """
    return import_identity.normalize_document(parse_ocads_document(xml_str))
