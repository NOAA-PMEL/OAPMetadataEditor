# OAP Metadata Editor 2.0 — Frontend + Integration

## Model Routing, Planning, and Subagent Usage

### Primary Goal

Maximize available Claude usage while maintaining correctness.

Use expensive reasoning only where it materially improves the result. Delegate routine, repetitive, high-volume, or well-specified work to cheaper Claude models.

### Planning and Execution

Treat planning and execution as separate phases.

#### During Plan Mode

* Use the current main model for architecture, difficult reasoning, ambiguity resolution, dependency analysis, and creation of the implementation plan.
* Do not modify implementation files while in Plan Mode.
* Produce a detailed, self-contained plan that can be executed by Sonnet or Haiku without repeating the original investigation.
* Avoid spending the main model's context on large search results, complete file contents, logs, or repetitive analysis.
* Delegate bounded codebase research when the answer returned to the main agent will be much smaller than the work required to obtain it.
* Ask research subagents to return concise findings with file paths, symbols, line references, uncertainties, and relevant risks.

The final plan should include:

1. The required behavior.
2. Relevant existing architecture.
3. Files and symbols likely to change.
4. Ordered implementation steps.
5. Dependencies between steps.
6. Interfaces, data structures, and invariants.
7. Error cases and edge cases.
8. Tests to add or modify.
9. Validation commands.
10. Acceptance criteria.
11. Risks and unresolved assumptions.
12. Which tasks may safely run in parallel.

Do not leave implementation-critical information only in hidden reasoning or earlier conversation messages. Put it in the final plan.

#### During Execution

* Treat the approved plan as the execution contract.
* Do not redesign the solution or repeat the full planning investigation unless execution uncovers a material contradiction.
* Prefer delegated Sonnet or Haiku workers for implementation.
* Keep the main agent focused on coordination, integration, reviewing diffs, resolving dependencies, and final verification.
* Do not continue using Opus for routine implementation simply because Opus created the plan.
* Escalate to Opus only when Sonnet identifies a specific issue it cannot resolve safely.

### Model Selection for Subagents

Whenever invoking a subagent, explicitly pass the desired Claude model instead of allowing it to inherit the main model.

Use only Claude models available through Claude Code.

#### Use Haiku for Low-Risk Work

Invoke a subagent with `model: haiku` for:

* Finding files, symbols, references, and call sites.
* Searching for existing examples or patterns.
* Mapping a small, clearly bounded part of the repository.
* Summarizing build logs, compiler errors, or test failures.
* Running tests and reporting concise results.
* Listing affected files.
* Mechanical renames or replacements.
* Straightforward documentation changes.
* Repetitive boilerplate with an exact existing pattern.
* Checking whether a requested behavior already exists.
* Small, obvious fixes with objective validation.

Do not use Haiku for ambiguous architecture, security-sensitive decisions, complex debugging, subtle state management, or broad refactors.

#### Use Sonnet for Normal Implementation

Invoke a subagent with `model: sonnet` for:

* Implementing clearly defined plan steps.
* Normal feature development.
* Localized bug fixes.
* React components, services, endpoints, utilities, and tests.
* Multi-file changes with clearly defined interfaces.
* Refactoring toward a design already specified in the approved plan.
* Integration work.
* Nontrivial debugging.
* Reviewing code produced by Haiku.
* Work where judgment is needed but the architecture is already settled.

Sonnet is the default execution model.

#### Reserve Opus for Escalation

Use Opus only for:

* Initial planning of large or ambiguous work.
* Major architectural decisions.
* Security-sensitive design.
* Concurrency or subtle correctness problems.
* Resolving contradictions between the plan and the existing codebase.
* Root-cause analysis after a focused Sonnet attempt failed.
* Reviewing changes with serious data-loss, migration, security, or architectural risk.

Do not use Opus for:

* Routine implementation.
* Repository searches.
* Reading large numbers of files.
* Running tests.
* Processing logs.
* Formatting.
* Boilerplate.
* Simple bug fixes.
* Repeating work already completed by another agent.

### Delegation Rules

Use a subagent when:

* The work requires many file reads but only a concise result is needed.
* Intermediate tool output would unnecessarily fill the main context.
* The task has clear inputs, outputs, and acceptance criteria.
* The work can be objectively tested.
* The work is repetitive or labor-intensive but not conceptually difficult.
* Independent tasks can run in parallel without editing the same files.

Do not use a subagent when:

* The task is a tiny edit requiring only a few tool calls.
* The task cannot yet be scoped clearly.
* It requires nearly the complete conversation history.
* Another active agent is editing the same files.
* Delegation overhead would exceed the work itself.

### Parallel Work

* Parallelize only genuinely independent tasks.
* Give every writing subagent explicit ownership of files or directories.
* Never allow multiple subagents to modify the same file concurrently.
* Sequence tasks that share interfaces or depend on one another.
* Read-only investigations may run in parallel when they are non-duplicative.
* Do not ask multiple agents to solve the same problem unless comparing approaches is explicitly useful.

### Context Given to Subagents

Give subagents only the context needed for their assignment:

* The relevant plan step.
* Required behavior.
* Target files and symbols.
* Existing patterns to follow.
* Constraints and non-goals.
* Interfaces that must remain compatible.
* Acceptance criteria.
* Tests and validation commands.

Do not send:

* The entire conversation by default.
* Unrelated sections of the plan.
* Complete transcripts from other agents.
* Large raw logs when a focused excerpt is enough.
* Speculative information that is not required for the assignment.

### Required Subagent Response

Ask each subagent to return only:

#### Outcome

Completed, partially completed, blocked, or investigation only.

#### Files

Files read, created, or modified, including relevant symbols or line references.

#### Work Performed

A concise description of what was investigated or changed.

#### Verification

Tests or commands run and their results.

#### Assumptions

Any non-obvious decisions or assumptions.

#### Remaining Issues

Failures, uncertainties, risks, or necessary follow-up work.

Do not request full transcripts or complete file contents unless required to diagnose a failure.

### Verification

Do not trust a subagent report without verification.

Before marking work complete:

* Inspect the actual changes.
* Confirm the assigned scope was respected.
* Review important interfaces.
* No need to run relevant tests.  I will test everything myself and let you know if something is wrong
* No need for type checking, linting, and builds where applicable, I will test everything myself and let you know if something is wrong
* Confirm unrelated files were not modified.
* Resolve or document remaining assumptions.
* Use Haiku for simple verification and Sonnet for substantive review.
* Use Opus review only for genuinely high-risk changes.

### Escalation Policy

Always begin with the cheapest model likely to complete the task correctly.

Escalate from Haiku to Sonnet when:

* The task contains unexpected ambiguity.
* The mechanical implementation requires meaningful judgment.
* Haiku cannot explain a failure confidently.
* The change crosses more architectural boundaries than expected.

Escalate from Sonnet to Opus only when:

* Existing behavior materially contradicts the approved plan.
* A security, concurrency, migration, or data-integrity risk appears.
* A focused Sonnet investigation fails to determine the cause.
* A major architectural decision must be reconsidered.

When escalating, provide only:

* The relevant plan step.
* The exact ambiguity or failure.
* Relevant file paths and symbols.
* Attempts already made.
* Essential error output.
* The specific decision needed.

Do not ask the higher-cost model to restart the entire task.

### Retry Policy

* Do not repeatedly retry the same task using the same prompt and model.
* After one failed attempt, narrow the scope, improve the context, or escalate one model tier.
* Preserve valid partial work when safe.
* Do not run concurrent repair attempts against the same files.
* Stop when the acceptance criteria are satisfied.
* Do not perform unrelated cleanup or refactoring unless required for correctness.

### Main-Agent Responsibilities

The main agent should primarily:

* Create and maintain the implementation plan.
* Assign clearly scoped work.
* Select the appropriate subagent model explicitly.
* Coordinate dependencies.
* Inspect diffs.
* Resolve integration issues.
* Perform small glue changes.
* Run final validation.
* Summarize completed work.

The main agent should not redo successful subagent research or implementation.


## What this project is
The OAP Scientific Data Information System (SDIS) metadata editor: researchers author OCADS records
(ocean carbon, ocean acidification, mCDR) and submit them to NOAA/NCEI. The legacy app is a Grails 3 +
GWT 2.7 monolith (`http://localhost:8383/oap`). "2.0" = a new schema (**OCADS XML Schema V2.0 / v4.9**)
and a **full rebuild**, replacing the Grails+GWT monolith.

## ⚠ Stack pivot — React → Plotly Dash (decided 2026-06; STARTED 2026-06-25)
The lead developer who built the original metadata editor confirmed the team standardizes on **Plotly
Dash (Python)**, NOT React, and does **not** use USWDS. **FastAPI is also now in doubt** as the backend
(no further backend info yet). So the built React SPA in `frontend/` is being **migrated to Dash**. The
**Dash app lives in `frontend_dash/`** (separate folder); the React `frontend/` stays as-is and is now
**read-only reference** (like the legacy Grails app) — keep it until the Dash app reaches parity, then retire.
- **UPDATE (2026-07-20): full parity reached — `frontend/` is retired, safe to delete.** `frontend_dash/`
  now has real, built implementations of every tab the React app ever built — Investigators, Citation/
  Dataset Information, **Variables** (pH + TA descriptors, the type registry, list + picker + shared
  editor), **Extensions/Special Sections** (Biological Subjects, Physiological Response Study, Field
  Trial (mCDR), Model Output, **Sediment Studies**), and **Upload/Autofill** — and for several of these
  (Dataset Information, Upload) it exceeds what React had. The only remaining stub is **Overview** (`
  frontend_dash/sections/overview/overview.py`), and that was **never built in React either** (React's
  `EditorShell` rendered it via the same generic `SectionPlaceholder` it used for every unbuilt tab) — so
  `frontend/` has nothing to offer there either. **Conclusion: `frontend/` no longer contains anything
  `frontend_dash/` doesn't already have or exceed, for any tab.** It can be deleted. Treat every
  `frontend/src/...` path still cited below (e.g. in the Variables/Investigators implementation bullets)
  as historical — the porting they document is done; once `frontend/` is removed, ignore those paths and
  read `frontend_dash/` directly instead. This supersedes the 2026-07-15 partial-parity note below.
- **UPDATE (2026-07-15, superseded above):** parity was first reached for Investigators + Citation/Dataset
  Information; Variables/Extensions/Upload were still pending at that time.
- **Migration progress:** app shell (header + **left section navbar** + wide card content + sticky footer)
  with working 6-tab switching, and all five built tabs — **Investigators**, **Citation/Dataset
  Information**, **Variables**, **Extensions/Special Sections**, **Upload/Autofill** — are built and run in
  `frontend_dash/`. Only **Overview** is a placeholder stub (matching React's own unbuilt state for that
  tab — no porting work is blocked on it).
- **Full plan + reuse map:** `docs/react-to-dash-migration.md` (read it before any migration work).
- Key framing: the React app was **descriptor-driven**, so the expensive content (v4.9 field names, labels,
  help, required flags, vocabularies, `when` logic, ORCID mapping) lived in **framework-agnostic data +
  pure functions** — those were ported to Dash; only the React rendering/state layer was discarded. **It
  was NOT a rebuild from `designref/`** — the React descriptors/schemas were ported, not re-derived, and
  that porting is now largely done for the built tabs (see UPDATE above).
- Locked decisions: **Dash Mantine Components (DMC 0.14.7)** as the UI base · descriptors **hand-ported to
  Python dicts** (JSON Schemas reused verbatim via Python `jsonschema`) · `dcc.Store` for state ·
  pattern-matching callbacks for lists/arrays.
- **DMC needs React 18** (Dash defaults to React 16 → `r.useId is not a function`, blank page). `app.py`
  calls `dash._dash_renderer._set_react_version("18.2.0")` before creating the app — keep that.
- Sections below describe the **React implementation** as the spec that was reproduced in Dash ("what
  existed / the behavior that was ported"), with the stack names mapped per the plan — EXCEPT where the
  design has since changed (see the newref4 + no-completion-tracker notes below, which win). **All of this
  is now historical** (per the 2026-07-20 full-parity update above): every tab it describes is built in
  `frontend_dash/`, `frontend/` is retired, and the Dash code (`frontend_dash/descriptors/`,
  `frontend_dash/sections/`) is the current source of truth whenever it and this doc disagree.

## Team & my scope
- **Me (Raghav):** the **frontend** (built to v4.9, currently React; being migrated to **Plotly Dash** —
  see the Stack pivot above) AND the **frontend<->backend integration** — I co-own the JSON API contract.
- **Patrick:** the Python backend (persistence, JSON<->v4.9-XML mapping, XSD validation, NCEI submission,
  auth). **Note:** FastAPI is no longer certain — the backend stack/owner is being re-confirmed after the
  Dash pivot (open item with the mentor; see `docs/react-to-dash-migration.md`).
- I do **NOT** build the backend. The legacy Grails app in this repo is **read-only reference** (it is
  being replaced, not extended).

## designref/ — source of truth (NO GUESSWORK)
Read the relevant file before building; never guess field names, structure, or layout.

SCHEMA & FIELDS (authoritative):
- `designref/OCADS_XML_Schema__V2_0_.docx` — THE final schema (namespace `ncei.noaa.gov/ocads/v4.9`).
  Authority for element names, nesting, variable types, and which sections exist. Wins all conflicts.
- `designref/Metadata_template_4_9.xlsx` — field labels, required flags, controlled vocabularies, help text.
- `designref/LQ_All_except_variables.xml`, `designref/LQ_Variables.xml` — sample records (labelled v4.6;
  the docx wins if they differ).

DESIGN & PLAN:
- `designref/newref3.png` — THE current target layout. **Supersedes newref1/newref2.**
- `designref/OAPDataSystem.pdf` — my original UX + business-logic requirements; still standing.
- `designref/projectTimeline.pdf` — my week-by-week plan (current phase below).

## Architecture (full rebuild — frontend now pivoting to Dash)
Replace the Grails+GWT monolith with a **descriptor-driven editor (me) + a backend (Patrick)** over a
JSON/REST contract. The v4.9 schema is the shared source of truth. The frontend is currently a React SPA
and is being migrated to a **Plotly Dash (Python)** app (see Stack pivot + `docs/react-to-dash-migration.md`).
- Ownership boundary (UNCHANGED by the pivot): the **client renders + UX-validates + assembles document
  JSON, and NEVER emits or validates XML.** The **backend** owns persistence, JSON<->v4.9-XML mapping, XSD
  validation, NCEI submission, and auth.
- Backend stack/owner is being re-confirmed (FastAPI uncertain). Short-term, the Dash app may run the
  mocked endpoints (vocab, ORCID proxy, JSON-Schema validation) in-process; XML/XSD/NCEI stay backend-owned.
- Hosting/deployment is TBD — do not assume same-origin/Grails hosting.

## Frontend stack
**The only active build is Dash.** **Plotly Dash (Python)** with **Dash Mantine Components (DMC 0.14.7)**
replacing USWDS; `dash-iconify` for icons; `dcc.Store` replacing Zustand; pattern-matching callbacks for
lists/arrays; `jsonschema` reusing the existing JSON Schemas. App lives in **`frontend_dash/`**. Requires
the React-18 pin (see Stack pivot). See `docs/react-to-dash-migration.md`.
**Retired (React):** the old React 18 + TypeScript + Vite / USWDS SPA in `frontend/` reached full parity
with `frontend_dash/` on 2026-07-20 (see Stack pivot UPDATE above) and is safe to delete — do not port
from it or extend it; read `frontend_dash/` directly instead.

## Working in parallel with the backend
Agree a JSON API contract (derived from the v4.9 schema + the Grails evaluation), build against **mocks**
(React: MSW; Dash: in-process stub callbacks), and integrate when the real backend endpoints land. The
contract shape is captured in `frontend/src/mocks/handlers.ts` and reused for Dash. Buttons that
produce/validate XML (Preview/Export, Validate) call backend endpoints (mocked for now) — the client never
builds or validates XML.

## ⚠ Design direction UPDATE (2026-06-29) — Dash now matches the React look (mentor's call)
The mentor liked the **React frontend's design** and wants it as the primary design going forward, so the
Dash chrome was **rebuilt to match `frontend/src/index.css`** and this **supersedes the newref4 nav model
below**: **TOP icon section tabs** (navy bar; the left navbar is GONE) + a **2-column workspace** (left
step-card nav for in-tab navigation + wide **collapsible content cards** with numbered sub-sections + field
grid) + a global sticky **action footer** (Previous / Save draft / Save & continue). Header is navy
**#06162B**; site is **"SDIS Metaeditor"**. **Completion tracking stays fully removed** (no donut / % /
"X of N" / green checks — the newref4 no-completion decision still holds; only its left-navbar bullet is
reverted). **pH + TA are built in the Dash Variables tab** (descriptors ported verbatim to
`frontend_dash/descriptors/` + the form engine in `frontend_dash/shared/form_engine.py`; conditional fields
toggle off the two branch selects; arrays + collapse + scrollspy wired). At the time this was written the
visual spec was `frontend/src/index.css` + `shell/*` — that's what was built from; **per the 2026-07-15
parity update above, `frontend_dash/assets/styles.css` + `layout.py` are now themselves the current
visual reference, not `frontend/`.** Do NOT re-add the left navbar or any completion UI.

## Design direction — newref4 is now the target (supersedes newref3) for the Dash build
**`designref/newref4.png` is the primary design** for the Dash app and **supersedes newref3** (which itself
superseded newref1/2). What newref4 changed vs. newref3 (these WIN over the newref3 list below):
- **Bring back the main LEFT section navbar** (the 6 tabs live in the left sidebar). **Drop** the middle
  top-tab nav AND the left in-tab subsection/step-card nav.
- **Remove the global completion tracker entirely** — NO donut, NO percentage, NO "X of M sections" / "X%".
  Rationale: you can't know how many variables/people a user intends to add, so a global % is meaningless.
  Replace it with **contextual counts + status**: "People (N)" / "Variables (N)" / files-added lists, and
  per-item badges ("Complete" / "N issues") + red required-field highlighting. (A "Show required only"
  filter was part of this idea originally; the mentor confirmed it is NOT needed and it has been dropped
  — do not build one.)
- **6 top-level tabs (renamed):** Investigators · Citation · Variables · **Extensions** (was "Special
  Sections") · Upload · Overview (was "Review & Submit").
- Keep: dark ocean-blue header, wide white card content, compact ~13px density, "Required" badges, no gov banner.

The newref3 description below is **historical / React-era** — read it for the unchanged bits (header
contents, card style, sticky footer) but the newref4 bullets above override the nav + completion model.

### (Historical, newref3) App-like metadata editor per `designref/newref3.png`. Build ON the existing
shell (`src/shell/`) — restyle, don't restart.
- **No gov banner** (newref3 shows it — keep it removed).
- **App header:** logo + "OAP Metadata Editor 2.0" + a Draft pill + dataset selector + actions
  (Preview / Save Draft / Download JSON / Review).
- **Top section tabs** with icons + completion state (green check when complete; active highlight).
- **Slim top summary strip** under the tabs (full-width): a small Completion donut ("X% / N of M
  sections complete") plus a compact last-saved + missing-required + "View Validation" affordance.
- **NO right rail, NO quick actions** (both removed). Two columns: left step-card nav + a WIDE content area.
- **Left step-card nav (KEEP):** section title + "X of N" + progress bar; field-group step cards with
  status + scroll-spy; completed groups go green.
- **Content = collapsible group cards** with a "Required" badge, numbered sub-sections, multi-column
  field rows, and a breadcrumb (e.g. "pH > Identity & units").
- **Sticky footer:** Previous / Save draft / Save & continue + an auto-saved indicator.
- **Density:** compact, ~13px body font (508-legible). Clean professional palette per newref3. Stretch
  content to use the full width.

## UX requirements from OAPDataSystem.pdf (standing)
- Kill redundant entry (reusable person+affiliation bundle, auto-filled).
- Conditional fields (descriptor `when` logic).
- Progress feedback (completion donut + left/top green coloring + missing-required).
- Destructive-action safety (Clear All confirm + brief undo).
- Helpful placeholders (examples, not label repeats).
- ORCID->ROR auto-fill, reusable reference data, clone a submission — need backend support; build the UI
  and coordinate with Patrick. (ORCID import is now built: the Investigators tab pulls name + affiliations
  + ROR from ORCID via a mocked backend proxy — see "Editor tabs — Investigators".) Cross-dataset/
  cross-user reusable people directory + clone-a-submission still pending Patrick's backend.

## Schema -> UI (v4.9) — from the docx + xlsx, no guesswork
- Variables live in `<variables_by_type>`; each `<variable xsi:type="...">` is polymorphic:
  `std_observed_variable`, `DIC`, `TALK`, `pH` (+ pCO2 types). Common fields: standard_name,
  dataset_variable_names, units, observation_type, overall_uncertainty, qc_steps_taken; a `measured`
  block (collection + `analysis` {instrument, calibration, certified_reference_material, method,
  sensor_data_conversion}) and/or a `calculated` block.
- **pH** (`xsi:type="pH"`): adds ph_scale, ph_report_temperature, measurement_temperature, etc.
  pCO2-discrete/continuous add co2_report_temperature (+ continuous adds co2_drying_method, atm_co2,
  xco2_pco2/pco2_fco2 calculation methods). **TA** (`xsi:type="TALK"`) adds top-level `units` plus the
  titration fields `blank_correction` / `cell_type` / `curve_fitting` (sibling of `analysis`); its
  calibration omits the pH-only `pH_standards` / `pH_indicator_dye` / `temperature_calibration`. (So
  DIC/TALK are NOT field-identical to the base — verify each type against the docx; built TA descriptor
  lives in `frontend/src/descriptors/taVariable.ts`.)
- **xsi:type naming — verify, don't guess:** the **docx** uses `DIC` / `TALK` / `pH` /
  `co2_discrete_variable` / `co2_continuous_variable` / `std_observed_variable`; the older sample
  `LQ_Variables.xml` uses `*_measured` variants (`DIC_measured`, `TA_measured`, `pH_measured`). The
  **docx wins**; `variableTypes.ts` uses the docx names. Re-check exact spelling in the docx before
  authoring a new type's descriptor.
- Document sections (tabs): Investigators (data_submitter / dataset_contact / cited_authors), Citation
  (title/description/purpose/license/fair_use), Time & Location (data_coverage), Funding, Platforms,
  Variables, the mCDR/special sections (biological_subjects, physiological_response_study, field_trial,
  model_output, sediment_study) when applicable, File upload, Review.

## Editor tabs — Variables (DECIDED: one unified tab)
v4.9 variables are **dynamic and polymorphic** — DIC, TALK, pH, the two pCO2 types and the generic
`std_observed_variable` are all just `<variable xsi:type="...">` inside one `<variables_by_type>`,
sharing the same base fields and differing only in a few type-specific elements. So there is **ONE
"Variables" tab**, NOT a tab per type (the legacy GWT app's separate DIC/TA/pH/pCO2A/pCO2D tabs were
redundant — confirmed against the V2.0 docx + LQ_Variables.xml; see docs/grails-backend-evaluation.md).
- UX: the Variables tab is a **list** the user populates. "+ Add variable" picks a **type**, then opens
  one shared **variable editor** = shared base fields + the type-specific fields swapped in by `xsi:type`.
  Each variable is a card with live completion status; the tab rolls those up.
- Do NOT hardcode DIC/TALK/pH/pCO2 as the universe — it's a user-added list (a dataset may have several
  of one type, or none).
- Implementation (built in `frontend_dash/`, the active app): `descriptors/variable_types.py` (the type
  registry; `xsiType` strings taken verbatim from the V2.0 docx) + `descriptors/ph_variable.py` /
  `ta_variable.py` / `dic_variable.py` / `co2_discrete_variable.py` / `co2_continuous_variable.py` /
  `std_observed_variable.py` (per-type descriptors) + `sections/variables/variables.py` (list + picker +
  shared editor via `shared/form_engine.py`). (Historical: this originated as `frontend/src/descriptors/
  variableTypes.ts` + `VariablesSection.tsx` in the now-retired React app — see Stack pivot.)
- **Variable researchers reference people, not re-typed:** each variable's `measurement_researcher` /
  `qc_researcher` is a `personSelect` picker that points at a Person in the registry by `object_id` (+
  local role/comment) — identity data is only ever entered in the Investigators tab (see below).

## Editor tabs — Investigators (DECIDED: enter each person once, reference everywhere)
v4.9 stores every person **once** in a `<people>` collection and references them by `object_id` from each
role: `data_submitter`, `dataset_contact/person`, each `cited_authors/author`, and the variable-level
`measurement_researcher` / `qc_researcher` (each = `object_class="Person" object_id="IDxxx"` + local
`role`/`comment`; authors also carry `order`). The docx note confirms instruments work "as is done with
people and organizations." So the Investigators tab is the **single editor of people** — enter/import a
person once, assign roles, and reference them elsewhere; no redundant re-entry (kills the legacy app's
re-typing across Data Submitter / Investigator / Citation panels).
- **Schema gap (coordinate with Patrick):** the docx `<people>`/`<organizations>` containers are EMPTY
  even in the sample, so person-record *internal* field names aren't pinned by the docx. Field set is
  drawn from `Metadata_template_4.9.xlsx` (Full Name, Affiliated Institution, Phone, Email, ORCID;
  institution->ror.org) + legacy `Person.groovy`. A person has **one or more affiliations** (array).
  Lock the exact JSON<->`<people>`/`<organizations>` contract (esp. affiliations inline vs. org
  `object_id` references) with Patrick.
- UX: a **list** you populate ("+ Add person" or import from ORCID), plus role assignment (data submitter
  / optional dataset contact / ordered cited authors). Each person opens the shared **`SectionEditor`
  chrome** (same left step-card nav + completion donut + scroll-spy + footer as the pH/TA editors).
- **ORCID import** is inline in the Identity & contact card (the `orcidImport` field kind = ORCID input +
  adjacent "Import from ORCID" button + per-affiliation choose-which-to-apply chooser). It calls a
  **mocked backend proxy** `GET /api/orcid/:id` which proxies the real ORCID public API (CORS, no auth)
  and maps name + employments->affiliations (ROR from `disambiguated-organization`); a canned record wins
  for the offline demo. Patrick owns the real proxy + ROR enrichment later — the client never calls
  external services in production.
- Implementation (built in `frontend_dash/`, the active app): `state.py` `STORE_PEOPLE` (session
  `dcc.Store` registry — people + role assignments + `ID00n` ids; the cross-tab document store, since
  people are referenced from other tabs) + `sections/investigators/investigators.py` (list + role
  assignment + per-person editor via `shared/form_engine.py`) + the `orcidImport` / `personSelect` field
  kinds handled in `shared/form_engine.py`. (Historical: this originated as `frontend/src/shell/
  peopleStore.ts` (Zustand) + `personBundle.ts` + `InvestigatorsSection.tsx` in the now-retired React app
  — see Stack pivot.)

## Current phase (per projectTimeline.pdf)
The React→Dash stack pivot (started 2026-06-25) reached **full parity as of 2026-07-20**: every tab the
React app had built now has a built, equal-or-better implementation in `frontend_dash/` — Investigators,
Citation/Dataset Information, Variables, Extensions/Special Sections (incl. Sediment Studies), and Upload/
Autofill. `frontend/` is retired and safe to delete (see Stack pivot UPDATE above). Only **Overview**
(section statuses + Submit-to-NCEI) remains a placeholder — this was never built in either app, so it's a
genuinely new build, not a port. **Next concrete step: build the Overview/Review & Submit tab.** The
API contract with Patrick's backend is still the other open item (see Team & my scope). This tracker was
previously stale (said "Week 2" / "Next: Variables tab") — that text is gone now.

## Conventions
- Minimal, surgical edits; no whole-file rewrites. TypeScript strict; avoid `any`.
- Descriptor-driven components; reuse the field registry.
- Accessibility required (keyboard nav, labels, status not conveyed by color alone, 508 contrast).

## Do NOT
- Build the backend — that's Patrick's (stack being re-confirmed; FastAPI uncertain). Build UI + mocks; coordinate.
- Modify the legacy Grails app — it is read-only reference, being replaced.
- Generate / emit / validate XML on the client.
- Guess field names / structure / layout — read designref/ (V2.0 docx + xlsx + newref3) first.
- Re-add the gov banner; commit secrets.
- Read or port from `frontend/` for **any** tab — full parity was reached 2026-07-20 (see Stack pivot),
  `frontend/` is retired and safe to delete, and `frontend_dash/descriptors/` + `frontend_dash/sections/`
  are themselves the reference now. The only exception is Overview, which was never built in either app —
  build it fresh from `designref/` (newref4 + the docx/xlsx), not from a nonexistent React version.
- Start Dash migration/feature work without reading `docs/react-to-dash-migration.md` first for historical
  context on the porting decisions, even though the porting itself is done.

## Repo / run reference
- This repo holds: the legacy Grails app (reference) · my **`frontend_dash/` Dash app (the only active
  frontend build)** · `frontend/`, the old React app — **retired as of 2026-07-20** (full parity reached,
  see Stack pivot), kept on disk only until deleted; if it's gone by the time you read this, ignore every
  `frontend/src/...` path elsewhere in this file, they're historical.
- **Run the Dash app:** `cd frontend_dash && pip install -r requirements.txt && python app.py` ->
  `127.0.0.1:8050`. Stack: dash 2.18, dash-mantine-components 0.14.7, dash-iconify 0.1.2 (max is 0.1.2).
  Structure: `app.py` (instance + nav routing), `layout.py` (shell), `state.py` (SECTIONS + dcc.Store),
  `theme.py`, `assets/styles.css` (newref4 chrome), `shared/` (components/mock_data/validation/ids),
  `sections/<tab>/<tab>.py` (each exposes `layout()` + `register_callbacks(app)`).
- To run the legacy app for study: `./gradlew GWTCompile` then `./gradlew bootRun` -> `localhost:8383/oap`
  (use the gradlew wrapper; old Gradle pinned).
- The backend is Patrick's (separate; stack being re-confirmed after the Dash pivot).