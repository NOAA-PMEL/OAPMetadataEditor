"""Dataset import: parses OCADS XML metadata records into the app's document
shape, and fetches those records by DOI or NCEI accession.

Two input generations are supported, and which one a file is comes from its
STRUCTURE, never its name (see `detect_profile`):

- finalized v4.9 (submission or archival), the format `shared/xml_serializer.py`
  writes;
- the legacy records the app already imported (newxml1/newxml2), plus the
  older LQ variables-only and all-except-variables exports.

`read_xml` normalizes a legacy namespace onto v4.9 once, up front, so each
`read_*` method addresses elements in exactly one namespace and accepts both
generations' spellings inline rather than through a second parser. An
unrecognized structure is REFUSED (the caller reports it) instead of scraped.
Legacy shapes are read, never written back: there is no legacy serializer.

This is a backend-swappable seam, the same pattern as `orcid_service.lookup`:
everything the UI needs funnels through `import_metadata_from_xml` (parse) plus
`fetch_xml_by_accession` and `fetch_xml_by_doi` (locate). Accession lookup makes a
best-effort real fetch via stdlib `urllib`; there are no canned sample records,
and DOI-to-XML resolution is not implemented. When a real "import from
accession/DOI" endpoint exists, only the two `fetch_xml_by_*` functions, and
eventually `OcadsXmlParser` if parsing moves server-side, need to change; call
sites stay the same.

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
from xml.etree import ElementTree as ET

# The Variables tab's own pure model, imported so an imported variable's
# `instance_id` comes from the same helper manual "Add variable" uses, rather
# than this module inventing a second identity format. `sections/variables/
# model.py` has no imports of its own, so this can't cycle back here.
from backend_dash.models import variables as variables_model

from backend_dash.descriptors.variable_types import editor_type_for_schema_type

from backend_dash.domain import provenance
from backend_dash.domain import reference_fields, scalar_formats
from backend_dash.services import import_identity
from backend_dash.domain.value_units import (
    UNITS_DEGREES_C,
    UNITS_LITERS_PER_MINUTE,
    UNITS_METERS,
    unit_path,
)
from backend_dash.domain import mock_data, organization_fields, reference_integrity, submission

NS = "https://ncei.noaa.gov/ocads/v4.9"

# Namespaces an incoming record may declare. v4.9 is the only one WRITTEN; the
# v4.6-era namespace and a namespace-less document are accepted on import and
# rewritten onto v4.9 (see OcadsXmlParser.read_xml), so the legacy reference
# records still load without a second set of element lookups.
LEGACY_NS = "https://ncei.noaa.gov/ocads/v4.6"
ACCEPTED_NAMESPACES = (NS, LEGACY_NS, "")

# Structural input profiles. Detection reads the DOCUMENT SHAPE, never the
# filename, and an unrecognized shape is refused rather than scraped.
PROFILE_FINAL = "final_v49"  # finalized submission or archival record
PROFILE_LEGACY_COMBINED = "legacy_combined"  # newxml1 / newxml2 era
PROFILE_LEGACY_DATASET = "legacy_dataset"  # LQ_All_except_variables era
PROFILE_LEGACY_VARIABLES = "legacy_variables"  # LQ_Variables era
PROFILE_UNKNOWN = "unknown"

# TODO(patrick): confirm the real v4.9 web-accessible folder base URL. This is
# carried over from the legacy (pre-v4.9) accession-XML pattern and is unverified
# for the new schema.
NCEI_XML_BASE_URL = "https://www.ncei.noaa.gov/data/oceans/ncei/ocads/metadata/xml/{accn}.xml"


def _q(tag: str) -> str:
    """Namespace-qualify a local tag name for ElementTree lookups."""
    return f"{{{NS}}}{tag}"


def _retag_namespace(root: ET.Element, source_ns: str) -> None:
    """Rewrite every element in `root` from `source_ns` onto the v4.9 namespace.

    In place, so one legacy document is normalized once at parse time instead of
    every read_* method carrying a second set of qualified names. Elements in an
    unrelated namespace (xsi attributes are attributes, not elements) are left
    alone.
    """
    prefix = f"{{{source_ns}}}" if source_ns else ""
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if prefix:
            if el.tag.startswith(prefix):
                el.tag = _q(el.tag[len(prefix) :])
        elif "}" not in el.tag:
            el.tag = _q(el.tag)


def detect_profile(root: ET.Element | None) -> str:
    """Which input profile `root` is, decided from its STRUCTURE.

    Called after `read_xml` has normalized the namespace, so this only has to
    look at which elements a document does and does not carry:

    - a <variables_by_type> root is the legacy variables-only export;
    - the collections and wrappers only the finalized schema defines
      (<organizations>, <instruments>, <initial_submission>, <revision>,
      <archival_info>) or
      a person carrying <contact_info> mark a finalized v4.9 record;
    - a record with people or a dataset title but no <variables> is the legacy
      all-except-variables export;
    - anything else that still has people or a dataset title is the legacy
      combined record the app already imports.

    A <dataset_metadata> root with none of those markers resolves to
    PROFILE_UNKNOWN, and the caller refuses it instead of best-effort scraping.
    """
    if root is None:
        return PROFILE_UNKNOWN
    if root.tag == _q("variables_by_type"):
        return PROFILE_LEGACY_VARIABLES

    for tag in ("organizations", "instruments", "initial_submission", "revision", "archival_info"):
        if root.find(_q(tag)) is not None:
            return PROFILE_FINAL
    if _find(root, "people", "person", "contact_info") is not None:
        return PROFILE_FINAL

    has_people = root.find(_q("people")) is not None
    has_title = root.find(_q("dataset_title")) is not None
    has_variables = root.find(_q("variables")) is not None
    if not (has_people or has_title):
        return PROFILE_UNKNOWN
    return PROFILE_LEGACY_COMBINED if has_variables else PROFILE_LEGACY_DATASET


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


def _path_text(parent: ET.Element | None, path: str) -> str:
    """Text of the element at a "/"-separated path below `parent` ("" if absent)."""
    return _own_text(_find(parent, *path.split("/")))


def _path_attr(parent: ET.Element | None, path: str, attr: str) -> str:
    """An attribute of the element at a "/"-separated path below `parent`."""
    el = _find(parent, *path.split("/"))
    return (el.get(attr) or "").strip() if el is not None else ""


# A yes/no XML text as a bool, or None when it isn't a recognizable yes/no (the
# field is then left unpopulated rather than guessed at). Lives in
# scalar_formats so the Variables tab's capture parses a three-state boolean
# select through the very same rules.
_tri_state = scalar_formats.parse_optional_bool


# Exact schema option spellings for the two new Dataset classification
# selects (descriptors/citation.py), used to normalize case-only sample
# spellings (e.g. "Individual Data Collection") to the option the
# select actually offers.
DATASET_TYPE_OPTIONS = ("Individual data collection", "Data compilation", "Gridded product")
DATASET_DATA_TYPE_OPTIONS = ("Natural", "Manipulated", "Model Output", "Social")
# calibration_location (calibration.xsd) is a closed, UPPERCASE, three-value
# enumeration. A case-only legacy spelling ("Factory", "factory") normalizes to
# it; anything else is left exactly as imported so the existing select-option
# validation check (shared/validation.py's `_check_leaf`) reports it rather than
# this module silently guessing or discarding it.
CALIBRATION_LOCATION_OPTIONS = ("FACTORY", "LAB", "FIELD")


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
# RIGHT is the "/"-separated element path under <variable>.
#
# Element names, nesting AND ORDER come from the finalized OCADS v4.9 bundle:
# designref/xmlxsdfiles/{variables,variable_fields,instrumentation,calibration}.xsd
# plus the finalized OCADS_XML_Schema_v4.9-submission.xml example. The tables are
# split into ORDERED groups because `shared/xml_serializer.py` walks them in order
# to place each leaf in its schema-sequence position, while the importer reads
# them as plain (key, path) pairs where order is irrelevant. One table, both
# directions, so a field the importer reads is a field the writer writes back.
VARIABLE_UNITS_SCALARS = (
    # <units> and <ph_scale> occupy the same slot in the schema (a choice); a pH
    # variable renders ph_scale instead of units.
    ("units", "units"),
)

# common_var_additional_fields, minus the two person references and minus the
# repeatable <observation_type> (handled separately).
VARIABLE_QUALITY_SCALARS = (
    # missing_value_indicator, then (qc_flagging_scheme: reference/description
    # editing deferred), then qc_flag_variable, then the rest in XSD order.
    ("missing_value_indicator", "missing_value_indicator"),
    ("qc_flag_variable", "qc_flag_variable"),
    ("qc_steps_taken", "qc_steps_taken"),
    ("appropriate_use_quality", "appropriate_use_quality"),
    ("overall_uncertainty.value", "overall_uncertainty/value"),
    ("overall_uncertainty.uncertainty_description", "overall_uncertainty/uncertainty_description"),
    ("additional_information", "additional_information"),
)

# <measured> (measured_var_info): collection_method, collection_instrument_type,
# then <sampling type="...">.
VARIABLE_MEASURED_SCALARS = (
    ("measured.collection_method", "measured/collection_method"),
    ("measured.collection_instrument_type", "measured/collection_instrument_type"),
)
# Discrete sampling: <sample_storage> then <field_replicate_info>.
VARIABLE_SAMPLING_SCALARS = (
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
    ("measured.sampling.field_replicate_info", "measured/sampling/field_replicate_info"),
)
# Continuous sampling: <intake> instead of the discrete pair above.
VARIABLE_INTAKE_SCALARS = (
    ("measured.sampling.intake.location", "measured/sampling/intake/location"),
    ("measured.sampling.intake.depth", "measured/sampling/intake/depth"),
)

# <sample_preservation> is a VARIABLE-level element in the finalized schema
# (DIC_measured / TA_measured), not a child of <measured><sampling>; the
# finalized example comments it out of <sampling> explicitly. The descriptor
# keeps its historical dotted path, only the XML path moved.
VARIABLE_PRESERVATION_SCALARS = (
    ("measured.sampling.sample_preservation.preservative", "sample_preservation/preservative"),
    ("measured.sampling.sample_preservation.volume", "sample_preservation/volume"),
    (
        "measured.sampling.sample_preservation.correction_description",
        "sample_preservation/correction_description",
    ),
)

# <calculated> (calculated_var_info): <sampling type="..."/> then <calculation>.
VARIABLE_CALCULATED_SCALARS = (
    (
        "calculated.calculation.calculation_method.reference.description",
        "calculated/calculation/calculation_method/reference/citation",
    ),
    (
        "calculated.calculation.calculation_method.description",
        "calculated/calculation/calculation_method/description",
    ),
)

# base_instrument, RELATIVE to one instrument element. The serializer supplies
# the dotted prefix ("analysis.analyzing_instrument", "analysis.gas_detector",
# "eq_pressure_measurement.sensor", ...) and writes these in THIS order.
INSTRUMENT_SCALARS = (
    ("type", "type"),
    ("manufacturer", "manufacturer"),
    ("model", "model"),
    ("serial", "serial"),
    ("description", "description"),
    ("accuracy", "accuracy"),
    ("precision", "precision"),
)

# basic_calibration_info: the head every calibration flavour shares. The
# repeatable <calibration_history> sits between <frequency> and
# <calibration_certificate_info> and is written separately.
CALIBRATION_HEAD_SCALARS = (
    ("calibration.description", "calibration/description"),
    ("calibration.method_reference.description", "calibration/method_reference/description"),
    ("calibration.frequency", "calibration/frequency"),
)
CALIBRATION_CERTIFICATE_SCALARS = (
    ("calibration.calibration_certificate_info", "calibration/calibration_certificate_info"),
)
# crm_calibration tail (standard_calibration == crm_calibration).
CALIBRATION_CRM_SCALARS = (
    (
        "calibration.certified_reference_material.manufacturer",
        "calibration/certified_reference_material/manufacturer",
    ),
    (
        "calibration.certified_reference_material.batch_number",
        "calibration/certified_reference_material/batch_number",
    ),
)
# pH_calibration tail. <ph_standards> is repeatable and written separately.
CALIBRATION_PH_DYE_SCALARS = (
    ("calibration.pH_indicator_dye.type", "calibration/indicator_dye_information/dye_type"),
    (
        "calibration.pH_indicator_dye.manufacturer",
        "calibration/indicator_dye_information/manufacturer",
    ),
    (
        "calibration.pH_indicator_dye.unpurified_correction",
        "calibration/indicator_dye_information/correction_for_unpurified_dye/description",
    ),
    (
        "calibration.pH_indicator_dye.dye_correction_method",
        "calibration/indicator_dye_information/correction_for_unpurified_dye/method/description",
    ),
)
CALIBRATION_PH_TEMPERATURE_SCALARS = (
    ("calibration.temperature_calibration", "calibration/calibration_temperature"),
)
# co2_calibration tail. <standard_gases><gas> rows are written separately.
CALIBRATION_CO2_TEMPERATURE_SCALARS = (
    ("calibration.calibration_temperature", "calibration/calibration_temperature"),
)
# Standard-gas row leaves, relative to one <gas>.
STANDARD_GAS_SCALARS = (
    ("manufacturer", "manufacturer"),
    ("concentration", "concentration"),
    ("uncertainty", "uncertainty"),
)

# analysis_common: what follows the instrument inside <analysis>. NOTE the
# element is <analysis_method>, not <method>; the descriptor keeps `analysis.method`.
ANALYSIS_TAIL_SCALARS = (
    ("analysis.method.description", "analysis/analysis_method/description"),
    ("analysis.method.reference", "analysis/analysis_method/reference/citation"),
    ("analysis.deviations_from_method", "analysis/deviations_from_method"),
    (
        "analysis.sensor_data_conversion.conversion_calculation_method",
        "analysis/sensor_data_conversion/conversion_calculation_method",
    ),
    (
        "analysis.sensor_data_conversion.conversion_software.package_name",
        "analysis/sensor_data_conversion/conversion_software/package_name",
    ),
    (
        "analysis.sensor_data_conversion.conversion_software.version",
        "analysis/sensor_data_conversion/conversion_software/version",
    ),
)

# co2_continuous_variable only: <equilibrator>, the three <sensor_measurement>
# blocks and <atm_co2>, in schema order.
EQUILIBRATOR_SCALARS = (
    ("equilibrator.type", "equilibrator/type"),
    ("equilibrator.volume", "equilibrator/volume"),
    ("equilibrator.gas_flow_rate", "equilibrator/gas_flow_rate"),
    ("equilibrator.water_flow_rate", "equilibrator/water_flow_rate"),
)
# sensor_measurement: <sensor> (a standard_instrument), sensor_location, comments.
SENSOR_MEASUREMENT_BLOCKS = (
    "eq_pressure_measurement",
    "eq_temperature_measurement",
    "atm_pressure_measurement",
)
# Every inline instrument element a variable can carry, as (dotted prefix,
# element path). The ONE declaration the scalar tables below expand from and
# that read_variable_values reads the instrument's own @object_id through, so
# an instrument location is never spelled in two places.
ANALYZING_INSTRUMENT_ELEMENT = ("analysis.analyzing_instrument", "analysis/analyzing_instrument")
GAS_DETECTOR_ELEMENT = ("analysis.gas_detector", "analysis/gas_detector")
SENSOR_ELEMENTS = tuple(
    (f"{block}.sensor", f"{block}/sensor") for block in SENSOR_MEASUREMENT_BLOCKS
)
INSTRUMENT_ELEMENTS = (ANALYZING_INSTRUMENT_ELEMENT, GAS_DETECTOR_ELEMENT) + SENSOR_ELEMENTS
ATM_CO2_SCALARS = (
    ("atm_co2.location", "atm_co2/location"),
    ("atm_co2.height", "atm_co2/height"),
    ("atm_co2.drying_method", "atm_co2/drying_method"),
    ("atm_co2.measurement_interval", "atm_co2/measurement_interval"),
)

# --- Quantities ----------------------------------------------------------------
# Which mapped leaves are dimensioned_quantity / measured_value with an EDITABLE
# `units` attribute (stored beside the value at `unit_path(key)`), and which
# carry a unit the schema FIXES (shown as a label, checked on import, written as
# a constant). Declared once here, next to the mapping groups, and derived onto
# the concrete instruments through INSTRUMENT_ELEMENTS rather than listing every
# instrument's path by hand. `shared/xml_serializer.py` writes the same pairs
# through its `_unit_attrs`, so both directions read one declaration.
INSTRUMENT_QUANTITY_FIELDS = ("accuracy", "precision")
STANDARD_GAS_QUANTITY_FIELDS = ("concentration", "uncertainty")
EDITABLE_UNIT_KEYS = frozenset(
    {"overall_uncertainty.value", "equilibrator.volume"}
    | {
        f"{prefix}.{field}"
        for prefix, _path in INSTRUMENT_ELEMENTS
        for field in INSTRUMENT_QUANTITY_FIELDS
    }
)
# Type-specific quantities among VARIABLE_TYPE_SCALARS: the discrete pCO2
# measurement_temperature is measured_value (units attribute); pH's element of
# the same name is a plain xs:string and never carries one.
EDITABLE_UNIT_TYPE_SCALARS = {"co2_discrete_variable": ("measurement_temperature",)}
# Repeatable-row quantities, by array path.
ARRAY_QUANTITY_FIELDS = {
    "analysis.gas_detector.calibration.standard_gases.gases": STANDARD_GAS_QUANTITY_FIELDS,
}
# Schema-fixed units on variable leaves: depth_m/altitude_m, flow_rate,
# degrees_c. A supplied unit that DISAGREES is an import problem (the editor
# shows the fixed label and would otherwise relabel the number silently).
FIXED_UNIT_KEYS = {
    "measured.sampling.intake.depth": UNITS_METERS,
    "atm_co2.height": UNITS_METERS,
    "equilibrator.gas_flow_rate": UNITS_LITERS_PER_MINUTE,
    "equilibrator.water_flow_rate": UNITS_LITERS_PER_MINUTE,
    f"{ANALYZING_INSTRUMENT_ELEMENT[0]}.{CALIBRATION_PH_TEMPERATURE_SCALARS[0][0]}": UNITS_DEGREES_C,
    f"{GAS_DETECTOR_ELEMENT[0]}.{CALIBRATION_CO2_TEMPERATURE_SCALARS[0][0]}": UNITS_DEGREES_C,
}
# The same rule for the dataset-level and Special Sections depth_m leaves.
CITATION_FIXED_UNIT_KEYS = {
    "data_coverage.depth_extents.min_depth": UNITS_METERS,
    "data_coverage.depth_extents.max_depth": UNITS_METERS,
}
SPECIAL_FIXED_UNIT_KEYS = {"field_trial.dosing_depth": UNITS_METERS}


def instrument_pairs(prefix: str, tag_path: str, tables) -> tuple:
    """Expand relative instrument/calibration tables onto ONE concrete instrument,
    e.g. ("type", "type") -> ("analysis.gas_detector.type",
    "analysis/gas_detector/type"). Used to build the flat import table below and
    by the serializer to write one instrument in schema order."""
    out = []
    for table in tables:
        for key, path in table:
            out.append((f"{prefix}.{key}", f"{tag_path}/{path}"))
    return tuple(out)


_STD_INSTRUMENT = instrument_pairs(
    *ANALYZING_INSTRUMENT_ELEMENT,
    (
        INSTRUMENT_SCALARS,
        CALIBRATION_HEAD_SCALARS,
        CALIBRATION_CERTIFICATE_SCALARS,
        CALIBRATION_CRM_SCALARS,
        CALIBRATION_PH_DYE_SCALARS,
        CALIBRATION_PH_TEMPERATURE_SCALARS,
    ),
)
_CO2_DETECTOR = instrument_pairs(
    *GAS_DETECTOR_ELEMENT,
    (
        INSTRUMENT_SCALARS,
        (("measurement_frequency", "measurement_frequency"),),
        CALIBRATION_HEAD_SCALARS,
        CALIBRATION_CERTIFICATE_SCALARS,
        CALIBRATION_CO2_TEMPERATURE_SCALARS,
    ),
)
_SENSOR_BLOCKS = tuple(
    pair
    for (block, (sensor_prefix, sensor_path)) in zip(SENSOR_MEASUREMENT_BLOCKS, SENSOR_ELEMENTS)
    for pair in (
        instrument_pairs(
            sensor_prefix,
            sensor_path,
            (INSTRUMENT_SCALARS, CALIBRATION_HEAD_SCALARS),
        )
        + (
            (f"{block}.sensor_location", f"{block}/sensor_location"),
            (f"{block}.comments", f"{block}/comments"),
        )
    )
)

# The flat table the importer walks. Concatenation of the ordered groups above,
# so a variable leaf's element path is declared in exactly one place.
VARIABLE_SCALARS = (
    VARIABLE_UNITS_SCALARS
    + VARIABLE_QUALITY_SCALARS
    + VARIABLE_MEASURED_SCALARS
    + VARIABLE_SAMPLING_SCALARS
    + VARIABLE_INTAKE_SCALARS
    + VARIABLE_PRESERVATION_SCALARS
    + VARIABLE_CALCULATED_SCALARS
    + _STD_INSTRUMENT
    + _CO2_DETECTOR
    + ANALYSIS_TAIL_SCALARS
    + EQUILIBRATOR_SCALARS
    + _SENSOR_BLOCKS
    + ATM_CO2_SCALARS
)

# Pre-v4.9 element paths accepted on IMPORT only, never written back. A legacy
# path is read only when the confirmed path above produced nothing.
LEGACY_VARIABLE_SCALARS = (
    ("analysis.method.description", "analysis/method/description"),
    ("analysis.method.reference", "analysis/method/reference"),
    ("analysis.method.reference", "analysis/method/reference/description"),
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
        "calculated.calculation.calculation_method.reference.description",
        "calculated/calculation/calculation_method/reference/description",
    ),
    # The v4.6-era <calibration><type> the finalized schema dropped: still read
    # so an imported record keeps the value the editor still renders.
    (
        "analysis.analyzing_instrument.calibration.type",
        "analysis/analyzing_instrument/calibration/type",
    ),
    ("analysis.gas_detector.calibration.type", "analysis/gas_detector/calibration/type"),
)

# Repeatable groups inside one <variable>: (dotted array path, container element
# path, repeated child tag, ordered row leaves). Shared by both directions.
VARIABLE_ARRAYS = (
    (
        "analysis.analyzing_instrument.calibration.calibration_history",
        "analysis/analyzing_instrument/calibration/calibration_history",
        "calibration",
        (("date", "date"), ("location", "location"), ("description", "description")),
    ),
    (
        "analysis.analyzing_instrument.calibration.pH_standards",
        "analysis/analyzing_instrument/calibration/ph_standards",
        "standard",
        (("value", "value"),),
    ),
    (
        "analysis.gas_detector.calibration.calibration_history",
        "analysis/gas_detector/calibration/calibration_history",
        "calibration",
        (("date", "date"), ("location", "location"), ("description", "description")),
    ),
    (
        "analysis.gas_detector.calibration.standard_gases.gases",
        "analysis/gas_detector/calibration/standard_gases",
        "gas",
        STANDARD_GAS_SCALARS,
    ),
)

# Boolean-valued variable leaves: (dotted path, element path). Held as a
# checkbox/select in the editor, written as the schema's "true"/"false".
VARIABLE_BOOLEANS = (
    (
        "analysis.analyzing_instrument.calibration.reported_values_adjusted_to_crm",
        "analysis/analyzing_instrument/calibration/reported_values_adjusted_to_crm",
    ),
    (
        "analysis.analyzing_instrument.calibration.pH_indicator_dye.purified",
        "analysis/analyzing_instrument/calibration/indicator_dye_information/purified",
    ),
    (
        "analysis.gas_detector.calibration.standard_gases.wmo_traceable",
        "analysis/gas_detector/calibration/standard_gases/wmo_traceable",
    ),
    ("equilibrator.vented", "equilibrator/vented"),
)

# Repeatable dataset identifier lists: (array path, container tag, item tag,
# row leaf key). One declaration for both directions: `read_citation` peels each
# out and `xml_serializer._write_identifier_arrays` writes them back.
IDENTIFIER_ARRAYS = (
    ("expocodes", "expocodes", "expocode", "expocode"),
    ("cruise_ids", "cruise_ids", "cruise_id", "cruise_id"),
    ("experiment_ids", "experiment_ids", "experiment_id", "experiment_id"),
)

# The two SINGLE root-level context identifiers of `dataset_base_fields`, plain
# optional strings: (citation key, element name). One declaration for both
# directions, like the table above. They sit between the root event and
# <archive_specific_content> in the schema sequence, which is where
# `xml_serializer._write_citation` writes them.
#
# Deliberately distinct from everything that looks similar: the REPEATABLE
# `experiment_ids` collection above, a `<research_projects><project><title>`, and
# a funding source's `project_identifier`. Nothing is ever inferred from those,
# or from a filename.
ROOT_CONTEXT_ID_FIELDS = (
    ("project_id", "project_id"),
    ("experiment_id", "experiment_id"),
)

# `vocabulary_item_reference` (common_types.xsd), in its own child order:
# (row/leaf key, element name). Shared by every vocabulary item the editor holds
# - a dataset <geographic_names><name> row and a variable's <standard_name> -
# in both directions, so a term never travels without its URI and description.
VOCABULARY_ITEM_FIELDS = (
    ("uri", "uri"),
    ("term", "term"),
    ("description", "description"),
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

# <related_variables><variable name="…"><description/></variable>: the first
# member of common_var_additional_fields, so every registered variable type can
# carry it. `name` is an ATTRIBUTE and a descriptive NAME (`described_item`), NOT
# an xs:IDREF: it is never remapped with object ids and never has to resolve to a
# variable in this document. One row per <variable>, in document order.
RELATED_VARIABLES = "related_variables"
RELATED_VARIABLE_ITEM = "variable"
RELATED_VARIABLE_NAME_ATTR = "name"
RELATED_VARIABLE_LEAVES = (("description", "description"),)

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
# manipulation_response_ds_fields order, from dataset_metadata.xsd: the writer
# walks this table in order, so it has to match the schema sequence.
PHYSIOLOGICAL_SCALARS = (
    ("experiment_description", "experiment_description"),
    ("site_description", "site_description"),
    ("targeted_acidity_or_alkalinity_levels", "targeted_acidity_or_alkalinity_levels"),
    ("seawater_source", "seawater_source"),
    ("seawater_treatment", "seawater_treatment"),
    ("manipulation_method", "manipulation_method"),
    ("treatment_duration.start_time", "treatment_duration/start_time"),
    ("treatment_duration.end_time", "treatment_duration/end_time"),
    ("additional_details", "additional_details"),
)
# field_trials_ds_fields, split at the point <permits> sits in the schema
# sequence so the writer can interleave the repeatable block correctly.
FIELD_TRIAL_HEAD_SCALARS = (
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
)
FIELD_TRIAL_TAIL_SCALARS = (
    ("data_conflicts_and_unreported_data", "data_conflicts_and_unreported_data"),
    ("additional_details", "additional_details"),
)
FIELD_TRIAL_SCALARS = FIELD_TRIAL_HEAD_SCALARS + FIELD_TRIAL_TAIL_SCALARS

# Model Output is DEFERRED for export in this pass: the finalized examples carry
# <model_output> only inside XML comments and dataset_metadata.xsd's specialized
# dataset-type <xs:choice> has it commented out, so there is no confirmed slot to
# write it into. This table stays for IMPORT (a legacy record's values are still
# read into the existing Special Sections stores); `shared/xml_serializer.py`
# deliberately does not write it.
# <grid_resolution> has the same four children wherever it appears: inside
# <model_output> and inside the specialized <gridded_product>. One table, read by
# both blocks under their own prefix.
GRID_RESOLUTION_SCALARS = (
    ("grid_resolution.longitudinal_resolution", "grid_resolution/longitudinal_resolution"),
    ("grid_resolution.latitudinal_resolution", "grid_resolution/latitudinal_resolution"),
    ("grid_resolution.vertical_resolution", "grid_resolution/vertical_resolution"),
    ("grid_resolution.temporal_resolution", "grid_resolution/temporal_resolution"),
)

MODEL_OUTPUT_SCALARS = (
    ("model_name", "model_name"),
    ("model_version", "model_version"),
    ("physics_component_name_and_version", "physics_component_name_and_version"),
    ("bgc_component_name_and_version", "bgc_component_name_and_version"),
    ("input_data_description", "input_data_description"),
    ("output_data_description", "output_data_description"),
) + GRID_RESOLUTION_SCALARS + (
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


# What an unusable `organization_ref` says, per `reference_integrity` status.
# A present reference is never dropped quietly: the affiliation, provider or
# contact it names would disappear with it.
_ORGANIZATION_REFERENCE_PROBLEMS = {
    reference_integrity.EMPTY: "carries no object_id, so it names no organization",
    reference_integrity.MISSING: "names an organization the record does not define",
    reference_integrity.AMBIGUOUS: "names an object_id that more than one organization "
    "claims",
    reference_integrity.WRONG_CLASS: "names an object that is not an organization",
}


def _organization_reference_row(
    element: ET.Element | None,
    organizations: dict,
    source_index: dict,
    path: str,
    problems: list | None,
) -> dict | None:
    """One `organization_ref` as the editor's row: the referenced DEFINITION's
    fields plus THIS reference's own `<role>`/`<comment>`.

    The same reader for a person's `<organization>`, the root `<data_provider>`
    and `<dataset_contact><organization>`, so all three resolve through one rule
    and one source-definition index (`reference_integrity.resolve_reference`, the
    project's existing resolver). A missing, unknown, duplicated or wrong-class
    target is reported through the ordinary import-problem mechanism and yields
    nothing _ never a guess by name or identifier.

    The annotations are the reference's, so two references to one organization
    keep their own text and the definition keeps none of it.
    """
    if element is None:
        return None
    source_id = (element.get("object_id") or "").strip()
    status = reference_integrity.resolve_reference(
        source_index, source_id, reference_integrity.KIND_ORGANIZATION
    )
    if status != reference_integrity.RESOLVED:
        if problems is not None:
            problems.append(
                import_identity.ImportProblem(
                    path,
                    source_id,
                    _ORGANIZATION_REFERENCE_PROBLEMS.get(status, "cannot be resolved"),
                )
            )
        return None
    return {
        **organizations[source_id],
        organization_fields.ROLE: _text(element, "role"),
        organization_fields.COMMENT: _text(element, "comment"),
    }


def _map_person(
    person_el: ET.Element,
    organizations: dict | None = None,
    source_index: dict | None = None,
    problems: list | None = None,
) -> dict:
    """Map one <person> element to the empty_person() shape.

    Accepts BOTH shapes, structurally, without needing to be told which:

    - finalized v4.9 (`person_definition`): <name><first>/<middle>/<last>,
      <organization object_id="ORG001"/> resolved through the document's
      <organizations> collection, <contact_info><address><delivery_address>,
      and <identifier pid_type="ORCID">.
    - legacy records (newxml1/newxml2/LQ): <name>Full Name</name>, a plain-text
      or nested <organization>, <address><delivery_point> directly on the person,
      <phone>/<email> directly on the person, and <identifier type="ORCID">.

    Every lookup is defensive: a well-formed but sparse record (e.g. newxml2's
    Paul McElhany, which has only name/organization/email/role) must map cleanly
    with the remaining fields left at their empty_person() defaults.

    The element's own @object_id is carried through as-is; `import_identity`
    decides whether it can be kept (see read_people).
    """
    person = mock_data.empty_person((person_el.get("object_id") or "").strip())
    organizations = organizations or {}

    name_el = person_el.find(_q("name"))
    first = _text(name_el, "first")
    last = _text(name_el, "last")
    if first or last:
        # Finalized shape: the parts are already separated, so nothing is guessed.
        person["first_name"] = first
        person["middle"] = _text(name_el, "middle")
        person["last_name"] = last
        # person_name/suffix ("Jr.", "III"): its own optional element, kept as
        # its own field - never appended to the last name.
        person["suffix"] = _text(name_el, "suffix")
    else:
        name = _own_text(name_el)
        if name:
            # Legacy free-text name. Heuristic split (same as
            # mock_data._map_orcid_record's credit-name fallback): first
            # whitespace token -> first_name, the rest -> last_name. Accepted
            # limitation: no smarter middle-name detection is attempted.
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
    #
    # In the finalized shape the child is a REFERENCE (@object_id) into the
    # document's <organizations> collection, so the definition (name, identifier
    # and description) is resolved from there and combined with THIS reference's
    # own role/comment; an unresolvable id is reported rather than dropped.
    affiliations: list[dict] = []
    for child in person_el:
        if child.tag not in (_q("organization"), _q("affiliation")):
            continue
        inline = (
            child.find(_q("name")) is not None
            or child.find(_q("uri")) is not None
            or bool(_own_text(child))
        )
        if not inline:
            # A REFERENCE (an `organization_ref` carries no definition content of
            # its own), resolved through the shared reader, which reports anything
            # it cannot resolve rather than dropping the affiliation.
            row = _organization_reference_row(
                child,
                organizations,
                source_index or {},
                f"{child.tag.split('}')[-1]}[{person.get('object_id') or ''}]",
                problems,
            )
            if row is not None:
                affiliations.append(row)
            continue
        # Legacy inline shape: the organization is written out on the person.
        # `<uri>` carries no `pid_type`, so its type is left EMPTY rather than
        # assumed to be a ROR.
        name_text = _text(child, "name") or _own_text(child)
        uri = _text(child, "uri")
        if name_text or uri:
            affiliations.append(
                organization_fields.normalize_organization_row(
                    {
                        organization_fields.NAME: name_text,
                        organization_fields.IDENTIFIER_VALUE: uri,
                        organization_fields.IDENTIFIER_TYPE: "",
                        organization_fields.ROLE: _text(child, "role"),
                        organization_fields.COMMENT: _text(child, "comment"),
                        organization_fields.IMPORTED: True,
                    }
                )
            )
    if affiliations:
        person["affiliations"] = affiliations

    # <contact_info> is the finalized wrapper; the legacy records put the same
    # children directly on <person>, so fall back to the element itself.
    contact_el = person_el.find(_q("contact_info"))
    contact_el = contact_el if contact_el is not None else person_el

    address_el = contact_el.find(_q("address"))
    # `delivery_address` (finalized, one free-text block) or `delivery_point`
    # (legacy, one line). Either way the first line lands in address1.
    person["address1"] = _text(address_el, "delivery_address") or _text(
        address_el, "delivery_point"
    )
    person["city"] = _text(address_el, "city")
    person["state"] = _text(address_el, "administrative_area")
    person["zip"] = _text(address_el, "postal_code")
    person["country"] = _text(address_el, "country")
    # `address/@type` (contact_info.xsd's typed_element) is optional and has no
    # vocabulary: it is kept exactly as supplied, and no value is invented for a
    # record that omits it.
    if address_el is not None:
        person["address_type"] = (address_el.get("type") or "").strip()

    person["phone"] = _text(contact_el, "phone")
    person["email"] = _text(contact_el, "email")
    # `contact_info/link` is a single optional URI, distinct from the repeatable
    # person-level <url>/<link> choice read below.
    if contact_el is not None:
        person["contact_link"] = _own_text(contact_el.find(_q("link"))) or ""

    # person_definition ends with a repeatable `<xs:choice>` of <url> (a bare
    # URI) and <link> (a URI_reference: uri, optional name, optional
    # description). Both are read here, in DOCUMENT ORDER, into the one `links`
    # list, so a record that carries both a <url> and a <link> with the same URI
    # keeps both: they are different structures and can say different things.
    links: list[dict] = []
    for child in person_el:
        if child.tag == _q("url"):
            uri = _own_text(child)
            if uri:
                links.append({"kind": "url", "uri": uri, "name": "", "description": ""})
        elif child.tag == _q("link"):
            uri = _text(child, "uri") or _own_text(child)
            if uri:
                links.append(
                    {
                        "kind": "link",
                        "uri": uri,
                        "name": _text(child, "name"),
                        "description": _text(child, "description"),
                    }
                )
    person["links"] = links

    # The record's authoritative source-person URL (e.g. the OAS person-details
    # page). Carried as parse-time identity data ONLY; `import_identity` uses it
    # to recognize two <person> elements that are the same real investigator, and
    # strips it before the record reaches the people store, so it never becomes
    # an Investigator field. The same URL ALSO survives as ordinary exportable
    # metadata in `links` above; matching on it never consumes it.
    person[import_identity.SOURCE_URL_KEY] = _text(person_el, "url") or _path_text(
        person_el, "link/uri"
    )

    # Researcher IDs are the other repeatable child array: every <identifier>
    # of THIS person becomes one row, in document order, again without the
    # person record itself being created more than once. The id type is
    # `pid_type` in the finalized schema (typed_pid) and `type` in the legacy
    # records; either is accepted.
    researcher_ids = [
        {
            "type": (el.get("pid_type") or el.get("type") or "").strip(),
            "value": _own_text(el),
        }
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
    ORGANIZATIONS = "organizations"
    ORGANIZATION = "organization"
    DATA_SUBMITTER = "data_submitter"
    # The root event choice (dataset_metadata.xsd): exactly one of these may
    # follow <doi>. Spellings are the shared submission module's so the citation
    # keys read here are the ones the editor and serializer use.
    INITIAL_SUBMISSION = submission.INITIAL
    REVISION = submission.REVISION
    SUBMITTED_BY = submission.SUBMITTED_BY
    SUBMISSION_DATE = submission.SUBMISSION_DATE
    REVISION_DESCRIPTION = submission.REVISION_DESCRIPTION
    VERSION_ATTR = submission.VERSION
    ARCHIVAL_INFO = "archival_info"
    INSTRUMENTS = "instruments"
    CONTACT_INFO = "contact_info"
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
    # The <platforms> choice's other arm: a bare <platform_type> beside (or
    # instead of) a full <platform>. Its own simple-list array in the record.
    PLATFORM_TYPE = "platform_type"
    PLATFORM_TYPES = "platform_types"
    FUNDING = "funding"
    FUNDING_SOURCE = "funding_source"
    PUBLICATIONS = "publications"
    PUBLICATION = "publication"
    RESEARCH_PROJECTS = "research_projects"
    RESEARCH_PROJECT = "project"  # finalized schema; legacy records use the tag below
    RESEARCH_PROJECT_LEGACY = "research_project"
    RELATED_DATASETS = "related_datasets"
    RELATED_DATASET_ITEM = "dataset"
    # Dataset-level observation types, one repeatable free-text element. Distinct
    # from a VARIABLE's own <observation_type>: this one describes the dataset and
    # is never derived from the variables.
    DATASET_OBSERVATION_TYPES = "dataset_observation_types"
    OBSERVATION_TYPE = "observation_type"

    # --- Variables (read_variables) ---------------------------------------
    # The docx container is <variables_by_type>; both sample records use
    # <variables>. Either is accepted, the docx name first.
    VARIABLES_BY_TYPE = "variables_by_type"
    VARIABLES = "variables"
    VARIABLE = "variable"
    XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
    # The schema's own xsi:type names (variables.xsd) folded onto the app's
    # registered type ids (descriptors/variable_types.py). The measured/calculated
    # split is a BRANCH of one editor type, carried in `reporting_method`, so the
    # value that branch should take is recorded alongside the type id.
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
    GRIDDED_PRODUCT = "gridded_product"
    PERMITS = "permits"
    PERMIT = "permit"

    def __init__(self, xml_str: str):
        # Source ids that identify more than one object of the same class, filled
        # in while reading the collection they belong to and reported through the
        # document dict; `import_identity.normalize_document` refuses the import
        # rather than letting one object overwrite another.
        self.organization_conflicts: list[str] = []
        # Structural problems the parser itself finds (an ambiguous root event, a
        # submitter reference with no id), reported through the document dict as
        # `import_identity.ImportProblem`s so `normalize_document` refuses the
        # import instead of guessing.
        self.import_problems: list = []
        # `read_organizations` likewise: both read_people (affiliations) and
        # read_citation (provider, organization contact) resolve references
        # against the same collection. See `organizations`.
        self._organizations: tuple | None = None
        # The raw text is kept for `shared/provenance.read_provenance`, which
        # snapshots archive history from the UNMAPPED source (namespace-aware,
        # before any lossy person/organization mapping or identity repair).
        self.xml_str = xml_str
        self.root = self.read_xml(xml_str)
        self.profile = detect_profile(self.root)
        if self.root is None or self.profile == PROFILE_UNKNOWN:
            self.root = None
            self.document = None
        else:
            self.document = self.create_document_dict()

    def read_xml(self, xml_str: str) -> ET.Element | None:
        """Parse `xml_str` into its root Element, normalized to the v4.9 namespace.

        Returns None if the XML doesn't parse, or isn't a recognizable OCADS
        document root (mirrors read_netcdf's try/except-and-guard shape, adapted
        to XML parsing, with no logger dependency needed here).

        Accepted roots are <dataset_metadata> (a full record) and
        <variables_by_type> (the variables-only legacy export). Accepted
        namespaces are v4.9, the v4.6-era legacy namespace, and none at all;
        anything else is refused rather than scraped. A legacy namespace is
        REWRITTEN onto the whole tree here so every read_* method below can go on
        addressing elements in exactly one namespace.
        """
        try:
            root = ET.fromstring(xml_str)
        except ET.ParseError:
            return None

        namespace, _, local = root.tag.partition("}")
        namespace = namespace[1:] if local else ""
        local = local or root.tag
        if local not in (self.DATASET_METADATA, self.VARIABLES_BY_TYPE):
            return None
        if namespace not in ACCEPTED_NAMESPACES:
            return None
        if namespace != NS:
            _retag_namespace(root, namespace)
        return root

    def create_document_dict(self) -> dict:
        """
        Creates a dictionary of the parsed OCADS XML metadata. To be used by
        the header's Import modal. Looks like:
            {
                "doi": str,             # from /dataset_metadata/doi, "" if absent
                "accn": str,            # from /dataset_metadata/accn, "" if absent
                "people": [ <empty_person()-shaped dict>, ... ],
                "cited_authors": [       # <cited_authors><author> in EXACT XML
                    #   order, as references only (no person data). Ids are still
                    #   the source document's here; import_identity remaps them
                    #   and folds out any that consolidation collapsed.
                    {"object_id": str, "role": str, "comment": str}, ...
                ],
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
                "provenance": {...} | None,  # shared/provenance.read_provenance:
                    #   archive history and frozen source definitions as XML
                    #   snapshots, untouched by identity normalization
            }

        Object ids are left exactly as the document wrote them; normalization
        (and the `next_seq` the people store needs) happens in
        `shared/import_identity.py`, via `import_metadata_from_xml` below.
        """
        people, people_references, cited_authors = self.read_people()
        parsed_variables, variable_references = self.read_variables()
        variables = self.build_variables_payload(parsed_variables, variable_references)
        references = people_references + variable_references
        # Archive history and the source definitions it names, captured from the
        # raw text so nothing the editable mappings drop is lost. A person that
        # ONLY history names stays a frozen source definition and is kept out of
        # the editable People list (and so out of live identity consolidation);
        # see `_editable_people`.
        history = provenance.read_provenance(self.xml_str)
        # ONE root-choice policy, shared with the export plan: a repeated
        # <archival_info>, a repeated event, or a combination of the two is
        # reported here through the ordinary import-problem mechanism instead of
        # being hidden by a `.find()`.
        for problem in provenance.resolve_preserved_content(history).problems:
            self.import_problems.append(
                import_identity.ImportProblem(problem["location"], "", problem["message"])
            )
        people = self._editable_people(people, references, history)
        return {
            self.DOI: _text(self.root, self.DOI),
            self.ACCN: _text(self.root, self.ACCN),
            "people": people,
            "people_references": references,
            "provenance": history,
            "cited_authors": cited_authors,
            "citation": self.read_citation(),
            "special_sections": self.read_special_sections(),
            "variables": variables,
            # Source ids that identify two objects of the same class. Reported,
            # never resolved: see `import_identity.normalize_document`.
            "organization_conflicts": list(self.organization_conflicts),
            # Structural problems found while reading (see `__init__`), as
            # ImportProblems; any one of them stops the import.
            "problems": list(self.import_problems),
        }

    @staticmethod
    def _editable_people(people: list, references: list, history: dict | None) -> list:
        """The source people that belong in the editable registry.

        Ownership is classified from DECLARED reference locations, never from an
        id's spelling: `live` is every id a current-record reference names
        (cited authors, dataset contact, a legacy `<data_submitter>`, variable
        researchers); `historical` is every id a preserved root alternative names
        (`<archival_info>`'s submitter, and a root event's `<submitted_by>`);
        `uncertain` is any `object_id` inside the opaque
        `<archive_specific_content>`. A person named ONLY by history is
        frozen in the provenance snapshot and dropped here, so an old submitter
        never gains an editable record or a current role, never enters live
        source-URL consolidation, and never re-accumulates across an archival
        export → import round trip. A person history AND the current record both
        name keeps both representations. A person nobody references keeps the
        existing treatment (editable), and so does an uncertain one.
        """
        if not history:
            return people
        historical, uncertain = provenance.historical_person_ids(history)
        live = {(ref.get("object_id") or "").strip() for ref in references or []}
        historical_only = historical - live - uncertain
        if not historical_only:
            return people
        return [p for p in people if (p.get("object_id") or "").strip() not in historical_only]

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

    def _read_mapped_value(
        self,
        parent: ET.Element | None,
        xml_path: str,
        values: dict,
        key: str,
        *,
        editable_unit: bool = False,
        fixed_unit: str | None = None,
        location: str = "",
    ) -> None:
        """Read ONE mapped element into `values[key]`, with its unit.

        The element's own text is kept as text (never parsed through a float)
        and only stored when non-blank. Its `units` attribute is read
        INDEPENDENTLY of the text: an editable unit lands at `unit_path(key)`
        whenever the attribute is present, so `<accuracy units="ppm"/>` keeps
        its unit for diagnostics and a value without one keeps no unit (none is
        manufactured). A schema-fixed unit is never stored _ the editor shows
        its label _ but a supplied unit that disagrees with it is an import
        problem reported through the document's problem list: the number is not
        relabelled silently and no conversion is attempted.

        The one reader every scalar and repeated-row mapping goes through, so
        the unit rules live here alone; field-specific text transformations
        (calibration-location normalization) are applied by the caller on the
        stored text afterwards.
        """
        element = _find(parent, *xml_path.split("/"))
        if element is None:
            return
        text = _own_text(element)
        if text:
            values[key] = text
        supplied = element.get("units")
        if supplied is None:
            return
        if editable_unit:
            values[unit_path(key)] = supplied.strip()
        elif fixed_unit is not None and supplied.strip() != fixed_unit:
            self.import_problems.append(
                import_identity.ImportProblem(
                    location or key,
                    "",
                    f"carries units {supplied.strip()!r} where the editor's unit is fixed "
                    f"to {fixed_unit!r}; no unit conversion was performed, so the value "
                    "cannot be imported safely",
                )
            )

    def read_organizations(self) -> dict:
        """The document's `<organizations>` collection as
        `{object_id: <organization row>}` (see `shared/organization_fields.py`).

        Organizations are still not an editor concept: they exist in the XML so a
        person's affiliation, the dataset provider and an organizational dataset
        contact can be REFERENCES rather than repeated text. This map is what
        resolves those references back into the rows the editor owns (see
        `_organization_reference_row`); nothing here creates a store.

        Each row carries the whole `organization_definition`: `<name>`, the
        `<identifier>` WITH its own `pid_type` (never assumed to be ROR) and
        `<description>`, plus the `IMPORTED` presence marker _ so a deliberately
        sparse definition, even `<organization><name/></organization>`, is kept
        and cannot be mistaken for an untouched blank editor row. Reference
        role/comment is NOT here: it belongs to each reference.

        Returns `(organizations, duplicate_ids)`. Two `<organization>` elements
        that share one `object_id` are NOT collapsed into a single dict entry
        (the second would silently overwrite the first and every reference to
        that id would then name the wrong organization): the id is reported as a
        duplicate and `import_identity.normalize_document` stops the import.
        """
        container = self.root.find(_q(self.ORGANIZATIONS))
        if container is None:
            return {}, []
        found: dict[str, dict] = {}
        seen: list[str] = []
        duplicates: list[str] = []
        for el in container.findall(_q(self.ORGANIZATION)):
            object_id = (el.get("object_id") or "").strip()
            if not object_id:
                continue
            if object_id in seen:
                # Every occurrence is dropped from the resolution map, so nothing
                # downstream can pick one of them by accident.
                found.pop(object_id, None)
                if object_id not in duplicates:
                    duplicates.append(object_id)
                continue
            seen.append(object_id)
            identifier_el = el.find(_q("identifier"))
            found[object_id] = organization_fields.normalize_organization_row(
                {
                    organization_fields.NAME: _text(el, "name"),
                    organization_fields.IDENTIFIER_VALUE: _own_text(identifier_el),
                    organization_fields.IDENTIFIER_TYPE: (
                        (identifier_el.get("pid_type") or "").strip()
                        if identifier_el is not None
                        else ""
                    ),
                    organization_fields.DESCRIPTION: _text(el, "description"),
                    organization_fields.IMPORTED: True,
                }
            )
        return found, duplicates

    def organizations(self) -> tuple[dict, list]:
        """`read_organizations`, once per parse.

        `read_people` and `read_citation` both resolve organization references, so
        the collection is read and the duplicate ids decided exactly once (the
        same reason `find_current_event` is cached).
        """
        if self._organizations is None:
            self._organizations = self.read_organizations()
        return self._organizations

    def organization_source_index(self) -> dict:
        """The source-scope definition index every organization reference resolves
        against, built with the project's own `reference_integrity` helper.

        A duplicated source id is indexed TWICE, so a reference to it reads as
        ambiguous rather than merely missing; the duplicate itself is reported by
        `read_organizations` and stops the import on its own.
        """
        organizations, duplicates = self.organizations()
        definitions = [
            (object_id, reference_integrity.KIND_ORGANIZATION) for object_id in organizations
        ]
        definitions += [
            (object_id, reference_integrity.KIND_ORGANIZATION)
            for object_id in duplicates
            for _ in (0, 1)
        ]
        return reference_integrity.index_definitions(definitions)

    def read_people(self) -> tuple[list[dict], list[dict], list[dict]]:
        """Reads the registry's people, the document-level references to them, and
        the ORDERED cited-author list.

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

        Author ORDER is carried, as its own third return value: each
        `<cited_authors><author>` becomes one reference object in EXACT XML
        element order, so the citation sequence survives independently of the
        People list, which is never reordered to match it. That list holds only
        the reference (`object_id` plus the source `role`/`comment`, and any
        `index` attribute the document wrote, preserved verbatim and given no
        meaning here); every person DETAIL stays in the <person> records above.
        The same authors are ALSO reported as `person_role` references below, so
        an unresolvable author id still fails the whole import, and the surviving
        canonical person still picks up the `Author` role for the editor's chip.
        """
        root = self.root

        organizations, self.organization_conflicts = self.organizations()
        source_index = self.organization_source_index()
        people: list[dict] = []
        people_el = root.find(_q(self.PEOPLE))
        if people_el is not None:
            people = [
                _map_person(el, organizations, source_index, self.import_problems)
                for el in people_el.findall(_q(self.PERSON))
            ]

        references: list[dict] = []

        def _role_target(role: str) -> dict:
            return {"kind": "person_role", "role": role}

        # The Data Submitter role is LOCAL submission-workflow information, so it
        # comes only from a legacy top-level <data_submitter>. A root event's
        # <submitted_by> is ARCHIVE-owned source information: it is preserved and
        # validated through `shared/provenance.py` (which freezes the person
        # definition it names) and deliberately produces no role and no editable
        # field here.
        submitter_el = root.find(_q(self.DATA_SUBMITTER))
        if submitter_el is not None:
            object_id = (submitter_el.get("object_id") or "").strip()
            if object_id:
                references.append(
                    {
                        "path": self.DATA_SUBMITTER,
                        "object_id": object_id,
                        "target": _role_target(mock_data.ROLE_DATA_SUBMITTER),
                    }
                )

        # Cited authors: one ordered reference per <author>, plus the matching
        # contextual-role reference. An <author> with no @object_id names nobody,
        # so it is skipped by BOTH (it would be a citation entry that can never
        # resolve to a person); an id that resolves to nothing still fails loudly
        # through the reference below.
        cited_authors: list[dict] = []
        cited_authors_el = root.find(_q(self.CITED_AUTHORS))
        if cited_authors_el is not None:
            for i, author_el in enumerate(cited_authors_el.findall(_q(self.AUTHOR))):
                object_id = author_el.get("object_id")
                if not object_id:
                    continue
                author = {
                    "object_id": object_id,
                    "role": _text(author_el, "role") or mock_data.ROLE_AUTHOR,
                    "comment": _text(author_el, "comment"),
                }
                # Uninterpreted source metadata: kept only when the document
                # actually wrote it, never invented, renumbered, or read as rank.
                index_attr = (author_el.get("index") or "").strip()
                if index_attr:
                    author["index"] = index_attr
                cited_authors.append(author)
                references.append(
                    {
                        "path": f"{self.CITED_AUTHORS}.{self.AUTHOR}[{i}]",
                        "object_id": object_id,
                        "target": _role_target(mock_data.ROLE_AUTHOR),
                    }
                )

        # dataset_contact is optional in the schema and carries the person as a
        # child element rather than on the container itself. The reference's own
        # optional <role>/<comment> is free text ABOUT this relationship, not a
        # role in the person's `roles`: it rides along on the target until
        # `import_identity.apply_reference` can attach it to the canonical person
        # the id resolves to, after repair and consolidation.
        contact_el = _find(root, self.DATASET_CONTACT, self.PERSON)
        if contact_el is not None:
            object_id = contact_el.get("object_id")
            if object_id:
                references.append(
                    {
                        "path": f"{self.DATASET_CONTACT}.{self.PERSON}",
                        "object_id": object_id,
                        "target": {
                            **_role_target(mock_data.ROLE_POINT_OF_CONTACT),
                            "reference_annotations": {
                                name: _text(contact_el, name)
                                for name in ("role", "comment")
                            },
                        },
                    }
                )
            else:
                # A present contact reference with no id names nobody, and its
                # annotations would go with it: reported, never dropped quietly
                # (the same rule as the submitter reference above).
                self.import_problems.append(
                    import_identity.ImportProblem(
                        f"{self.DATASET_CONTACT}.{self.PERSON}",
                        "",
                        "the dataset contact reference carries no object_id, so it "
                        "can't name an investigator",
                    )
                )

        return people, references, cited_authors

    def read_special_sections(self) -> dict:
        """Reads the six optional Special Sections modules into the tab's shape.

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
                full = f"{prefix}.{key}" if prefix else key
                self._read_mapped_value(
                    el, xml_path, found, full, fixed_unit=SPECIAL_FIXED_UNIT_KEYS.get(full)
                )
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
        # Root-level <gridded_product>, one of the four exclusive specialized
        # sections. The Special Sections values store is its only owner; nothing
        # writes these paths into the citation payload.
        gridded = _read_block(
            self.GRIDDED_PRODUCT, GRID_RESOLUTION_SCALARS, prefix=self.GRIDDED_PRODUCT
        )

        for block in (sediment, model_output, physiological, field_trial, gridded):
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
        # The legacy variables-only export IS the container; a full record nests
        # it as <variables_by_type> (docx) or <variables> (finalized + samples).
        if root.tag == _q(self.VARIABLES_BY_TYPE):
            container = root
        else:
            container = root.find(_q(self.VARIABLES_BY_TYPE))
            if container is None:
                container = root.find(_q(self.VARIABLES))
        if container is None:
            return [], []

        variables: list[dict] = []
        references: list[dict] = []
        for index, variable_el in enumerate(container.findall(_q(self.VARIABLE))):
            raw_type = (variable_el.get(self.XSI_TYPE) or "").strip()
            # Strip any namespace prefix ("oa:pH" -> "pH") before resolving.
            raw_type = raw_type.split(":")[-1]
            # The registry's `schema_types` (descriptors/variable_types.py) is
            # the one statement of which editor a concrete xsi:type reopens in:
            # a split type ("DIC_calculated") supplies both the editor and the
            # branch; an exact registered id (basic_calculated_variable,
            # co2_calculated_variable) reopens in its own dedicated editor,
            # never in a two-branch editor with a flipped selector. Neither the
            # type nor the sampling mode is ever inferred from the display name.
            # An unregistered name is kept as-is so the record still round-trips.
            resolved = editor_type_for_schema_type(raw_type)
            xsi_type, reporting_method = resolved if resolved else (raw_type, "")
            values = self.read_variable_values(
                variable_el, editor_type=xsi_type, location=f"{self.VARIABLES}.{index}"
            )
            if not reporting_method:
                # Types the schema does not split still carry the branch
                # structurally, as <measured> versus <calculated>.
                if variable_el.find(_q("calculated")) is not None:
                    reporting_method = "calculated"
                elif variable_el.find(_q("measured")) is not None:
                    reporting_method = "measured"
            if reporting_method:
                values["reporting_method"] = reporting_method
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

    def read_variable_values(
        self, variable_el: ET.Element, *, editor_type: str = "", location: str = ""
    ) -> dict:
        """One <variable> element → the flat `{dotted_path: value}` the variable
        descriptors render from. Absent elements contribute no key at all.

        `editor_type` decides the type-specific quantities (a discrete pCO2
        `measurement_temperature` carries an editable unit; pH's is a string);
        `location` prefixes any import problem this variable raises.
        """
        values: dict = {}
        type_quantities = EDITABLE_UNIT_TYPE_SCALARS.get(editor_type, ())

        for key, xml_path in VARIABLE_SCALARS:
            self._read_mapped_value(
                variable_el,
                xml_path,
                values,
                key,
                editable_unit=key in EDITABLE_UNIT_KEYS,
                fixed_unit=FIXED_UNIT_KEYS.get(key),
                location=f"{location}.{key}",
            )
        for name in VARIABLE_TYPE_SCALARS:
            self._read_mapped_value(
                variable_el,
                name,
                values,
                name,
                editable_unit=name in type_quantities,
                location=f"{location}.{name}",
            )

        # An inline instrument's own @object_id. Every descriptive child of an
        # instrument is optional, so this attribute is what keeps a supplied
        # instrument with empty children (a legal `<analyzing_instrument
        # object_id="…"><calibration/>…`) from vanishing: the serializer treats
        # the retained id as evidence the instrument exists and allocates the
        # exported id itself. Not a form field; it rides along in the values.
        for prefix, element_path in INSTRUMENT_ELEMENTS:
            source_id = _path_attr(variable_el, element_path, "object_id")
            if source_id:
                values[f"{prefix}.object_id"] = source_id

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

        # <standard_name> is a vocabulary_item_reference: its <uri> and
        # <description> belong to the SAME item as the term and are read through
        # the shared table, never derived from the term or borrowed from another
        # element. The term itself is then chosen by `_select_standard_name_term`,
        # which overrides the table's first-match read because <term> may repeat
        # and the human-readable one is not always first.
        standard_name_el = variable_el.find(_q("standard_name"))
        for key, tag in VOCABULARY_ITEM_FIELDS:
            text = _text(standard_name_el, tag)
            if text:
                values[f"standard_name.{key}"] = text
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

        # Related variables: one row per <variable>, its descriptive `name`
        # attribute and its optional <description>. A name-only row is real
        # content and must survive blank-row filtering downstream.
        related_el = variable_el.find(_q(RELATED_VARIABLES))
        if related_el is not None:
            for i, item_el in enumerate(related_el.findall(_q(RELATED_VARIABLE_ITEM))):
                name = (item_el.get(RELATED_VARIABLE_NAME_ATTR) or "").strip()
                if name:
                    values[f"{RELATED_VARIABLES}.{i}.name"] = name
                for key, child_path in RELATED_VARIABLE_LEAVES:
                    text = _path_text(item_el, child_path)
                    if text:
                        values[f"{RELATED_VARIABLES}.{i}.{key}"] = text

        # The <sampling type="discrete|continuous"> attribute populates the
        # visible root-level `discrete_or_continuous` field (std_observed/TA/pH/
        # DIC all expose it; the two CO2 types don't render it, so the key is
        # simply never read back for them, same as any other inapplicable
        # VARIABLE_TYPE_SCALARS entry).
        # A calculated variable carries the same marker on <calculated><sampling>.
        sampling_type = _path_attr(variable_el, "measured/sampling", "type") or _path_attr(
            variable_el, "calculated/sampling", "type"
        )
        if sampling_type:
            values["discrete_or_continuous"] = sampling_type

        # Pre-v4.9 element paths, applied only where the confirmed path above
        # found nothing, so a legacy record still populates the same field
        # without a legacy spelling ever winning over the finalized one.
        for key, xml_path in LEGACY_VARIABLE_SCALARS:
            if values.get(key):
                continue
            text = _path_text(variable_el, xml_path)
            if text:
                values[key] = text

        # <atm_co2 measured="true|false"> is an ATTRIBUTE on the container, not a
        # child element; the descriptor gives it its own select.
        atm_measured = _path_attr(variable_el, "atm_co2", "measured")
        if atm_measured:
            values["atm_co2.measured"] = atm_measured

        # Checkboxes / yes-no selects. Only a recognizable yes/no is applied, so
        # an unparseable value leaves the field unpopulated rather than guessed.
        for key, xml_path in VARIABLE_BOOLEANS:
            state = _tri_state(_path_text(variable_el, xml_path))
            if state is not None:
                values[key] = state

        # Repeated <additional_information> blocks share one textarea; joined so
        # nothing is dropped. (The scalar pass above already took the first one.)
        extra = [_own_text(el) for el in variable_el.findall(_q(self.ADDITIONAL_INFORMATION))]
        extra = [text for text in extra if text]
        if extra:
            values[self.ADDITIONAL_INFORMATION] = "\n".join(extra)

        # Repeatable groups inside the variable (calibration histories, pH
        # standards, standard gases), flattened to "{path}.{i}.{leaf}" so the
        # form engine derives the row structure from the imported values.
        for array_path, element_path, item_tag, leaves in VARIABLE_ARRAYS:
            container = _find(variable_el, *element_path.split("/"))
            if container is None:
                continue
            quantities = ARRAY_QUANTITY_FIELDS.get(array_path, ())
            for i, item_el in enumerate(container.findall(_q(item_tag))):
                for key, child_path in leaves:
                    row_key = f"{array_path}.{i}.{key}"
                    # Each row reads its own unit: two standard gases never
                    # share one, and a units-only gas row keeps its unit.
                    self._read_mapped_value(
                        item_el,
                        child_path,
                        values,
                        row_key,
                        editable_unit=key in quantities,
                        location=f"{location}.{row_key}",
                    )
                    if key == "location" and row_key in values:
                        # calibration_history/calibration/location only: a
                        # case-only legacy spelling normalizes to the exact
                        # FACTORY/LAB/FIELD token; anything else is kept verbatim
                        # (never dropped) and left for validation to flag.
                        values[row_key] = _normalize_option(
                            values[row_key], CALIBRATION_LOCATION_OPTIONS
                        )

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

        # A root <initial_submission> / <revision> is NOT read into editable
        # fields: the archive owns submission dates, versions and revision
        # descriptions, so the element is preserved verbatim by
        # `shared/provenance.py` and re-inserted at export. Nothing about it
        # reaches this tab's values.

        # --- Scalar top-level fields. ---
        _set(self.DATASET_TITLE, _text(root, self.DATASET_TITLE))
        _set(self.DATASET_DESCRIPTION, _text(root, self.DATASET_DESCRIPTION))
        _set(self.DATASET_PURPOSE, _text(root, self.DATASET_PURPOSE))
        _set(self.DOI, _text(root, self.DOI))
        _set(self.SUPPLEMENTAL_INFORMATION, _text(root, self.SUPPLEMENTAL_INFORMATION))
        # The two single root-level context identifiers, through the mapping the
        # writer uses (ROOT_CONTEXT_ID_FIELDS). Independent of the repeatable
        # <experiment_ids> list read below.
        for key, tag in ROOT_CONTEXT_ID_FIELDS:
            _set(key, _text(root, tag))

        # The two dataset-level ORGANIZATION relationships: the root
        # <data_provider> and the organization arm of <dataset_contact>. Both are
        # `organization_ref`s, read through the one shared reader, and each lands
        # in this tab's flat values under its own prefix. `mode` is set from
        # PRESENCE, so a relationship that names a sparse definition still reads
        # as selected, while a record without one leaves the mode unset (which the
        # editor treats as "no relationship"). The person arm of dataset_contact
        # is read by `read_people` as the Point of Contact role.
        organizations, _duplicates = self.organizations()
        source_index = self.organization_source_index()
        for prefix, element, path in (
            (
                organization_fields.DATA_PROVIDER,
                root.find(_q(organization_fields.DATA_PROVIDER)),
                organization_fields.DATA_PROVIDER,
            ),
            (
                organization_fields.ORGANIZATION_CONTACT,
                _find(root, self.DATASET_CONTACT, self.ORGANIZATION),
                f"{self.DATASET_CONTACT}.{self.ORGANIZATION}",
            ),
        ):
            if element is None:
                continue
            row = _organization_reference_row(
                element, organizations, source_index, path, self.import_problems
            )
            if row is None:
                continue
            citation[organization_fields.mode_path(prefix)] = (
                organization_fields.MODE_ORGANIZATION
            )
            for field in organization_fields.ROW_FIELDS:
                _set(organization_fields.field_path(prefix, field), row.get(field))
        _set("fair_use_request", _text(root, "fair_use_request"))

        # data_license is element TEXT in the finalized schema (xs:string) and a
        # `type` ATTRIBUTE in the legacy records; either is accepted, text first.
        license_el = root.find(_q(self.DATA_LICENSE))
        if license_el is not None:
            _set(
                self.DATA_LICENSE,
                _own_text(license_el) or (license_el.get("type") or "").strip(),
            )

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

        # depth_m: units fixed to "meters"; a disagreeing source unit is reported.
        depth_el = _find(data_coverage_el, "depth_extents")
        for key, child in ((self.KEY_MIN_DEPTH, "min_depth"), (self.KEY_MAX_DEPTH, "max_depth")):
            self._read_mapped_value(
                depth_el, child, citation, key, fixed_unit=CITATION_FIXED_UNIT_KEYS[key]
            )

        # --- Repeatable elements, each peeled out then flattened into
        # "{prefix}.{i}.{child}" keys. The three identifier lists share ONE
        # mapping with the writer (IDENTIFIER_ARRAYS), in document order. ---
        for array_path, container_tag, item_tag, leaf_key in IDENTIFIER_ARRAYS:
            self._flatten_array(
                citation,
                array_path,
                self.peel_out_repeated(
                    root.find(_q(container_tag)),
                    item_tag,
                    lambda el, key=leaf_key: {key: _own_text(el)},
                ),
            )
        # <dataset_observation_types><observation_type> _ repeatable free text
        # (dataset_observation_types is a union that ends in xs:string), so a
        # supplied value such as "profile" is preserved exactly as written.
        self._flatten_array(
            citation,
            self.DATASET_OBSERVATION_TYPES,
            self.peel_out_repeated(
                root.find(_q(self.DATASET_OBSERVATION_TYPES)),
                self.OBSERVATION_TYPE,
                lambda el: {self.OBSERVATION_TYPE: _own_text(el)},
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
                # vocabulary_item_reference, through the table the writer
                # uses; the row keys ARE the descriptor's leaf names.
                lambda el: {key: _text(el, tag) for key, tag in VOCABULARY_ITEM_FIELDS},
            ),
        )
        platforms_el = root.find(_q(self.PLATFORMS))
        # Both arms of the <platforms> choice, kept as the two distinct kinds
        # they are: a type-only entry is never promoted to a full platform.
        self._flatten_array(
            citation,
            self.PLATFORM_TYPES,
            self.peel_out_repeated(
                platforms_el,
                self.PLATFORM_TYPE,
                lambda el: {"term": _own_text(el)},
            ),
        )
        self._flatten_array(
            citation,
            self.PLATFORMS,
            self.peel_out_repeated(
                platforms_el,
                self.PLATFORM,
                lambda el: {
                    "name": _text(el, "name"),
                    "identifier": _text(el, "identifier"),
                    # <identifier type="…">: the id's scheme (typed_identifier),
                    # kept apart from the platform's own <type> element below.
                    "identifier_type": _path_attr(el, "identifier", "type"),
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
        # <publication> is reference_or_description: either a free-text
        # <description> or a <reference> holding up to four ordered components.
        # Both arms, and the order and repetition inside the second, are read as
        # they stand; see `_read_publication`.
        self._flatten_array(
            citation,
            self.PUBLICATIONS,
            self.peel_out_repeated(
                root.find(_q(self.PUBLICATIONS)),
                self.PUBLICATION,
                self._read_publication,
            ),
        )
        # The repeated child is <project> in the finalized schema and
        # <research_project> in the legacy records; accept either.
        self._flatten_array(
            citation,
            self.RESEARCH_PROJECTS,
            self._read_research_projects(self.RESEARCH_PROJECT)
            or self._read_research_projects(self.RESEARCH_PROJECT_LEGACY),
        )
        # <dataset> is a described_uri (<uri> + <description>) in the finalized
        # schema; the legacy records nested the same pair under <reference> as
        # <link> and <name>. Either shape maps onto the descriptor's doi and
        # description fields.
        self._flatten_array(
            citation,
            self.RELATED_DATASETS,
            self.peel_out_repeated(
                root.find(_q(self.RELATED_DATASETS)),
                self.RELATED_DATASET_ITEM,
                lambda el: {
                    "description": _text(el, "description")
                    or _text(_find(el, "reference"), "name"),
                    "doi": _text(el, "uri") or _text(_find(el, "reference"), "link"),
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

    def _read_research_projects(self, item_tag: str) -> list[dict]:
        """`<research_projects><project>` rows: title, description and url, in
        document order.

        A project's optional `<organization>` reference has no editor field, so a
        present one is reported through the ordinary import-problem mechanism
        rather than silently dropped.
        """
        parent = self.root.find(_q(self.RESEARCH_PROJECTS))
        if parent is None:
            return []
        rows = []
        for index, el in enumerate(parent.findall(_q(item_tag)), start=1):
            if el.find(_q("organization")) is not None:
                self.import_problems.append(
                    import_identity.ImportProblem(
                        f"{self.RESEARCH_PROJECTS}/{item_tag}[{index}]/organization",
                        "",
                        "This project organization reference cannot be preserved by "
                        "the editor. Remove the organization element from this "
                        "project in the source XML and import again.",
                    )
                )
            rows.append(
                {
                    "title": _text(el, "title"),
                    "description": _text(el, "description"),
                    "url": _text(el, "url"),
                }
            )
        return rows

    def _read_publication(self, el: ET.Element) -> dict:
        """One `<publication>` (`reference_or_description`) as the editor's flat row.

        The arm is decided by ELEMENT PRESENCE, in document order, never by
        truthiness: an empty `<description/>` or `<reference/>` is a real, empty
        arm and keeps its branch, which `reference_fields.IMPORTED` records so the
        export writes it back (an untouched form row, and a row where only the
        format has been picked, stay placeholders). A record that populates BOTH
        arms - the XSD permits one - keeps both, marked with the arm that came
        first, and the export preflight reports the conflict rather than this
        reader picking a branch.

        Inside `<reference>` the children are walked IN SOURCE ORDER, one
        component per occurrence of the schema's choice, so a second `<doi>` or
        `<citation>` is its own component and nothing is folded onto an earlier
        one. `<name>` starts a named component and the `<description>` that
        IMMEDIATELY follows it is that component's own; a `<description>`
        elsewhere in the reference cannot be a citation and is not turned into
        one - it becomes a named component whose required `<name>` is empty, which
        is the only representation that keeps its text.

        An unknown child of `<reference>` is not part of `general_reference` and
        cannot be represented, so it is reported through the ordinary
        import-problem mechanism rather than dropped. A wholly empty
        `<publication/>` carries nothing and yields no row.
        """
        fields = reference_fields
        description_el = el.find(_q(fields.DESCRIPTION))
        reference_el = el.find(_q(fields.REFERENCE))
        if description_el is None and reference_el is None:
            return {}

        first = ""
        for child in el:
            # A comment's `tag` is not a string (the finalized sample records
            # carry comments inside <publication>).
            if not isinstance(child.tag, str):
                continue
            if child.tag == _q(fields.DESCRIPTION):
                first = fields.KIND_DESCRIPTION
                break
            if child.tag == _q(fields.REFERENCE):
                first = fields.KIND_REFERENCE
                break

        row = {fields.KIND: first or fields.KIND_REFERENCE, fields.IMPORTED: True}
        if description_el is not None:
            row[fields.DESCRIPTION] = _own_text(description_el)
        if reference_el is not None:
            for position, part in enumerate(self._read_reference_parts(reference_el)):
                for child_key, value in part.items():
                    row[f"{fields.PARTS_PATH}.{position}.{child_key}"] = value
        return row

    def _read_reference_parts(self, reference_el: ET.Element) -> list[dict]:
        """The components of one `<reference>`, in source order (see
        `_read_publication`). Each is `{kind, ...its own fields}`."""
        fields = reference_fields
        parts: list[dict] = []
        for child in reference_el:
            if not isinstance(child.tag, str):
                continue
            tag = child.tag.split("}")[-1]
            if tag in fields.VALUE_PART_KINDS:
                # `IMPORTED` marks a component that was really in the source, so an
                # explicitly empty `<doi/>` keeps its element and its position
                # instead of reading as a component the user never filled in.
                parts.append(
                    {
                        fields.PART_KIND: tag,
                        fields.VALUE: _own_text(child),
                        fields.IMPORTED: True,
                    }
                )
            elif tag == fields.NAME:
                # PRESENCE, not text: `<name/>` starts a named component, and the
                # `<description>` that immediately follows it is that component's.
                parts.append(
                    {
                        fields.PART_KIND: fields.PART_NAMED,
                        fields.NAME: _own_text(child),
                        fields.IMPORTED: True,
                    }
                )
            elif tag == fields.DESCRIPTION:
                last = parts[-1] if parts else None
                if (
                    last is not None
                    and last[fields.PART_KIND] == fields.PART_NAMED
                    and fields.DESCRIPTION not in last
                ):
                    last[fields.DESCRIPTION] = _own_text(child)
                else:
                    # An orphan description: `general_reference` has no such
                    # component, and no `<name>` is invented to make one. Reported
                    # like any other unrepresentable child.
                    self.import_problems.append(
                        import_identity.ImportProblem(
                            f"{self.PUBLICATION}/{fields.REFERENCE}/{tag}",
                            "",
                            "has no preceding name element, so it is not a reference "
                            "component the schema defines and cannot be imported "
                            "without losing it",
                        )
                    )
            else:
                self.import_problems.append(
                    import_identity.ImportProblem(
                        f"{self.PUBLICATION}/{fields.REFERENCE}/{tag}",
                        "",
                        "is not a reference component the schema defines, so the "
                        "publication can't be imported without losing it",
                    )
                )
        return parts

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
    digits), then attempts a real fetch via urllib against the (still
    unverified) NCEI URL above. Never raises; returns None on any failure so the
    caller can show "not found".
    """
    accn = _normalize_accession(accn)
    if not accn:
        return None

    url = NCEI_XML_BASE_URL.format(accn=accn)
    req = urllib.request.Request(
        url, headers={"Accept": "application/xml", "User-Agent": "sdis-metaeditor"}
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
        return None


def fetch_xml_by_doi(doi: str) -> str | None:
    """DOI-to-XML resolution is not implemented; always returns None.

    Kept callable so the Autofill lookup callback keeps one shape for both entry
    points. A DOI resolves to a landing page, not directly to the XML file, so
    there is nothing to fetch here yet and nothing is guessed or substituted.

    # TODO(patrick): coordinate on how/whether NCEI exposes a DOI -> XML path
    # before implementing a resolver.
    """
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
