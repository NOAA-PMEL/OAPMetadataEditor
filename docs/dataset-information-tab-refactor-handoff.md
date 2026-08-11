# HANDOFF — Dataset Information (Citation) tab refactor

> **Status when this was written: plan approved, ZERO code changes made yet.** Only this repo's
> `docs/react-to-dash-migration.md` context was read and this handoff file was written. Give this
> whole file back to Claude to resume exactly where this session left off.
>
> A copy of the approved plan also lives at
> `C:\Users\malib\.claude\plans\drifting-jumping-cake.md` (same machine, persists across sessions) —
> this file is the self-contained version so it can be pasted/handed over directly.

## What to do first in the next session
1. Re-read this file in full before touching any code.
2. **Redo the regression baseline capture** (Step 0 below) — it was started but the output was
   written to an ephemeral per-session scratchpad directory that does **not** persist, so it must
   be re-captured as the literal first action, before any edit.
3. Then execute Steps 1–5 in order, verifying after each one, per "Plan" below.

---

## Task (verbatim intent)

Refactor **only** the Dataset Information tab of the SDIS Metaeditor 2.0 Dash app
(`frontend_dash/sections/citation/`, descriptor at `frontend_dash/descriptors/citation.py`).

- The tab's UI is **already approved and locked**. This is an **architecture-only refactor**:
  readability, maintainability, correctness, callback organization — **not** a redesign.
- Preserve exact appearance, layout, styling, responsiveness, interactions, field behavior,
  validation behavior, imported-data behavior, and integration with the rest of the app.
- Relevant fields are template rows **31 (Dataset title) through 68 (Supplemental Information)**
  of `designref/Metadata_template_4.9.xlsx`.
- Refactor incrementally, one controlled step at a time; verify the app still runs and behaves
  identically after each step.
- Keep layout, components, callbacks, validation, transformations separated; keep callbacks thin;
  give each store one documented purpose; prefer feature-local dependencies over cross-tab ones;
  don't over-engineer; don't touch shared infra unless strictly necessary, and if you do, it must
  stay additive/backward-compatible for every other tab.
- Before deleting anything, prove it's unused (imports, calls, ids, CSS classes, pattern-matching
  ids, cross-tab refs). If uncertain, keep it and flag for manual review — don't delete.
- End deliverable: architecture summary, files changed, callback diff, final callback-ownership
  description, list of anything removed + proof it was unused, test/verification results, and
  remaining risks / shared-dependency notes / manual-review items.

## Two scope decisions the user already made (do not re-ask)

Asked via `AskUserQuestion` and answered before planning began:

1. **Field-coverage gaps → report only, no field changes.** If the audit finds rows 31–68 fields
   that are missing, mislabeled, or mapped to the wrong v4.9 XML path, they go into a **written gap
   report**. **No field is added, removed, relabeled, or re-pathed in this task.** This is what
   keeps "UI visually unchanged" a verifiable acceptance test.
2. **Shared infrastructure → feature-local + additive only.** Citation stops depending on
   `form_engine`'s render-time globals by resolving its own array-item descriptors locally, and any
   new shared helper added to `form_engine.py` must be **purely additive** (new function, old one
   kept working unchanged). **`sections/variables/` and `sections/extensions/` are NOT touched.**

---

## Audit — current architecture (already verified this session, no need to re-derive)

### Files owned exclusively by this tab
| File | Lines | Role |
|---|---|---|
| `frontend_dash/sections/citation/citation.py` | 102 | `layout()` + `register_callbacks(app)` (2 callbacks) |
| `frontend_dash/descriptors/citation.py` | 384 | `CITATION_DESCRIPTOR` — the field tree (pure data) |

### Shared infrastructure it depends on (read-only unless a step says otherwise)
- `shared/form_engine.py` — `render_editor_body()`, and the **private** `_build_array_row()`
- `shared/components.py` — `section_header()`, `section_nav_card()`
- `shared/ids.py` — `CITATION_CONTENT`, `STORE_CITATION`, and the namespaced id factories
  (`field_id`/`branch_id`/`cond_id`/`stepcard_id`/`array_*_id`, all called with `ns="citation"`)
- `assets/styles.css` — `.citation-workspace` (lines 297–298, 352–382) + `#citation-content` (217, 289)
- `assets/scrollspy.js` — drives step-card ↔ card scroll-spy generically via `.editor-card` / `data-target`
- `app.py` / `state.py` — tab registration (`SECTIONS` id `"citation"`) and content routing

### Callback inventory (the complete current contract — must be preserved 1:1)

**1. `render_content`** — `sections/citation/citation.py:51`
```python
@app.callback(
    Output(ids.CITATION_CONTENT, "children"),
    Input(ids.STORE_CITATION, "data"),
)
def render_content(data):
```
- No `prevent_initial_call` → **runs on mount**, which is how the empty form first appears with
  `data={}`.
- Body: `render_editor_body(CITATION_DESCRIPTOR, values, [], ns="citation")` → mutates
  `steps[0].children.className = "stepcard is-active"` in place → wraps in
  `left-rail` / `editor-pane` → returns
  `html.Div([left, right], className="workspace-split citation-workspace")`.

**2. `array_edit`** — `sections/citation/citation.py:78`
```python
@app.callback(
    Output({"type": "citation-array-rows", "path": MATCH}, "children"),
    Input({"type": "citation-array-add", "path": MATCH}, "n_clicks"),
    Input({"type": "citation-array-remove", "path": MATCH, "row": ALL}, "n_clicks"),
    State({"type": "citation-array-rows", "path": MATCH}, "children"),
    State({"type": "citation-array-rows", "path": MATCH}, "id"),
    State({"type": "citation-array-remove", "path": MATCH, "row": ALL}, "id"),
    prevent_initial_call=True,
)
def array_edit(_add, rm_clicks, children, rows_id, rm_ids):
```
- On **add**: guards on `ctx.triggered[0].get("value")` truthy (suppresses the synthetic
  `n_clicks=0` Dash fires on re-mount), computes `nxt = max(existing rows)+1 or 0`, appends
  `_build_array_row(path, nxt, {}, [], ns="citation")`.
- On **remove**: guards on any truthy click in `rm_clicks`, filters `children` by zipping against
  `rm_ids`, dropping the row whose `row` index matches the trigger.
- **The id dicts in the decorator are string literals** (`"citation-array-rows"` etc.), not built
  via `ids.array_rows_id("citation", ...)` — a duplication vs. `shared/ids.py:66-78` that Step 3 fixes.

### Store ownership
| Store | Writers | Readers | Shape |
|---|---|---|---|
| `STORE_CITATION` (`citation-store`, session) | **only** `sections/upload/upload.py:289,333` (import/autofill: `finish_import`, `lookup_record`) | `citation.py` `render_content` | flat `{dotted_path: value}` dict, strings only |

### Verified behavioral facts (must survive the refactor unchanged)
- **Typed values never reach Python.** Every leaf widget renders with
  `persistence=True, persistence_type="session"` (`form_engine.py:100`) — user input survives
  re-render and tab navigation **entirely client-side** via Dash's browser-side persistence.
  `STORE_CITATION` is an *autofill seed*, not a live mirror of the form.
- **There is no Save path for this tab.** Header buttons *Save draft* / *Validate* / *Preview XML*
  have **no callbacks** (decorative). *Save & continue* (`HEADER_CONTINUE_BTN`) only navigates to
  the next tab. `state.py:85`'s comment ("written on Save") is **stale/aspirational** — Step 4 fixes
  the comment only.
- **Consequence: no Python code can currently read the form's values.** Real gap for future
  submission integration, explicitly out of scope here — recorded as a risk, not built.
- Citation has **zero `when` keys** anywhere in its descriptor and none of its paths are in
  `form_engine.BRANCH_PATHS` → it emits no `citation-cond`/`citation-branch` ids and needs **no**
  conditional-visibility callback. Do not add one.
- `citation-stepcard` ids are emitted but intentionally have **no Python callback** — scroll-spy is
  100% client-side (`assets/scrollspy.js`, via the `data-target` attribute).
- `number`-kind fields render as `dmc.TextInput` (i.e. **string values**, not `dmc.NumberInput`) —
  `shared/import_service.py` relies on this (doesn't cast bounds/depths). Do not change the widget
  kind mapping.

### Problems this refactor fixes
1. **Private cross-module import.** `citation.py:28` imports `_build_array_row` (underscore-private)
   from `shared/form_engine.py`. No public seam exists for "build one array row".
2. **Render-time global state dependency.** `form_engine` populates module globals `ARRAY_ITEMS`
   (`form_engine.py:215`) and `CONDITION_REGISTRY` (`:140`) as a *side effect of rendering*, keyed by
   **path only, not by namespace**. `_build_array_row` reads `ARRAY_ITEMS[path]` at `:189`. Safe today
   only because exactly one section is mounted at a time in this single-process app — but it means
   array-add depends on *this process having already rendered this tab* (latent `KeyError` after a
   restart / multi-worker deploy, and same-named paths across tabs would collide). Citation can and
   should resolve its own item descriptor from `CITATION_DESCRIPTOR` instead.
   **Confirmed: citation genuinely depends on `ARRAY_ITEMS` today** — this is real, not theoretical.
3. **Hardcoded pattern-id literals** in `array_edit`'s decorator (see above) — must be kept in sync
   with `shared/ids.py` by hand today.
4. **Component-tree mutation.** `render_content` reaches into the engine's *return value*
   (`steps[0].children.className = ...`) to pre-highlight step 1 — fragile coupling to `_step_card`
   returning a `Button` wrapped in exactly one `html.Li`.
5. **Whole-tree rebuild on every store change.** Left as-is by design — `STORE_CITATION` only
   changes on autofill, where a full rebuild is correct and cheap (not a real perf problem).
6. **Triplicated callback.** `array_edit` is byte-identical (modulo the namespace string) in
   `citation.py`, `sections/extensions/extensions.py`, and `sections/variables/variables.py`. Per
   the user's decision, **only citation's copy is touched**; a shared helper is added *additively* so
   the other two tabs *could* adopt it later, but are not forced to now.

### Dead descriptor config — flag only, do NOT delete
- `itemLabel` (11 occurrences in `descriptors/citation.py`) is **never read** by `form_engine.py`.
- `CITATION_DESCRIPTOR["id"]` is **never read** either.
Both inert; record in the gap report (Step 5) for a separate future decision — never remove them in
this task per the "when uncertain, keep and flag" rule.

### CSS — do not touch
`.citation-workspace` (`assets/styles.css:297-298, 352-382`) is **also used by the Special Sections
tab** (`sections/extensions/extensions.py:56`). Any edit there silently restyles a second tab. This
refactor makes **zero CSS changes**.

### Confirmed template field-coverage gap (from `designref/Metadata_template_4.9.xlsx`)
File note: the real filename uses `4.9`; its single sheet tab is internally labelled **"Version 4.8"**
— flag that discrepancy in the report too. Rows 31–68 = template **sections 6–26**. The descriptor
covers sections 6–10 and 16–26 but is **missing 5 fields, 3 of them required**:

| Row | § | Template label | Required | Status |
|---|---|---|---|---|
| 36 | 11 | Data product type *[controlled vocabulary]* | **Y** | **MISSING** — (a) individual data collection, (b) data compilation product, (c) gridded product |
| 37 | 12 | Natural, manipulated, model, social *[controlled vocabulary]* | **Y** | **MISSING** — (a) in-situ, (b) manipulated, (c) model output, (d) social studies |
| 38 | 13 | mCDR studies or not *[controlled vocabulary]* | **Y** | **MISSING** — (a) mCDR studies, (b) others |
| 39 | 14 | QC flag scheme | — | **MISSING** |
| 40 | 15 | Missing value indicators | — | **MISSING** |

Confirmed absent via exhaustive name search over `descriptors/citation.py` (no `product_type`,
`natural`/`manipulated`/`social`, `mcdr`, `qc_flag`, or `missing_value`; the existing `type` field is
unrelated — `platforms.{i}.type`). **Do not add these fields in this task** — report only (decision 1).

Also note descriptor fields shipped **outside** rows 31–68 (out of this window but present):
`expocodes`, `cruise_ids`, `experiment_ids`, `doi`, `related_datasets`, `keywords`, `noaa_internal`.

Known autofill gaps (fields the descriptor has, but `shared/import_service.py`'s `read_citation()`
never populates): **`experiment_ids`**, **`gridded_product.grid_resolution.*`**,
**`fair_use_request`**, **`noaa_internal`**. (`related_datasets` is a documented best-effort mapping,
`import_service.py:420-422`.)

---

## Plan — execute incrementally, verify after each step

### Step 0 — Regression baseline (MUST REDO — previous capture was lost)
Before any edit:
```bash
cd frontend_dash
python app.py &        # wait ~4s for it to bind :8050
curl -s http://127.0.0.1:8050/_dash-dependencies > <somewhere persistent>/deps_before.json
curl -s -X POST http://127.0.0.1:8050/_dash-update-component \
  -H "Content-Type: application/json" \
  -d '{"output":"section-content.children","outputs":{"id":"section-content","property":"children"},"inputs":[{"id":"active-section-store","property":"data","value":"citation"}],"changedPropIds":["active-section-store.data"]}' \
  > <somewhere persistent>/citation_render_before.json
```
Save these **outside the ephemeral session scratchpad** (e.g. inside `frontend_dash/` under a
gitignored temp name, or just keep them in the conversation) so they survive to the final diff.
Last time: 30 total registered callbacks app-wide, 4 mentioning citation (the two owned by this tab
plus 2 cross-tab callbacks that happen to also write `citation-store.data` as one of several
`allow_duplicate` outputs — from `upload.py`'s `finish_import`/`lookup_record`); citation render
response was 964 chars JSON. Re-verify these numbers when re-capturing — don't assume they're still
exactly this without re-running, but they're a useful sanity check.

### Step 1 — Feature-local array-item resolution (removes the private import + global dependency)
- Add `sections/citation/descriptor_index.py` (new, feature-local, pure) exposing
  `array_item(path: str) -> dict`, which walks `CITATION_DESCRIPTOR` once (module import time or
  lazily-cached) and returns the `item` descriptor for a given dotted array path.
- Add a **public, additive** function to `shared/form_engine.py`:
  `build_array_row(path, index, values, people, ns, item=None)` — same behavior as
  `_build_array_row`, but accepts an optional explicit `item` so callers don't need `ARRAY_ITEMS`.
  Keep `_build_array_row` working unchanged (make it delegate to the new function, or leave it
  standalone — either way its signature and behavior for existing callers must not change) so
  **variables/extensions are unaffected**.
- `citation.py` switches its import/call to `build_array_row(..., item=array_item(path))`.
- *Impact on other tabs:* none — existing symbol, signature, and behavior preserved.

### Step 2 — Separate layout construction from callback wiring
- New `sections/citation/view.py`: pure builder `build_workspace(values) -> html.Div` containing
  the nav + cards + rail assembly currently inline in `render_content`.
- `render_content` becomes: read store → `build_workspace(values)` → return. No inline logic.
- Replace the `steps[0].children.className` mutation: pass the active anchor into the builder and
  construct the first step-card with `className="stepcard is-active"` directly at build time instead
  of mutating the engine's return value afterward.
  **The emitted DOM/class strings must be byte-identical** — this is a construction-order change
  only, verify against the Step 0 baseline.

### Step 3 — Thin the array callback + stop hardcoding pattern ids
- Move add/remove row math into pure helpers in `sections/citation/` (no Dash imports):
  `next_row_index(remove_ids) -> int`, `drop_row(children, remove_ids, row) -> list`.
- `array_edit` keeps its **exact** Output/Input/State signature and both trigger guards; body
  becomes dispatch + calls to the two helpers.
- Replace the string-literal id dicts in the decorator with the existing factories —
  `ids.array_rows_id("citation", MATCH)`, `ids.array_add_id("citation", MATCH)`,
  `ids.array_remove_id("citation", MATCH, ALL)` — these must produce **the exact same dicts**, so
  the registered callback signature is unchanged (verify via `/_dash-dependencies` diff vs. Step 0).
- **Preserve both trigger guards verbatim** — `ctx.triggered[0].get("value")` on add (suppresses
  Dash's synthetic `n_clicks=0` after every re-render — without it, every store change appends a
  phantom row) and the "any truthy click" guard on remove.

### Step 4 — Document store ownership (comment-only, zero behavior change)
- Correct the stale `state.py:85` comment (currently says "written on Save") to state the real
  contract: written only by the Autofill tab (seeds the form on import); read by Citation's
  `render_content`; live edits persist client-side only via DMC session persistence, never written
  back to this store by the citation tab itself.

### Step 5 — Field-coverage gap report (deliverable, not code)
Produce `docs/dataset-information-field-audit.md` with three tables — content already drafted above
in this handoff (Confirmed template field-coverage gap / autofill gaps / dead config) — expand into
a full row-by-row table for **all** of rows 31–68 (not just the 5 gaps), each row showing:
`row → label → expected v4.9 XML path (cross-checked against designref/OCADS_XML_Schema (V2.0).docx
and designref/LQ_All_except_variables.xml) → present in CITATION_DESCRIPTOR? → descriptor path →
notes`. **No descriptor, import_service, or field edits happen in this step** — it is pure
documentation output.

### Explicitly NOT doing
- No changes to `sections/variables/`, `sections/extensions/`, or their callbacks.
- No new fields, renamed labels, or changed JSON paths in `descriptors/citation.py`.
- **No CSS changes at all** (shared with Special Sections — see above).
- No new Save/persistence wiring for the tab (recorded as a follow-up, not built).
- No removal of `itemLabel` / `CITATION_DESCRIPTOR["id"]` (flagged only, per Step 5).

### Invariants that must hold after every single step
1. `render_content` still fires on initial mount with `{}` (no `prevent_initial_call` added).
2. Step 1 of the nav still renders with `className="stepcard is-active"`.
3. Both `array_edit` trigger guards intact; arrays still render a minimum of one starter row
   (`_count_array_rows`, `form_engine.py:210` — unrelated to this refactor, just confirm unchanged).
4. Every leaf keeps `persistence=True, persistence_type="session"` **and its exact id shape** —
   changing an id silently invalidates users' already-persisted session values.
5. `number` fields keep rendering as `dmc.TextInput` (string values).
6. Root element stays `html.Div([left, right], className="workspace-split citation-workspace")`.

---

## Verification

This project has **no test suite, no lint config, and no build step** (confirmed absent:
`pytest.ini`/`pyproject.toml`/`setup.cfg`/`tox.ini`, no `*test*` files anywhere under `frontend_dash/`).
`ruff` and `vulture` are installed locally in this environment (were `pip install`'d ad hoc in a
prior cleanup task, not pinned in `requirements.txt`) and are usable for a fast sanity pass:

```bash
cd frontend_dash
python -m ruff check --select F .        # unused imports / names
python -m py_compile app.py layout.py state.py shared/*.py sections/*/*.py descriptors/*.py
python app.py                             # must start with no callback-registration errors
```

Then against `http://127.0.0.1:8050`:
- `GET /` → 200; `GET /_dash-layout` → 200.
- Drive `render_section` for **all six tabs** (`import`, `investigators`, `citation`, `variables`,
  `extensions`, `overview`) via `POST /_dash-update-component` and assert 200 + no traceback in the
  body — proves no cross-tab regression.
- Diff `GET /_dash-dependencies` against the Step 0 baseline — the citation-related callback
  signatures must be identical (same Output/Input/State id shapes).
- Diff the rendered citation DOM (same POST body as Step 0) against the Step 0 baseline after each
  step — should be **byte-identical** through Steps 1, 3, 4 (pure internal refactors); Step 2 changes
  *construction order* only, so re-verify it's still byte-identical output despite the rewrite.

Manual interaction checklist (in a real browser, `http://127.0.0.1:8050`):
1. Initial render: 7 section cards, "Sections" nav, step 1 pre-highlighted.
2. Click each step card → smooth-scrolls to its card; scrolling moves the active highlight.
3. Collapse/expand a card header.
4. Type into text / textarea / number / select / checkbox fields.
5. Navigate to another tab and back → **typed values still present** (DMC session persistence).
6. Add and remove rows on every repeatable array (EXPOCODE, cruise ID, experiment ID, sections,
   geographic names, platforms, funding, publications, research projects, related datasets,
   keywords) — including removing a middle row, not just the last.
7. Autofill from the Upload tab with a sample XML (`frontend_dash/shared/sample_records/newxml1.xml`
   or `newxml2.xml`) → values appear correctly in the Dataset Information form.
8. Confirm Investigators / Variables / Special Sections / Autofill / Overview tabs are visually and
   functionally unchanged (spot-check at minimum; Special Sections especially, since it shares
   `.citation-workspace` CSS).

---

## Deliverables (produce at the end)
1. Refactored `sections/citation/` (+ one additive public function in `shared/form_engine.py`).
2. `docs/dataset-information-field-audit.md` — the full row-by-row gap report.
3. A written before/after `/_dash-dependencies` diff and rendered-DOM diff proving the UI and
   callback signatures are unchanged.
4. Final summary covering (per the original task ask): original-architecture summary + problems,
   files changed, callback diff (added/removed/split/combined/modified — expect: none added or
   removed, bodies thinned/reorganized only), final callback-ownership description, code removed +
   proof of non-use (expect: none removed, only flagged), test/verification results, remaining
   risks / shared-dependency notes / manual-review items (roll forward the risks list below).

## Risks / manual review (carry forward to the final report)
- **DMC persistence vs. autofill:** persisted values re-apply on re-render, so an autofill landing
  *after* a user has already typed into a field may be masked by the persisted value. Pre-existing
  behavior, unchanged by this refactor — flag for manual review, do not silently "fix" it.
- **`form_engine` globals remain** for variables/extensions — citation stops depending on them, but
  the other two tabs still do. Not fixed here, by explicit user decision.
- **No live read path for citation values** — blocks future submission integration; needs a design
  decision with Patrick's backend contract before it can be built. Not this task.
- **Three required template fields (rows 36–38) are not collected anywhere in the app.** Documented
  only per the agreed scope; closing that gap is a separate, UI-changing task requiring its own
  sign-off, and should be scheduled deliberately — do not fold it into this refactor even if asked
  to "just quickly add it" without a fresh decision from the user.
- **`.citation-workspace` is shared with Special Sections** — any future *visual* change to this tab
  must either scope a new CSS class or explicitly accept the knock-on to `sections/extensions/`.
- The template xlsx (`designref/Metadata_template_4.9.xlsx`) was open in Excel during the original
  audit (`~$Metadata_template_4.9.xlsx` lock file present) — values were read from the last-saved
  copy; re-check if the user has since saved further edits in Excel.

---

## Appendix — full rows 31–68 → XML path reference (design-ref extraction, already done — reuse for Step 5)

A second background research agent finished **after** the plan was approved, extracting the complete
row 31–68 spec from `designref/`. This is expensive to reproduce (32 tool calls, ~12 min) — **reuse
this verbatim for Step 5** instead of re-deriving it. Source files: `designref/Metadata_template_4.9.xlsx`
(sheet internally labelled `Version 4.8` — flag that filename/tab-label mismatch in the report too),
`designref/OCADS_XML_Schema (V2.0).docx`, `designref/LQ_All_except_variables.xml` (labelled v4.6,
confirmed via its own `xmlns=".../v4.6"`), and the two **real v4.9 sample records**
`designref/newxml1.xml` / `newxml2.xml` — which the extraction agent used to resolve places where the
docx's own narrative sample and the older LQ sample disagreed. No Excel data-validation dropdowns or
cell comments exist anywhere in the workbook — "[controlled vocabulary]" choices are documented only
as free text in the description column.

### Full consolidated table

| Row | xlsx Field Label | XML Element Path | Required | Vocabulary / Allowed Values |
|---|---|---|---|---|
| 31 | Dataset title | `dataset_title` | **Y** | Free text |
| 32 | Dataset description (Abstract) | `dataset_description` | **Y** | Free text |
| 33 | Purpose | `dataset_purpose` | — | Free text |
| 34 | Data license *[controlled vocabulary]* | `data_license/@type` (+ `@url`, per real samples) | — | `CC0-1.0`, `CC-BY-4.0` (NOAA intramural PIs must use `CC0-1.0`) |
| 35 | Fair data use request | `fair_use_request` | — | Free text |
| 36 | Data product type *[controlled vocabulary]* | `dataset_type` | **Y** | (a) Individual data collection, (b) Data compilation product, (c) Gridded product |
| 37 | Natural, manipulated, model, social *[controlled vocabulary]* | `dataset_data_type` | **Y** | (a) In-situ, (b) Manipulated, (c) Model output, (d) Social studies |
| 38 | mCDR studies or not *[controlled vocabulary]* | `mcdr` | **Y** | Implemented as XML **boolean** `true`/`false`, not a 2-choice string |
| 39 | QC flag scheme | `default_qc_flagging_scheme/description` | — | Free text, e.g. "2=good, 3=questionable, 4=bad" |
| 40 | Missing value indicators | `default_missing_value_indicator` | — | Free text, e.g. `-999`, `NaN` |
| 41 | Temporal coverage — Start date | `data_coverage/temporal_extents/start_date` | **Y** | Date `YYYY-MM-DD` |
| 42 | Temporal coverage — End date | `data_coverage/temporal_extents/end_date` | **Y** | Date `YYYY-MM-DD` |
| 43 | Spatial coverage — Westernmost longitude | `data_coverage/geospatial_extents/bounds/western_bound` | **Y** | Decimal degrees |
| 44 | Spatial coverage — Easternmost longitude | `.../bounds/eastern_bound` | **Y** | Decimal degrees |
| 45 | Spatial coverage — Northernmost latitude | `.../bounds/northern_bound` | **Y** | Decimal degrees |
| 46 | Spatial coverage — Southernmost latitude | `.../bounds/southern_bound` | **Y** | Decimal degrees |
| 47 | Vertical coverage — Min depth of observation | `data_coverage/depth_extents/min_depth` (`@units="meters"`) | **Y** | Numeric |
| 48 | Vertical coverage — Max depth of observation | `data_coverage/depth_extents/max_depth` (`@units="meters"`) | **Y** | Numeric |
| 49 | Section | `sections/section` (repeatable) | — | Free text, e.g. "P16N" |
| 50 | Resolution of gridded products — Longitudinal resolution | `gridded_product/grid_resolution/longitudinal_resolution` | — | Free text |
| 51 | Resolution of gridded products — Latititudinal resolution | `gridded_product/grid_resolution/latitudinal_resolution` | — | Free text |
| 52 | Resolution of gridded products — Depth levels | `gridded_product/grid_resolution/vertical_resolution` ⚠ **name mismatch** | — | Free text |
| 53 | Resolution of gridded products — Temporal resolution | `gridded_product/grid_resolution/temporal_resolution` | — | Free text |
| 54 | Geographic names (repeatable) | `geographic_names/name/term` | — | NERC C16 vocabulary |
| 55 | Platform info — Platform type | `platforms/platform/type` | — | NCEI platform-types vocabulary |
| 56 | Platform info — Platform name | `platforms/platform/name` | — | Free text |
| 57 | Platform info — Platform ID | `platforms/platform/identifier` (`@type`) | — | NERC C17 vocabulary, ICES code |
| 58 | Platform info — Platform owner | `platforms/platform/owner` | — | Free text |
| 59 | Platform info — Platform country | `platforms/platform/country/term` | — | Free text |
| 60 | Research project | `research_projects/project/title` | — | Free text (title-only in v4.9 — v4.6 LQ sample had extra `organization`/`description`/`url` children that v4.9 dropped) |
| 61 | Funding info — Name of the funder *[controlled vocabulary]* | `funding/funding_source/funding_agency/name` (+ `uri` for ROR link) | — | ROR.org registry |
| 62 | Funding info — Funder country *[controlled vocabulary]* | `funding/funding_source/funding_agency/country/term` | — | Country vocabulary |
| 63 | Funding info — Project title | `funding/funding_source/project_title` | — | Free text |
| 64 | Funding info — Project ID | `funding/funding_source/project_identifier` | — | Free text |
| 65 | Funding info — Project start date | `funding/funding_source/project_duration/start_date` | — | Date |
| 66 | Funding info — Project end date | `funding/funding_source/project_duration/end_date` | — | Date |
| 67 | Publications describing this dataset | `publications/publication/description` (flat — used by both real samples) **or** `publications/publication/reference/{doi,link,citation,name,description}` (nested — docx/LQ form) | — | Free text / citation |
| 68 | Supplemental information | `supplemental_information` | — | Free text |

### Fields present in the schema/real samples but with NO xlsx row (system-managed? — flag, don't add)
`doi`, `accn`, `NCEI_local/*`, `image`, `dataset_data_date`, `dataset_metadata_date`,
`keywords/keyword`, `observation_geometry/term`.

### Path-correctness issues to call out in Step 5 (vs. what `descriptors/citation.py` currently has)
These are corrections to the **expected XML path**, independent of the earlier-confirmed 5 missing
fields — cross-check the descriptor's existing paths against these when writing the report:
1. **Row 52 "Depth levels"** → real element is `vertical_resolution`, **not** `depth_levels`. The
   descriptor currently names this field `temporal_resolution`'s sibling — verify its JSON path/name
   in `descriptors/citation.py` matches `vertical_resolution` semantically, not a literal "depth" name.
2. **Row 39 "QC flag scheme"** → nested element `default_qc_flagging_scheme/description`, not a
   direct-text field (moot here since row 39 is already confirmed missing from the descriptor).
3. **Row 38 "mCDR studies"** → XML boolean `mcdr`, not a string enum (moot — also confirmed missing).
4. **Row 34 "Data license"** → real records store license **text in the `type` attribute** plus a
   separate `url` attribute, with **no element text content** — e.g.
   `<data_license type="This dataset is licensed under CC BY 4.0..." url="https://creativecommons.org/licenses/by/4.0/"/>`.
   The current descriptor's `data_license` is a `select` with short-code options (`CC0-1.0`/`CC-BY-4.0`)
   mapping to plain text — flag this as a modeling mismatch for the report (attribute-driven field vs.
   simple text/select value), **do not change it in this task**.
5. **`geographic_names/name`** → real v4.9 records populate only `<term>`; `<uri>`/`<description>`
   exist in the schema but aren't used in practice. The descriptor's `geographic_names` array having
   `term`/`uri`/`description` children is schema-legal but over-broad versus actual usage — flag only.
6. **`funding_agency`** → real records add a `<uri>` child (ROR/DOI link) alongside `name`/`country`;
   the descriptor's `funding_source.{i}.funding_agency.uri` field (`descriptors/citation.py:268`)
   already has this — confirm it's correctly wired, note as **covered, not a gap**.
7. **`platforms/platform` child order** varies between the docx sample (`name, identifier, type, owner,
   country`) and the real `newxml1.xml` (`type, name, identifier, owner, country`) — likely not
   schema-order-sensitive; note for developer awareness only, not a descriptor defect.

### Also captured (not directly row 31–68, but useful context for the report's framing)
- The workbook's only sheet tab is internally named **`Version 4.8`** despite the filename saying
  `4.9` and the docx header saying `v4.9` — worth a one-line callout in the report.
- `newref4.png` / `refnew1-3.png` show the Investigators/Variables tab visual pattern (left-rail list,
  "Required" chips, "Show required only" toggle, "Needs attention" counter) — useful precedent if the
  *separate, future* field-gap-closing task needs a look, not relevant to this refactor.

---

## Session log (what actually happened, for continuity)
- Two parallel `Explore` subagents (Sonnet) audited `sections/citation/citation.py`,
  `descriptors/citation.py`, `shared/form_engine.py`, `state.py`, `shared/ids.py`, cross-file
  references, and `assets/styles.css`, plus extracted rows 31–68 from the xlsx template and the
  relevant XML schema/sample sections from `designref/`.
- Findings were independently spot-verified firsthand (not taken purely on faith): confirmed
  `STORE_CITATION` write/read ownership via grep, confirmed the triplicated `array_edit` across
  citation/extensions/variables, confirmed `ARRAY_ITEMS`/`CONDITION_REGISTRY` are real shared
  mutable globals in `form_engine.py`, confirmed DMC `persistence=True` is actually set on every
  leaf widget, confirmed the header Save/Validate/Preview buttons are decorative (no callbacks),
  and independently re-derived the 5-field template gap directly from the xlsx via `openpyxl`.
- Two scope questions were asked via `AskUserQuestion` and answered (see "Two scope decisions"
  above) before the plan was finalized.
- Plan was written to and approved from `C:\Users\malib\.claude\plans\drifting-jumping-cake.md`.
- **Implementation had not started.** Immediately after approval, Step 0 (baseline capture) was
  attempted: the Dash app was started, `/_dash-dependencies` and a citation-tab render were
  captured — but written to the ephemeral per-session scratchpad, which does not persist. The
  server was stopped and no source file was edited. **Next session starts at Step 0, redone.**
- The second background research agent (design-ref → row 31–68 extraction) finished **after** the
  plan was already approved and Step 0 had begun; its full findings were captured into the
  "Appendix" section above immediately so that expensive extraction doesn't need to be redone.
