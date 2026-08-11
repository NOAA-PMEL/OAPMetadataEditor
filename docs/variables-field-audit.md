# Variables tab — field-coverage audit (template rows 126–458)

Produced as Step C1 of the Variables-tab architecture refactor (see
`C:\Users\malib\.claude\plans\i-am-refactoring-the-curious-llama.md`). **This is a report only — no
descriptor files were changed to produce this document.** Gaps found here are closed separately in
Step C2, each edit traceable back to a row in this document.

## Methodology

- **Authoritative sources, in priority order** (per CLAUDE.md's locked rule — "the docx wins"):
  1. `designref/OCADS_XML_Schema (V2.0).docx` — XML element names, nesting, and attributes. The docx
     embeds a complete annotated example `<variables_by_type>` XML instance covering all six types;
     that embedded sample (not prose) is what "Expected v4.9 XML path" below is read from.
  2. `designref/Metadata_template_4.9.xlsx` (single sheet, internally labelled "Version 4.8" despite
     the filename — this mismatch is itself a pre-existing note-worthy oddity in the source file, not
     an error introduced here) — field labels, required flags, controlled-vocabulary tags, help text.
  3. `designref/LQ_Variables.xml` and `frontend_dash/shared/sample_records/newxml1.xml` /
     `newxml2.xml` — real sample records, used only as corroboration; they lose to the docx on any
     conflict (see the `xsi:type` naming-drift note below, where they do conflict).
- **Scope**: template rows 126–458 — the six polymorphic variable types (`std_observed_variable`,
  `DIC`, `TALK`, `pH`, `co2_continuous_variable`, `co2_discrete_variable`), each backed by one
  `frontend_dash/descriptors/*_variable.py` file and rendered by the shared form engine
  (`frontend_dash/shared/form_engine.py`).
- **Verdict categories**: `OK`, `MISSING` (not in the descriptor at all), `MISLABELED` (present but
  label materially differs in meaning, not just wording), `WRONG PATH` (present but nested/named
  differently than the docx's XML structure implies), `WRONG KIND` (e.g. a controlled-vocabulary field
  implemented as free text, or a repeatable field implemented as single-value), `MISSING VOCAB`
  (template tags `[controlled vocabulary]` but the descriptor has no `vocabulary` key, or no matching
  entry exists in `descriptors/vocab.py` at all).
- Several findings recur identically across multiple types (the same nesting mistake copy-pasted
  across descriptors). Rather than re-explain each, the **Cross-cutting findings** section below groups
  them; the per-type tables still list every occurrence at its own row for completeness.

---

## Cross-cutting findings (appear in more than one type)

### 1. `units` has no controlled vocabulary anywhere (MISSING VOCAB — all 6 types)
Every type's template row for "Variable unit" is tagged `[controlled vocabulary]`, but every
descriptor implements `units` as a plain `kind: "text"` field, and **no `units` key exists in
`descriptors/vocab.py` at all** (confirmed directly: `vocab.py` has 21 keys, zero contain "unit").
Affects: std_observed_variable (row 128), DIC (175), TALK (223), pH (row inside §35's identity card,
not separately numbered above but present), co2_continuous_variable (327), co2_discrete_variable (411).
This is the single largest, most consistent gap in the whole audit — worth prioritizing in Step C2 if
a suitable vocabulary can be sourced (the xlsx's own unit examples, e.g. "μmol/kg SW", "degrees
Celsius", suggest a real controlled list exists upstream; it needs sourcing, not fabricating).

### 2. `observation_type` implemented as single-value despite template's "(repeatable)" tag (WRONG KIND — 6 of 6 types)
Every type's template row explicitly says "Observation type … (repeatable)", but every descriptor has
`observation_type` as a single `kind: "vocab"` field, not a `kind: "array"`. Flagged at moderate
confidence in all three sub-audits — the docx's own illustrative XML sample happens to show only one
`<observation_type>` value per variable in every block, which is consistent with either reading
(a schema that permits repetition doesn't have to demonstrate it in one illustrative sample). Treat as
a real but lower-severity gap; verify against the actual XSD element `maxOccurs` (not available in this
audit's sources) before committing to a fix in Step C2.

### 3. Calibration's `frequency` nested one level too deep, inside `method_reference` (WRONG PATH — 5 of 6 types)
The docx's XML sample consistently shows `<calibration><method_reference><description>...
</method_reference><frequency>...</frequency></calibration>` — i.e. `frequency` is a **sibling** of
`method_reference`, not its child. Every descriptor except `co2_discrete_variable.py` instead nests it
as `method_reference`'s child (`...calibration.method_reference.frequency`).
**Independently verified directly in code** (not just trusted from the sub-audit): confirmed in
`ph_variable.py` (frequency nested inside `method_reference`'s `children`, lines 176–186) and confirmed
**correctly implemented** as a `method_reference` sibling in `co2_discrete_variable.py` (lines 178–188)
— proving both that the bug is real and that the correct shape is already known-working elsewhere in
this same codebase, which should make the Step C2 fix mechanical and low-risk. Affects:
std_observed_variable (row 155), DIC (202), TALK (250), pH (301), co2_continuous_variable (380).
`co2_discrete_variable` (435) is already correct — do not touch it.

### 4. `reported_values_adjusted_to_crm` nested one level too deep, inside `certified_reference_material` (WRONG PATH — std_observed_variable, DIC, and — needs re-check — TA/pH/co2 types)
The docx shows this as a sibling of `certified_reference_material` inside `calibration`. Confirmed by
the first sub-audit for `std_observed_variable` (row 162) and `DIC` (row 209). The TA/pH sub-audit did
not separately call this out as a distinct row (TA/pH's CRM section is shorter in the template), and
the pCO2 sub-audit's CRM section doesn't include this field at all (pCO2 types don't have a CRM
sub-block per their own template rows) — so this specific bug is likely confined to
`std_observed_variable.py` and `dic_variable.py`. **Re-verify both nesting depths directly against
each file before fixing in Step C2**, the same way finding #3 was independently re-verified above.

### 5. `xsi:type` naming drift (informational only, D7 — not a descriptor bug)
`designref/LQ_Variables.xml` and `frontend_dash/shared/sample_records/newxml1.xml` / `newxml2.xml` use
`_measured`-suffixed `xsi:type`s for the carbon-system types (`DIC_measured`, `TA_measured`,
`pH_measured`), while the docx and `descriptors/variable_types.py` correctly use the bare names (`DIC`,
`TALK`, `pH`) — confirmed independently by all three sub-audits, consistent with the earlier
architecture audit (this document's plan, §1.7 D7). **No action needed** — per CLAUDE.md, the docx
wins, and the descriptors already match the docx. Flagged here only so it isn't rediscovered as a
"new" issue later; the real open item is reconciling it with Patrick's backend, not a client fix.

### 6. `conversion_software.package_name` missing (all types with a `sensor_data_conversion` block)
The docx's XML sample consistently shows `<conversion_software><package_name>...</package_name>
<version>...</version></conversion_software>`, but every descriptor with this block
(`std_observed_variable`, `DIC`, `TALK`, `pH`, `co2_continuous_variable`) only has `version`, never
`package_name`. **No template row covers this field either** — it's a docx-only gap (the xlsx never
asked for a software package name, only a version), so it sits in a gray zone: the docx wins per the
locked rule, but there's no row-126–458 citation to anchor a Step C2 edit to. Recommend flagging for a
product decision rather than auto-adding in Step C2, since Step C2's own rule is "every edit must cite
its template row" and this field has none.

### 7. Dead descriptor config (D6, informational — matches the pending Dataset Information/citation audit)
`itemLabel` appears in array fields across the variable descriptors (e.g. `ph_variable.py`'s
`calibration_history` array, `co2_*_variable.py`'s `standard_gases`) but is **never read** by
`shared/form_engine.py` — confirmed in the earlier architecture audit (Part 1, §1.7 D6 of the refactor
plan). Same status as `docs/dataset-information-tab-refactor-handoff.md`'s equivalent finding for
Citation: flag, do not delete.

---

## §32 — Observed property / `std_observed_variable` (template rows 126–172)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 126 | Variable abbreviation in data files | Y | — | `dataset_variable_names.term[]` | Yes | `dataset_variable_names` (array/text) | OK — required flag not enforced (no `required` on the array) |
| 127 | Variable full name | Y | Yes | `standard_name.term` | Yes | `standard_name.term`, vocab, required=True | OK |
| 128 | Variable unit | Y | Yes | `units` | Yes | `units`, text | **MISSING VOCAB** (cross-cutting #1) |
| 129 | Measured or calculated | N | Yes | (implicit — `measured`/`calculated` block presence) | Yes | `reporting_method`, select, inline options | MISSING VOCAB (minor) |
| 130 | Calculation method and parameters | N | — | `calculated.calculation.calculation_method.description` | Yes | same, textarea | OK |
| 131 | Method to calculate reported values from raw data | N | — | `analysis.sensor_data_conversion.conversion_calculation_method` | Yes | same, text | OK |
| 132 | Software version for the calculation | N | — | `analysis.sensor_data_conversion.conversion_software.version` | Yes | same, text | OK (cross-cutting #6: sibling `package_name` missing) |
| 133 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | `observation_type`, vocab, single-value | **WRONG KIND** (cross-cutting #2) |
| 134 | Discrete or continuous | N | Yes | `measured.sampling@type` (attribute) | Yes | top-level `discrete_or_continuous`, select | **WRONG PATH** (low confidence — see notes) |
| 135 | Sampling method | N | — | `measured.collection_method` | Yes | same, text | OK |
| 136 | Sampling instrument type | N | Yes | `measured.collection_instrument_type` | Yes | same, vocab | OK |
| 137 | Sample preservation — Preservative used | N | — | `measured.sampling.sample_preservation.preservative` | Yes | same, text | OK |
| 138 | — Preservative volume | N | — | `...sample_preservation.volume` | Yes | same, text | OK |
| 139 | — Preservative correction description | N | — | `...sample_preservation.correction_description` | Yes | same, text | OK |
| 140 | Sample storage — Method description | N | — | `...sample_storage.method_description` | Yes | same, text | OK |
| 141 | — Container volume | N | — | `...sample_storage.container_volume` | Yes | same, text | OK |
| 142 | — Headspace volume | N | — | `...sample_storage.headspace_volume` | Yes | same, text | OK (template says "Headerspace", a template typo) |
| 143 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 144 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 145 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 146 | Analyzing instrument type | N | Yes | `analysis.analyzing_instrument.type` | Yes | same, vocab | OK |
| 147 | — Manufacturer | N | — | `...analyzing_instrument.manufacturer` | Yes | same | OK |
| 148 | — Model | N | — | `...analyzing_instrument.model` | Yes | same | OK |
| 149 | — Serial number | N | — | `...analyzing_instrument.serial` | Yes | same | OK |
| 150 | — Precision | N | — | `...analyzing_instrument.precision` | Yes | same | OK (docx shows a `units=` attribute, not captured — minor) |
| 151 | — Accuracy | N | — | `...analyzing_instrument.accuracy` | Yes | same | OK (same units-attribute nuance) |
| 152 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 153 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 154 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 155 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling of `method_reference`) | Yes | `...calibration.method_reference.frequency` | **WRONG PATH** (cross-cutting #3) |
| 156–158 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{description,date,location}` | Yes | same (array) | OK |
| 159 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 160 | CRM — Manufacturer | N | — | `...certified_reference_material.manufacturer` | Yes | same, text | OK |
| 161 | — Batch number | N | — | `...certified_reference_material.batch_number` | Yes | same, text | OK |
| 162 | — Reported values adjusted to CRM? | N | — | `...calibration.reported_values_adjusted_to_crm` (sibling of `certified_reference_material`) | Yes | `...certified_reference_material.reported_values_adjusted_to_crm` | **WRONG PATH** (cross-cutting #4) |
| 163 | Field replicate information | N | — | `measured.sampling.field_replicate_info` | Yes | same, text | OK |
| 164 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 165 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK (units attribute not captured — minor) |
| 166 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 167 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 168 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 169–170 | Researcher who measured — Name / Institution | N | Yes | `measurement_researcher` (@object_id) + role/comment | Yes (by design) | `.object_id` personSelect + `.role`/`.comment`; Institution via Person record | OK — deliberate architecture |
| 171–172 | Researcher who QCed — Name / Institution | N | Yes | `qc_researcher` (@object_id) + role/comment | Yes (by design) | same pattern | OK — deliberate architecture |

**Additional notes for §32**: `role`/`comment` on both researcher fields exist in the schema/descriptor
without a dedicated template row (legitimate, just not itemized in the xlsx).

---

## §33 — Dissolved Inorganic Carbon / `DIC` (template rows 173–220)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 173 | Variable abbreviation in data files | N | — | `dataset_variable_names.term[]` | Yes | same (array/text) | OK |
| 174 | Variable full name | Y | Yes | `standard_name.term` | Yes | same, vocab, required=True | OK |
| 175 | Variable unit | N | Yes | `units` | Yes | same, text | **MISSING VOCAB** (cross-cutting #1) |
| 176 | Measured or calculated | N | Yes | (implicit) | Yes | `reporting_method`, select | MISSING VOCAB (minor) |
| 177 | Calculation method and parameters | N | — | `calculated.calculation.calculation_method.description` | Yes | same, textarea | OK |
| 178 | Method to calculate reported values from raw data | N | — | `analysis.sensor_data_conversion.conversion_calculation_method` | Yes | same, text | OK |
| 179 | Software version for the calculation | N | — | `...conversion_software.version` | Yes | same, text | OK (cross-cutting #6) |
| 180 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | single-value vocab | **WRONG KIND** (cross-cutting #2) |
| 181 | Discrete or continuous | N | Yes | `measured.sampling@type` | **No** | — | **MISSING** — absent entirely from `dic_variable.py` |
| 182 | Sampling method | N | — | `measured.collection_method` | Yes | same, text | OK |
| 183 | Sampling instrument type | N | Yes | `measured.collection_instrument_type` | Yes | same, vocab | OK |
| 184 | Sample preservation — Preservative used | N | — | `measured.sampling.sample_preservation.preservative` | Yes | same, text | OK |
| 185 | — Preservative volume | N | — | `...sample_preservation.volume` | Yes | same | OK |
| 186 | — Preservative correction description | N | — | `...sample_preservation.correction_description` | Yes | same | OK |
| 187 | Sample storage — Method description | N | — | `...sample_storage.method_description` | Yes | same | OK |
| 188 | — Container volume | N | — | `...sample_storage.container_volume` | Yes | same | OK |
| 189 | — Headspace volume | N | — | `...sample_storage.headspace_volume` | Yes | same | OK |
| 190 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 191 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 192 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 193 | Analyzing instrument type | N | Yes | `analysis.analyzing_instrument.type` | Yes | same, vocab | OK |
| 194 | — Manufacturer | N | — | `...analyzing_instrument.manufacturer` | Yes | same | OK |
| 195 | — Model | N | — | `...analyzing_instrument.model` | Yes | same | OK |
| 196 | — Serial number | N | — | `...analyzing_instrument.serial` | Yes | same | OK |
| 197 | — Precision | N | — | `...analyzing_instrument.precision` | Yes | same | OK |
| 198 | — Accuracy | N | — | `...analyzing_instrument.accuracy` | Yes | same | OK |
| 199 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 200 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 201 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 202 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling) | Yes | `...calibration.method_reference.frequency` | **WRONG PATH** (cross-cutting #3) |
| 203–205 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{description,date,location}` | Yes | same (array) | OK |
| 206 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 207 | CRM — Manufacturer | N | — | `...certified_reference_material.manufacturer` | Yes | same, text | OK |
| 208 | — Batch number | N | — | `...certified_reference_material.batch_number` | Yes | same, text | OK |
| 209 | — Reported values adjusted to CRM? | N | — | `...calibration.reported_values_adjusted_to_crm` (sibling) | Yes | `...certified_reference_material.reported_values_adjusted_to_crm` | **WRONG PATH** (cross-cutting #4) |
| 210 | Magnitude of blank correction | N | — | `blank_correction` (root) | Yes | `blank_correction`, text | OK |
| 211 | Field replicate information | N | — | `measured.sampling.field_replicate_info` | Yes | same, text | OK |
| 212 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 213 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK |
| 214 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 215 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 216 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 217–218 | Researcher who measured — Name / Institution | N | Yes | `measurement_researcher` (@object_id) + role/comment | Yes (by design) | personSelect + role/comment | OK |
| 219–220 | Researcher who QCed — Name / Institution | N | Yes | `qc_researcher` (@object_id) + role/comment | Yes (by design) | same pattern | OK |

---

## §34 — Total Alkalinity / `TALK` (template rows 221–270)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 221 | Variable abbreviation in data files | N | — | `dataset_variable_names.term[]` | Yes | same | OK |
| 222 | Variable full name | Y | Yes | `standard_name.term` | Yes | same, vocab, required=True | OK |
| 223 | Variable unit | N | Yes | `units` | Yes | same, text | **MISSING VOCAB** (cross-cutting #1) |
| 224 | Measured or calculated | N | Yes | (implicit) | Yes | `reporting_method`, select | MISSING VOCAB (minor) |
| 225 | Calculation method and parameters | N | — | `calculated.calculation.calculation_method.description` | Yes | same, textarea | OK |
| 226 | Method to calculate reported values from raw data | N | — | `analysis.sensor_data_conversion.conversion_calculation_method` | Yes | same, text | OK |
| 227 | Software version for the calculation | N | — | `...conversion_software.version` | Yes | same, text | OK (cross-cutting #6) |
| 228 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | single-value vocab | **WRONG KIND** (cross-cutting #2) |
| 229 | Discrete or continuous | N | Yes | `sampling@type` | Yes | top-level `discrete_or_continuous`, select | **WRONG PATH** (low confidence) |
| 230 | Sampling method | N | — | `measured.collection_method` | Yes | same, text | OK |
| 231 | Sampling instrument type | N | Yes | `measured.collection_instrument_type` | Yes | same, vocab | OK |
| 232–234 | Sample preservation — Preservative used / volume / correction | N | — | `...sample_preservation.{preservative,volume,correction_description}` | Yes | same | OK |
| 235–237 | Sample storage — Method / Container volume / Headspace volume | N | — | `...sample_storage.{method_description,container_volume,headspace_volume}` | Yes | same | OK |
| 238 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 239 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 240 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 241 | Analyzing instrument type | N | Yes | `analysis.analyzing_instrument.type` | Yes | same, vocab | OK |
| 242–246 | Manufacturer / Model / Serial / Precision / Accuracy | N | — | `...analyzing_instrument.{manufacturer,model,serial,precision,accuracy}` | Yes | same | OK |
| 247 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 248 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 249 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 250 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling) | Yes | `...calibration.method_reference.frequency` | **WRONG PATH** (cross-cutting #3) |
| 251–253 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{...}` | Yes | same (array) | OK |
| 254 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 255 | CRM — Manufacturer | N | — | `...certified_reference_material.manufacturer` | Yes | same, text | OK |
| 256 | — Batch number | N | — | `...certified_reference_material.batch_number` | Yes | same, text | OK |
| 257 | — Reported values adjusted to CRM? | N | — | `...calibration.reported_values_adjusted_to_crm` (sibling) | Yes | `...certified_reference_material.reported_values_adjusted_to_crm` | **WRONG PATH** (cross-cutting #4 — TA occurrence, re-verify nesting depth directly before fixing) |
| 258 | Cell type (open or closed) | N | — | `cell_type` (root) | Yes | `cell_type`, select | OK |
| 259 | Curve fitting method | N | — | `curve_fitting` (root) | Yes | same, text | OK |
| 260 | Magnitude of blank correction | N | — | `blank_correction` (root) | Yes | same, text | OK |
| 261 | Field replicate information | N | — | `measured.sampling.field_replicate_info` | Yes | same, text | OK |
| 262 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 263 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK |
| 264 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 265 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 266 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 267–268 | Researcher who measured — Name / Institution | N | Yes | `measurement_researcher` (@object_id) + role/comment | Yes (by design) | personSelect + role/comment | OK |
| 269–270 | Researcher who QCed — Name / Institution | N | Yes | `qc_researcher` (@object_id) + role/comment | Yes (by design) | same pattern | OK |

**TA calibration-scope claim (CLAUDE.md) — CONFIRMED**: TA's calibration correctly omits the pH-only
`pH_standards` / `pH_indicator_dye` / `temperature_calibration`, and TA's titration-specific
`cell_type` / `curve_fitting` / `blank_correction` are correctly implemented as top-level siblings of
`analysis` (not nested under a JSON "titration" key). Verified directly against both the docx and
`ta_variable.py`.

---

## §35 — pH (template rows 271–324)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 271 | Variable abbreviation in data files | N | — | `dataset_variable_names.term[]` | Yes | same | OK |
| 272 | Variable full name | Y | Yes | `standard_name.term` | Yes | same, vocab, required=True | OK |
| 273 | pH scale | N | Yes | `ph_scale` (root) | Yes | same, vocab | OK |
| 274 | At what temperature was pH reported | N | — | `ph_report_temperature` (root) | Yes | same, text | OK |
| 275 | Measured or calculated | N | Yes | (implicit) | Yes | `reporting_method`, select | MISSING VOCAB (minor) |
| 276 | Calculation method and parameters | N | — | `calculated.calculation.calculation_method.description` | Yes | same, textarea | OK |
| 277 | Method to calculate reported values from raw data | N | — | `analysis.sensor_data_conversion.conversion_calculation_method` | Yes | same, text | OK |
| 278 | Software version for the calculation | N | — | `...conversion_software.version` | Yes | same, text | OK (cross-cutting #6) |
| 279 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | single-value vocab | **WRONG KIND** (cross-cutting #2) |
| 280 | Discrete or continuous | N | Yes | `sampling@type` | Yes | top-level `discrete_or_continuous`, select | **WRONG PATH** (low confidence) |
| 281 | Sampling method | N | — | `measured.collection_method` | Yes | same, text | OK |
| 282 | Sampling instrument type | N | Yes | `measured.collection_instrument_type` | Yes | same, vocab | OK |
| 283–285 | Sample preservation — Preservative used / volume / correction | N | — | `...sample_preservation.{...}` | Yes | same | OK |
| 286–288 | Sample storage — Method / Container volume / Headspace volume | N | — | `...sample_storage.{...}` | Yes | same | OK |
| 289 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 290 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 291 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 292 | Analyzing instrument type | N | Yes | `analysis.analyzing_instrument.type` | Yes | same, vocab | OK |
| 293–297 | Manufacturer / Model / Serial / Precision / Accuracy | N | — | `...analyzing_instrument.{...}` | Yes | same | OK |
| 298 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 299 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 300 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 301 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling) | Yes | `...calibration.method_reference.frequency` | **WRONG PATH** (cross-cutting #3 — independently re-verified in code, see above) |
| 302–304 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{...}` | Yes | same (array) | OK |
| 305 | pH values of the standards | N | — | `...calibration.pH_standards[].value` | Yes | same (array) | OK |
| 306 | Temperature of calibration | N | — | `...calibration.temperature_calibration` | Yes | same, text | OK (docx `units=` attribute not captured — minor) |
| 307 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 308 | Type of pH dye | N | — | `...calibration.pH_indicator_dye.type` | Yes | same, text | OK |
| 309 | Manufacture of pH dye | N | — | `...pH_indicator_dye.manufacturer` | Yes | same, text | OK |
| 310 | Whether the dye is purified or not | N | — | `...pH_indicator_dye.purified` | Yes | same, select Yes/No | OK |
| 311 | Correction for unpurified dye | N | — | `...pH_indicator_dye.correction` | Yes | `...pH_indicator_dye.unpurified_correction` | **WRONG PATH** — element name differs (`correction` vs `unpurified_correction`); independently verified in code |
| 312 | Dye correction method | N | — | `...pH_indicator_dye.correction_method` | Yes | `...pH_indicator_dye.dye_correction_method` | **WRONG PATH** — element name differs (`correction_method` vs `dye_correction_method`); independently verified in code |
| 313 | Temperature of pH measurement | N | — | `measurement_temperature` (root) | Yes | same, text | OK |
| 314 | Temperature correction method | N | — | `temperature_correction_method` (root) | Yes | same, text | OK |
| 315 | Field replicate information | N | — | `measured.sampling.field_replicate_info` | Yes | same, text | OK |
| 316 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 317 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK |
| 318 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 319 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 320 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 321–322 | Researcher who measured — Name / Institution | N | Yes | `measurement_researcher` (@object_id) + role/comment | Yes (by design) | personSelect + role/comment | OK |
| 323–324 | Researcher who QCed — Name / Institution | N | Yes | `qc_researcher` (@object_id) + role/comment | Yes (by design) | same pattern | OK |

---

## §36 — xCO2/pCO2/fCO2 continuous / `co2_continuous_variable` (template rows 325–408)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 325 | Variable abbreviation in data files | N | — | `dataset_variable_names.term[]` | Yes | same | OK |
| 326 | Variable full name | Y | Yes | `standard_name.term` | Yes | same, vocab, required=True | OK |
| 327 | Variable unit | N | Yes | `units` | Yes | same, text | **MISSING VOCAB** (cross-cutting #1) |
| 328 | At what temperature was fCO2 reported | N | — | `co2_report_temperature` (root) | Yes | same, text | OK |
| 329 | Measured or calculated | N | Yes | (implicit) | Yes | `reporting_method`, select | OK (inline binary, consistent w/ other types) |
| 330 | Calculation method and parameters | N | — | `calculated.calculation.calculation_method.description` | Yes | same, textarea | OK |
| 331 | Method to calculate reported values from raw data | N | — | `analysis.sensor_data_conversion.conversion_calculation_method` | Yes | same, text | OK |
| 332 | Software version for the calculation | N | — | `...conversion_software.version` | Yes | same, text | OK (cross-cutting #6) |
| — | *(docx only)* Software package name | N | — | `...conversion_software.package_name` | **No** | — | **MISSING** (cross-cutting #6, no template row to cite) |
| 333 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | single-value vocab | **WRONG KIND** (cross-cutting #2) |
| 334 | Discrete or continuous [hardcoded to continuous] | N | — | n/a (structural) | Correctly omitted | — | OK |
| — | *(docx only)* Sampling instrument type | N | Yes | `measured.collection_instrument_type` | **No** | — | **MISSING** — present in docx sample and in the discrete descriptor's equivalent field; absent from continuous |
| 335 | Location of seawater intake | N | — | `measured.sampling.intake.location` | Yes | same, text | OK |
| 336 | Depth of seawater intake | N | — | `measured.sampling.intake.depth` | Yes | same, text | OK |
| 337 | Drying method for CO2 gas | N | — | `co2_drying_method` (root) | Yes | same, text | OK |
| 338 | Equilibrator type | N | Yes | `equilibrator.type` | Yes | same, vocab | OK |
| 339 | Equilibrator volume (L) | N | — | `equilibrator.volume` | Yes | same, text | OK |
| 340 | Vented or not | N | — | `equilibrator.vented` | Yes | same, checkbox | OK |
| 341 | Water flow rate (L/min) | N | — | `equilibrator.water_flow_rate` | Yes | same, text | OK |
| 342 | Headspace gas flow rate (L/min) | N | — | `equilibrator.gas_flow_rate` | Yes | same, text | OK |
| 343–350 | Eq. temperature sensor — Location/Manufacturer/Model/Serial/Accuracy/Precision/Calibration/Comments | N | — | `eq_temperature_measurement.{sensor_location,sensor.*,comments}` | Yes | same | OK |
| 351–358 | Eq. pressure sensor — same 8 sub-fields | N | — | `eq_pressure_measurement.{...}` | Yes | same | OK |
| 359–366 | Atm. pressure sensor — same 8 sub-fields | N | — | `atm_pressure_measurement.{...}` | Yes | same | OK |
| 367 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 368 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 369 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 370 | Detector type | N | Yes | `analysis.gas_detector.type` | Yes | same, vocab | OK |
| 371–376 | Manufacturer / Model / Serial / Measurement frequency / Precision / Accuracy | N | — | `analysis.gas_detector.{...}` | Yes | same | OK |
| 377 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 378 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 379 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 380 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling) | Yes | `...calibration.method_reference.frequency` | **WRONG PATH** (cross-cutting #3 — discrete's sibling descriptor has this right) |
| 381–383 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{...}` | Yes | same (array) | OK |
| 384 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 385 | Calibration temperature | N | — | `...calibration.calibration_temperature` | Yes | same, text | OK |
| 386 | Standard gas info / # of non-zero standards | N | — | `...calibration.standard_gases` (array; count implicit) | Yes | `standard_gases.gases[]` | OK — ambiguous, see notes |
| 387–389 | Manufacturer / Concentration / Uncertainty of standard gas | N | — | `standard_gases.gases[].{manufacturer,concentration,uncertainty}` | Yes | same | OK |
| 390 | Traceability to WMO standards | N | — | `standard_gases.wmo_traceable` | Yes | same, checkbox | OK |
| 391 | Method to calculate pCO2 from xCO2 | N | — | `xco2_pco2_calculation_method` (root) | Yes | same, text | OK |
| 392 | Method to calculate fCO2 from pCO2 | N | — | `pco2_fco2_calculation_method` (root) | Yes | same, text | OK |
| 393 | Water vapor correction method | N | — | `water_vapor_correction_method` (root) | Yes | same, text | OK |
| 394 | Temperature correction method | N | — | `temperature_correction_method` (root) | Yes | same, text | OK |
| 395 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 396 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK |
| 397 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 398 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 399 | CO2 in Marine Air — Measured or not | N | Yes | `atm_co2@measured` (attribute in docx) | Yes | `atm_co2.measured`, select | OK — JSON child field vs. XML attribute; flag for Patrick's mapper, not a descriptor bug |
| 400–403 | Measurement interval / Location / Height / Drying method | N | — | `atm_co2.{measurement_interval,location,height,drying_method}` | Yes | same | OK |
| 404 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 405–406 | Researcher who measured — Name / Institution | N | Yes | `measurement_researcher` (@object_id) | Yes (by design) | personSelect + role/comment | OK |
| 407–408 | Researcher who QCed — Name / Institution | N | — | `qc_researcher` (@object_id) | Yes (by design) | same pattern | OK |

**Extra field not tied to any template row**: `calculated.calculation.calculation_method.reference
.description` (a "Reference" textarea) exists in `co2_continuous_variable.py` but has no template row
and no docx element — the reference `pH`/other descriptors' equivalent `calculation_method` group has
only a bare `description`. Not necessarily wrong, flagged for awareness only.

---

## §37 — pCO2/fCO2 discrete / `co2_discrete_variable` (template rows 409–458)

| Row | Label (template) | Required? | Vocabulary | Expected v4.9 XML path | In descriptor? | Descriptor path / kind | Verdict |
|---|---|---|---|---|---|---|---|
| 409 | Variable abbreviation in data files | N | — | `dataset_variable_names.term[]` | Yes | same | OK |
| 410 | Variable full name | Y | Yes | `standard_name.term` | Yes | same, vocab, required=True | OK |
| 411 | Variable unit | N | Yes | `units` | Yes | same, text | **MISSING VOCAB** (cross-cutting #1) |
| 412 | At what temperature was pCO2 reported | N | — | `co2_report_temperature` (root) | Yes | same, text | OK |
| 413 | Observation type (repeatable) | N | Yes | `observation_type[]` | Partial | single-value vocab | **WRONG KIND** (cross-cutting #2) |
| 414 | Discrete or continuous [hardcoded to discrete] | N | — | n/a (structural) | Correctly omitted | — | OK |
| 415 | Sampling method | N | — | `measured.collection_method` | Yes | same, text | OK |
| 416 | Sampling instrument type | N | Yes | `measured.collection_instrument_type` | Yes | same, vocab | OK |
| 417–419 | Sample preservation — Preservative used / volume / correction | N | — | `...sample_preservation.{...}` | Yes | same | OK |
| 420–422 | Sample storage — Method / Container volume / Headspace volume | N | — | `...sample_storage.{...}` | Yes | same | OK |
| 423 | Analyzing method | N | — | `analysis.method.description` | Yes | same, textarea | OK |
| 424 | Method reference (citation) | N | — | `analysis.method.reference` | Yes | same, text | OK |
| 425 | Deviations from method | N | — | `analysis.deviations_from_method` | Yes | same, text | OK |
| 426 | Detector type | N | Yes | `analysis.gas_detector.type` | Yes | same, vocab | OK |
| 427–431 | Manufacturer / Model / Serial / Precision / Accuracy | N | — | `analysis.gas_detector.{...}` | Yes | same | OK |
| 432 | Calibration — Factory/lab/field | N | — | `...calibration.type` | Yes | same, text | OK |
| 433 | — Calibration technique description | N | — | `...calibration.description` | Yes | same, textarea | OK |
| 434 | — Calibration method reference | N | — | `...calibration.method_reference.description` | Yes | same, text | OK |
| 435 | — Frequency of Calibration | N | — | `...calibration.frequency` (sibling) | Yes | `...calibration.frequency` | **OK — correct**, unlike the other 5 types (cross-cutting #3: this is the type that got it right) |
| 436–438 | Calibration history — Description / Date / Location | N | — | `...calibration_history[].{...}` | Yes | same (array) | OK |
| 439 | Calibration certificate info | N | — | `...calibration.calibration_certificate_info` | Yes | same, text | OK |
| 440 | Temperature of calibration | N | — | `...calibration.calibration_temperature` | Yes | same, text | OK |
| 441 | Standard gas info / # of non-zero standards | N | — | `standard_gases` (array; count implicit) | Yes | `standard_gases.gases[]` | OK — ambiguous, see notes |
| 442–444 | Manufacturer / Concentration / Uncertainty of standard gas | N | — | `standard_gases.gases[].{...}` | Yes | same | OK |
| 445 | Traceability to WMO standards | N | — | `standard_gases.wmo_traceable` | Yes | same, checkbox | OK |
| 446 | Temperature of measurement | N | — | `measurement_temperature` (root) | Yes | same, text | OK |
| 447 | Water vapor correction method | N | — | `water_vapor_correction_method` (root) | Yes | same, text | OK |
| 448 | Temperature correction method | N | — | `temperature_correction_method` (root) | Yes | same, text | OK |
| 449 | Field replicate information | N | — | `measured.sampling.field_replicate_info` | Yes | same, text | OK |
| 450 | QC steps taken | N | — | `qc_steps_taken` (root) | Yes | same, textarea | OK |
| 451 | Uncertainty | N | — | `overall_uncertainty.value` | Yes | same, text | OK |
| 452 | How was the uncertainty defined | N | — | `overall_uncertainty.uncertainty_description` | Yes | same, text | OK |
| 453 | Weather or climate quality | N | Yes | `appropriate_use_quality` (root) | Yes | same, vocab | OK |
| 454 | Other detailed information | N | — | `additional_information` (root) | Yes | same, textarea | OK |
| 455–456 | Researcher who measured — Name / Institution | N | — | `measurement_researcher` (@object_id) | Yes (by design) | personSelect + role/comment | OK |
| 457–458 | Researcher who QCed — Name / Institution | N | — | `qc_researcher` (@object_id) | Yes (by design) | same pattern | OK |

**§36 vs §37 structural claim (CLAUDE.md) — CONFIRMED**: continuous uniquely has `co2_drying_method`,
`atm_co2`, `xco2_pco2_calculation_method`, `pco2_fco2_calculation_method`, `equilibrator`, the three
sensor sub-blocks, `analysis.gas_detector.measurement_frequency`, `analysis.sensor_data_conversion`,
and the `calculated` card; discrete uniquely has `measurement_temperature` (root) and the
`sample_preservation`/`sample_storage`/`field_replicate_info` sampling sub-block. Both match the xlsx
row ranges and the docx XML samples.

---

## Summary of genuine defects (priority order for Step C2)

1. **`units` missing a controlled vocabulary — all 6 types** (cross-cutting #1). Needs a sourced
   vocabulary list, not fabrication — flag for a product decision if no authoritative list is found in
   `designref/`.
2. **`calibration.frequency` nested one level too deep — 5 of 6 types** (cross-cutting #3). Mechanical
   fix: promote to a sibling of `method_reference`, matching `co2_discrete_variable.py`'s already-correct
   shape. Affects `std_observed_variable.py` (row 155), `dic_variable.py` (202), `ta_variable.py` (250),
   `ph_variable.py` (301), `co2_continuous_variable.py` (380).
3. **`reported_values_adjusted_to_crm` nested one level too deep** — confirmed for
   `std_observed_variable.py` (162) and `dic_variable.py` (209); re-verify TA/pH/co2 before including
   them (cross-cutting #4).
4. **pH dye field-name mismatches** — `ph_variable.py` rows 311–312: `unpurified_correction` should be
   `correction`, `dye_correction_method` should be `correction_method`, per the docx.
5. **`discrete_or_continuous` missing entirely from `DIC`** (row 181) — the other five types have the
   field (even if mispathed per #6 below); DIC has nothing.
6. **`discrete_or_continuous` top-level placement vs. docx's `sampling@type` attribute** — flagged at
   low confidence across std_observed/TA/pH/co2-continuous; likely a JSON-vs-XML-attribute mapping
   question for Patrick, not necessarily a client-side bug. Do not "fix" without confirming with the
   backend contract.
7. **`observation_type` single-value vs. template's "(repeatable)"** — all 6 types (cross-cutting #2).
   Lower priority; verify against the actual XSD `maxOccurs` before changing, since the docx's own
   illustrative sample doesn't demonstrate repetition either way.
8. **`co2_continuous_variable.py` missing `measured.collection_instrument_type`** (no template row
   number — appears in the docx sample and in the discrete descriptor, absent from continuous).
9. **`conversion_software.package_name` missing** across 5 types (cross-cutting #6) — no template row
   to cite; flag for a product decision rather than auto-adding.

Items with **no template row citation** (package_name, the extra `calculation_method.reference` field
in continuous) are explicitly **out of scope for a same-session Step C2 fix** per the plan's rule that
"every edit must cite its template row" — they're recorded here for a future, separately-scoped
decision.
