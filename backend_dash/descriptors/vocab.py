"""Mock controlled vocabularies: an in-process stand-in for the backend
vocabulary service.

`select` fields with a `vocabulary` render as a dropdown of these options;
`vocab` fields render as free text with these as autocomplete suggestions. Each
list holds representative entries rather than the full published vocabulary.
"""


def _terms(*values: str) -> list[dict]:
    return [{"value": v, "label": v} for v in values]


VOCAB: dict[str, list[dict]] = {
    "ph_scale": _terms("Total scale", "Seawater scale", "Free scale", "NBS scale"),
    "appropriate_use_quality": [
        {"value": "climate", "label": "Climate quality"},
        {"value": "weather", "label": "Weather quality"},
    ],
    "observation_type": _terms(
        "Surface underway", "Profile", "Time series", "Discrete bottle", "Mooring", "Glider"
    ),
    "sampling_instrument_type": _terms(
        "Niskin bottle", "CTD rosette", "Pump", "Bucket", "Underway intake"
    ),
    "analyzing_instrument_type": _terms(
        "Spectrophotometer", "pH meter (ion-selective electrode)", "Coulometer",
        "Potentiometric titrator"
    ),
    "ph_standard_name": _terms(
        "sea_water_ph_reported_on_total_scale",
        "sea_water_ph_reported_on_seawater_scale",
    ),
    "ta_standard_name": _terms(
        "sea_water_alkalinity_expressed_as_mole_equivalent",
    ),
    "dic_standard_name": _terms(
        "mole_concentration_of_dissolved_inorganic_carbon_in_sea_water",
    ),
    "co2_standard_name": _terms(
        "surface_partial_pressure_of_carbon_dioxide_in_sea_water",
        "surface_fugacity_of_carbon_dioxide_in_sea_water",
        "mole_fraction_of_carbon_dioxide_in_air",
    ),
    "equilibrator_type": _terms(
        "Showerhead", "Bubble-type", "Laminar-flow", "Membrane",
    ),
    "co2_detector_type": _terms(
        "Infrared (NDIR)", "Cavity ring-down spectroscopy", "Gas chromatography",
    ),
    "std_standard_name": _terms(
        "sea_water_temperature", "mole_concentration_of_dissolved_molecular_oxygen_in_sea_water",
        "mole_concentration_of_nitrate_in_sea_water", "sea_water_practical_salinity",
        "mole_concentration_of_phosphate_in_sea_water", "mole_concentration_of_silicate_in_sea_water",
    ),
    "discrete_or_continuous": [
        {"value": "discrete", "label": "Discrete measurements"},
        {"value": "continuous", "label": "Continuous measurements from autonomous sensors"},
    ],
    "taxonomic_code_system": _terms("ITIS", "WoRMS", "COL", "PBDB"),
    "life_stage": _terms("egg", "embryo", "larva", "juvenile", "adult"),
    "mcdr_pathway": _terms(
        "ocean alkalinity enhancement", "macroalgal cultivation for CDR",
        "direct ocean capture", "ocean fertilization",
        "artificial upwelling and downwelling",
    ),
    "oae_treatment_type": _terms(
        "electrochemical alkalinity addition", "mineral alkalinity addition",
        "dissolved alkalinity addition", "river alkalinity addition",
        "coastal enhanced weathering",
    ),
    "alkalinity_feedstock_type": _terms(
        "olivine", "potassium hydroxide", "lime", "portlandite",
        "calcium carbonate", "anorthite", "dolomite", "periclase", "brucite",
        "magnesite", "forsterite", "sodium hydroxide", "natrite", "nahcolite",
    ),
    "sediment_floor_setting": _terms(
        "River", "Estuary", "Continental Shelf", "Slope", "Abyssal Plain"),
    "sediment_type": _terms(
        "Mud", "Clay", "Silt", "Sand", "Gravel", "Ooze", "Mixed", "Other"),
    "sediment_sampling_method": _terms(
        "Core", "Grab", "Dredging", "Drilling", "Other"),
    "dataset_type": _terms(
        "Individual data collection", "Data compilation", "Gridded product"),
    "dataset_data_type": _terms("Natural", "Manipulated", "Model Output", "Social"),
    "mcdr": [
        {"value": "true", "label": "Yes"},
        {"value": "false", "label": "No"},
    ],
    "field_trial_phase": _terms("baseline", "control", "intervention"),
    "seawater_source": _terms("natural", "artificial"),
    "seawater_treatment": _terms("filtered", "sterilized", "UVed", "other", "none"),
    # calibration_location (calibration.xsd): the XSD enumerates exactly these
    # three UPPERCASE tokens; the stored value must be one of them verbatim, so
    # value and label are identical rather than a friendlier title-cased label.
    "calibration_location": _terms("FACTORY", "LAB", "FIELD"),
}


def vocab_options(vocab_id: str) -> list[dict]:
    """Options [{value,label}] for a vocabulary id (empty if unknown)."""
    return VOCAB.get(vocab_id, [])


def vocab_labels(vocab_id: str) -> list[str]:
    """Just the labels: autocomplete suggestions for free-text vocab fields."""
    return [o["label"] for o in VOCAB.get(vocab_id, [])]


# Three-state yes/no for an OPTIONAL schema boolean. A two-state checkbox cannot
# say "not supplied", so an untouched one used to be captured as an explicit
# False and written to XML as `false`. The select's "" choice is the unset
# answer; the control renders the stored bool through scalar_formats.bool_text
# and the tab's capture parses it back through parse_optional_bool.
BOOLEAN_VALUE_TYPE = "boolean"
BOOLEAN_CHOICES: list[dict] = [
    {"value": "", "label": "Not supplied"},
    {"value": "true", "label": "Yes"},
    {"value": "false", "label": "No"},
]


def boolean_select(name: str, label: str, **extra) -> dict:
    """One descriptor leaf for an optional boolean: a `select` carrying the
    `value_type` marker the form engine, capture, pristine state and validator
    key off. `extra` passes through help/required/requiredWhen unchanged."""
    return {
        "kind": "select",
        "value_type": BOOLEAN_VALUE_TYPE,
        "name": name,
        "label": label,
        "options": BOOLEAN_CHOICES,
        **extra,
    }
