# React → Plotly Dash Migration Plan (UI/UX system + reuse strategy)

> **Status:** decided, not yet started. The current `frontend/` React app stays as-is and becomes
> read-only reference once the Dash port begins. This document records the decision and the reuse map so
> no schema work is re-derived from `designref/`.

## Context / why

The lead developer who built the original metadata editor confirmed the team standardizes on
**Plotly Dash (Python)**, not React, and does **not** use USWDS. **FastAPI is also now in doubt** as the
backend (no further backend info yet). So the React SPA in `frontend/` cannot continue and the UI/UX system
is re-planned on Dash.

**Crucial framing:** the React app is *descriptor-driven* — forms are declarative data trees rendered by a
generic engine. The expensive, hard-won assets (field names mirroring v4.9, labels, help, required flags,
controlled vocabularies, conditional `when` logic, completion rules, ORCID mapping) live in
**framework-agnostic data + pure functions**, not in React components. Those port to Dash; only the
rendering/state-binding layer is thrown away. **The migration is a re-skin of the rendering layer over a
reused logic/data core — not a rebuild from `designref/`.**

## Decisions locked

- **UI component base:** **Dash Mantine Components (DMC)** — *pending confirmation that the mentor's team
  doesn't have an internal Dash component kit we must use instead.* DMC ships the exact widgets newref3
  needs (see "Why DMC").
- **Descriptor reuse strategy:** **hand-port to native Python dicts / Pydantic** (not JSON serialization).
- **First milestone:** **one-tab proof of concept** (the pH variable editor) end-to-end to validate the
  descriptor→Dash renderer before porting everything.

---

## What we KEEP / REUSE (no rewrite of content)

### A. Source-of-truth design + product decisions — 100% reusable, unchanged
- All of `designref/` (V2.0 docx, template xlsx, sample XMLs, **newref3.png**) — still the authority.
- Every product/IA decision already recorded in `CLAUDE.md`: one unified **Variables** tab (polymorphic
  `xsi:type`), **enter-each-person-once** people registry referenced by `object_id`, no gov banner, the
  newref3 layout (header + icon tabs + slim summary strip + two-column step-card nav + wide content +
  sticky footer), the strict completion model, ORCID→affiliations import. **None of this is re-decided.**

### B. Framework-agnostic logic/data — hand-port to Python
Pure data or pure functions in the React app; they become Python dicts / functions. The *content* is the
reuse; only the language changes.

| React source | What it is | Port target |
|---|---|---|
| `descriptors/phVariable.ts` | pH form descriptor tree (labels, help, required, `when`) | Python dict (POC tab) |
| `descriptors/taVariable.ts` | TA form descriptor tree | Python dict |
| `descriptors/personBundle.ts` | one-person form (identity + affiliations array) | Python dict |
| `descriptors/variableTypes.ts` | xsiType→descriptor registry (verbatim v4.9 names) | Python registry |
| `form-engine/types.ts` | descriptor model (Field/Group/Array/Condition shapes, field "kinds") | Pydantic models / dataclasses |
| `form-engine/conditions.ts` | `getByPath` / `collectPaths` / `evaluateCondition` (~37 lines) | Python functions |
| `shell/completion.ts` | `computeProgress` / `statusFromProgress` / `collectLeafLabels` (strict completion) | Python functions |
| `shell/sections.ts` | tab registry + `adjacentSections` / `anchorDomId` | Python data |
| `shell/peopleStore.ts` (model) | `PeopleState` shape, `formatObjectId` (`ID00n`), `personDisplayName`, role assignments | Python state model in `dcc.Store` |
| `validation/phVariableSchema.ts`, `taVariableSchema.ts` | **JSON Schema (draft-07)** | Reuse JSON **verbatim** via Python `jsonschema` — language-neutral, no rewrite |
| `vocab/types.ts` + `mocks/vocabularies.ts` | vocabulary shape + canned vocab data (ph_scale, observation_type, NERC URIs, …) | Python dicts |
| `mocks/handlers.ts` → `mapOrcidRecord`, `normalizeOrcid`, `mockOrcidRecords` | ORCID public-API JSON → person/affiliations mapping + canned Brendan Carter record | Python function + dict |
| `types/metadata.ts` | domain model (PersonRecord, Affiliation, VocabRef, PersonRef, pH types) | Pydantic models — doubles as the JSON contract |
| `mocks/handlers.ts` (routes) | JSON API contract (`/api/vocabularies/:id`, `/api/orcid/:id`, `/api/metadata/draft`) | reused as contract spec for Dash callbacks / future backend |

> The two **JSON Schemas** are the one thing reused byte-for-byte (JSON is language-neutral; Python's
> `jsonschema` validates the same object Ajv did). Everything else above is hand-ported.

### C. Styling — partially reusable
- `src/index.css` is **~1037 lines**; only **~22 lines reference USWDS** (`usa-*`). The bulk is custom
  newref3 chrome (navy header, sticky icon tabs, two-column workspace grid, completion donut, step cards,
  collapsible content cards, sticky footer, status dots). Dash serves CSS from an `assets/` folder, so the
  **custom (non-`usa-`) rules port largely as-is** as a fallback/override layer.
- The **design tokens** (`:root` navy/blue/green/amber palette, sticky heights, 13px compact density) port
  directly to a DMC theme + CSS variables.
- The `usa-*`-coupled form-input styling is dropped (USWDS abandoned); DMC components replace it.

## What we DISCARD (React-only — not portable)
- All `.tsx` rendering: `form-engine/FieldRenderer`, `FormRenderer`, `registry.tsx`, every
  `form-engine/fields/*`, and all `shell/*.tsx` (EditorShell, SectionEditor, SectionWorkspace, SectionNav,
  AnchoredGroup, CardSubsection, VariablesSection, InvestigatorsSection, AppHeader, ActionFooter, donut,
  icons, StatusDot).
- React ecosystem: React Hook Form, **Zustand** (hooks), **TanStack Query**, **MSW**, Vite, the
  `useScrollSpy` / `useVocabulary` / `useOrcidLookup` / `useFieldVisible` hooks, Vitest/Playwright/RTL.
- `@trussworks/react-uswds` + `@uswds/uswds`.

The *concepts* survive even where the code doesn't: registry→component lookup, reactive completion,
cross-tab store, scroll-spy — all have Dash equivalents.

---

## Target Dash architecture

Keep the descriptor-driven philosophy — it is the core value and the reason the migration is cheap. Rebuild
the *renderer + state binding* in Dash over the ported descriptor/logic core; do not hand-build each page.

1. **Descriptor → Dash renderer.** A generic Python function maps a descriptor node to DMC components (the
   Python analog of `registry.tsx` + `FieldRenderer`). Field `kind` → DMC widget:
   - `text`/`textarea`/`number` → `dmc.TextInput` / `dmc.Textarea` / `dmc.NumberInput`
   - `select` → `dmc.Select`; `vocab` → `dmc.Autocomplete` (datalist analog)
   - `checkbox` → `dmc.Checkbox`
   - `group` → `dmc.Accordion` / `dmc.Stack` (named groups add JSON nesting, as today)
   - `array` → repeatable rows via **pattern-matching callbacks** (`MATCH`/`ALL`) — the Dash-native way to
     handle the Variables list, the people list, and affiliation arrays.
   - `orcidImport` / `personSelect` → composite custom components (ORCID input + button; person picker).
2. **State** → `dcc.Store` instead of Zustand. The cross-tab **people registry** becomes a
   `dcc.Store(storage_type='session')` holding `PeopleState`; editor chrome state (active tab, per-section
   status/progress) a second store. Completion runs in a callback feeding the tabs/donut/nav.
3. **Conditional `when`** → evaluated server-side via the ported `evaluateCondition`; hidden fields are
   excluded from assembled JSON and completion (as today).
4. **Backend-facing calls** (vocab fetch, ORCID lookup, draft save, validate/preview) → Dash callbacks. The
   ORCID proxy + JSON-schema validation can run **inside the Dash app short-term** (Python already has the
   ported mapping + `jsonschema`) standing in for the not-yet-known backend, preserving the `handlers.ts`
   contract. The client-never-emits-XML boundary still holds: XML/XSD/NCEI submission stays backend-owned
   whenever that backend is settled.
5. **Scroll-spy** → DMC `Stepper`/`NavLink` active state via a clientside callback or built-in component;
   nice-to-have, not blocking.

### Why DMC (vs. alternatives)
newref3's signature widgets map to built-in DMC components, so much of the custom React shell logic becomes
configuration instead of hand-built code:
- completion **donut** → `dmc.RingProgress`
- **collapsible content cards** → `dmc.Accordion`
- **step-card left nav** → `dmc.Stepper` / `dmc.NavLink`
- **icon tabs with completion badges** → `dmc.Tabs` + `dmc.Badge`
- **"Required" pills / status** → `dmc.Badge` / `dmc.Indicator`

Lowest-effort path to newref3 fidelity. *(Bootstrap/core-Dash would require rebuilding these by hand.)*
**Open item:** confirm with the mentor there's no mandated internal Dash kit before committing DMC.

---

## First milestone — one-tab proof of concept (pH variable editor)

1. New Python Dash project (separate from `frontend/`; `frontend/` becomes read-only reference, like the
   Grails app). Add DMC.
2. Port the descriptor **model** (`form-engine/types.ts`) + **`conditions.ts`** + **`completion.ts`** to
   Python (~150 lines total).
3. Port **`phVariable.ts`** to a Python descriptor dict and reuse **`phVariableSchema`** JSON verbatim.
4. Build the **descriptor→DMC renderer** + one section's chrome (content cards, step-card nav, donut,
   sticky footer) for the pH editor only.
5. Wire callbacks: live completion/progress, `when` visibility, vocab autocomplete (ported canned vocab),
   and "Save draft" hitting a stub callback that returns the `handlers.ts` contract shape.

If this slice reproduces the React pH editor's behavior + newref3 look, the pattern generalizes to TA, the
polymorphic Variables list, and the Investigators/people registry (+ ORCID import) by porting their
already-built descriptors and reusing the same renderer.

### Verification (POC)
- Run the Dash app; open in a browser.
- Compare against the React pH editor and `designref/newref3.png`: render the pH form, toggle a
  `reporting_method` branch and confirm `when` fields show/hide, fill fields and confirm donut + nav + tab
  status update (strict completion: green only when all visible leaves filled), Save and confirm the
  assembled JSON matches v4.9 field names and the `/api/metadata/draft` contract.
- Port `completion.test.ts` / `conditions.test.ts` cases to `pytest` to prove ported pure logic matches
  React behavior exactly.

## Open items / coordinate
- **Mentor:** (a) is there a mandated internal Dash component library (could override DMC)? (b) any shared
  app shell/theme to build on? (c) what *is* the backend now FastAPI is uncertain — does Dash own
  persistence/validation, or is there a separate service and a still-valid JSON contract?
- Keep the React `frontend/` in-repo as **read-only reference** during the port; retire once parity reached.
