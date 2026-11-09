# Legacy Grails Backend Evaluation (Week 2)

**Purpose:** Document how the existing Grails app in this repo works so Patrick (FastAPI) and I
(React + integration) know what the new backend must reproduce, and so we can derive the JSON API
contract. Every claim below is grounded in the actual code (read-only; nothing was modified).

**Stack:** Grails 3 + GWT 2.7 monolith. `server.contextPath: /oap`, `port: 8383`
(`grails-app/conf/application.yml`). GORM/Hibernate persistence to MySQL (prod) / H2 (dev/test).
XML work is delegated to three hand-supplied jars in `lib/`: `oads_xml.jar` (OADS **a0.2.2** JAXB-ish
builders + reader/writer), `excel2oap.jar` (spreadsheet→OCADS XML), `tws_util.jar`.

---

## 1. How the current system works

### Endpoints (controllers)
Routing is the Grails default `/$controller/$action?/$id?` (`UrlMappings.groovy`); the scaffold CRUD
routes are explicitly disabled (mapped to `missing`). Real endpoints:

**`DocumentController`** — the core API:
- `getDoc/$id` — load a record as **deep JSON**. Resolves `id` as numeric PK → else
  `datasetIdentifier` → else `Citation.expocode`.
- `saveDoc/$id` — accepts a **JSON body**, builds `new Document(json)`, mints a `datasetIdentifier`
  via `utilsService.idToShortURL(currentTimeMillis)` when absent. Persists by **delete-prior +
  insert** (not a real update; see `_saveDoc`). Returns a plaintext document-location URL. If a
  `DocumentUpdateListener` is registered for the dataset, schedules a callback (below).
- `getXml/$id` — returns OADS a0.2.2 XML (`text/xml`).
- `xml/$id` (`?v=ocads`) — downloadable XML attachment; default = OADS a0.2.2 (`OadsXmlService`),
  `v=ocads` = legacy OCADS text XML (`XmlService`).
- `preview/$id` — XSL-transforms the XML to **HTML preview** (`ocads_a0.2.2.xsl` via Xalan).
- `upload/$id` — multipart `xmlFile`; an `.xml` is parsed (versioned OADS via `oads_xml.jar`, or
  legacy via `XmlService`), a spreadsheet is translated via `excel2oap.jar`. Returns the parsed
  Document as JSON — **does not save** (round-trips to the client for editing).
- `postit/$id` — multipart `xmlFile` + `notificationUrl`; parses, saves, and **registers a
  callback listener**.
- `_delete`, `test`, `error`, `missing` — utility.

**`OracleController`** — controlled-vocabulary **autocomplete** (substring match, returns JSON
suggestion lists): `variable`, `instrument`, `observationType`, `platform`, `institution`,
`funding`, `country`.

**`FundingController.getGrantInfo/$id`** — returns one grant's `{agency, title, number}`.

### Domain model / persistence
GORM domain classes in `grails-app/domain/oap/` (tables in `ioap_me.sql`). `Document` is the
aggregate root: `hasOne` `dataSubmitter, citation, timeAndLocation, dic, pco2a, ta, ph, pco2d`;
`hasMany` `platforms, investigators, variables, funding`; all `cascade: 'all-delete-orphan'`.
Note the **variable types are hardcoded as fixed `hasOne` slots** (`dic/ta/ph/pco2a/pco2d`) — this is
the a0.2.2/OCADS shape, **not** the v4.9 polymorphic `variables_by_type` list.

### Domain ↔ XML mapping (the heart of it)
- `OadsXmlService.groovy` (~1500 lines) maps `Document` ↔ `OadsMetadataDocumentType` ↔ a0.2.2 XML
  using `gov.noaa.ncei.oads.xml.v_a0_2_2.*` builder types and `OadsXmlReader`/`OadsXmlWriter` from
  `oads_xml.jar`. `buildMetadataDoc()` (domain→XML) and `buildDocumentFromMetadata()` (XML→domain)
  are **entirely hand-written, field-by-field**.
- `XmlService.groovy` (~1656 lines) is a **second** hand-written mapper for the older legacy OCADS
  text XML (read + write), plus the `excel2oap.jar` spreadsheet path.
- There is **no XSD validation** in the code. Input XML parsing is XXE-hardened (`_createXDoc`);
  output validity rests on the jar's builders. The XSL/Xalan transform is only for the HTML preview.

### Controlled vocabularies
`VocabularyService` loads term lists from `content/MetadataEditor/vocabularies/.../*.txt`
(`DynamicVocabulary`, hot-reloads on file mtime) for variables/platforms/instruments/institutions;
observation types are hardcoded; the country list is a hardcoded JSON string in `OracleController`;
funding is loaded from an **Excel spreadsheet** via Apache POI (`FundingService`).

### Submission to NCEI
There is **no direct NCEI submission** in this app. The handoff is a **callback**:
`DocumentUpdateListener` stores a `notificationUrl`; on `saveDoc`/`postit` the editor HTTP-POSTs the
generated OADS XML (`Content-Type: text/xml`, `Location` header = doc URL) back to that URL. The
larger **SDIS / OAP Upload Dashboard** registers itself as the listener and is what actually carries
the record onward toward NCEI. The editor is effectively an embeddable sub-app of that dashboard.

### Auth & file upload
- **No authentication or authorization of any kind** — no Spring Security, no interceptors, no
  login. All endpoints are open; the editor trusts whatever host embeds it.
- File upload is Grails multipart; files are stashed to disk (`utilsService.stash`). Size limits are
  **inconsistent**: `grails.controllers.upload` allows ~154 MB but `spring.servlet.multipart` caps
  10 MB.

---

## 2. What the FastAPI backend must reproduce

**API surface the React client needs** (JSON in/out unless noted):
- `GET  /documents/{id}` — load a record as JSON (replaces `getDoc`).
- `POST/PUT /documents/{id}` — save record JSON; return id/location (replaces `saveDoc`). Do a
  **real upsert**, not delete+insert.
- `GET  /documents/{id}/xml?dialect=…` — server-generated **v4.9** XML (replaces `getXml`/`xml`).
- `POST /documents/{id}/preview` — human-readable preview (replaces `preview`).
- `POST /documents/import` — upload XML/spreadsheet → return parsed record JSON (replaces `upload`).
- `GET  /vocab/{kind}?q=…` — autocomplete for variables, platforms, instruments, institutions,
  observation types, funding, country (replaces `OracleController`).
- `GET  /funding/{grant}` — grant detail (replaces `getGrantInfo`).
- `POST /documents/{id}/submit` (or callback registration) — the NCEI/dashboard handoff.
- List/CRUD endpoints (the legacy app never exposed a clean "list my datasets" — add one).

**Backend-owned responsibilities** (per CLAUDE.md, the client never touches XML):
- **JSON ↔ v4.9-XML mapping** — the single biggest job. The legacy hand-written mappers are a
  *behavioral reference only*; they target a0.2.2/legacy OCADS, not v4.9.
- **XSD validation against the v4.9 schema** — a real capability the legacy app lacks; the client's
  Validate/Preview buttons depend on it.
- **Vocabulary lookups** — variables/platforms/instruments/institutions/observation-types/funding/
  country, sourced from NCEI vocab files (`docs/NCEI_vocabs/`) + a funding spreadsheet.
- **Persistence** of draft + finalized records (real updates with versioning).
- **NCEI submission path** — reproduce or modernize the callback-to-dashboard handoff.
- **Auth** — add it (the legacy app has none).

---

## 3. Gaps & gotchas to carry into the rebuild

- **Schema is a0.2.2, target is v4.9.** Nothing here is v4.9. The variable model is fixed-type
  `hasOne` slots (`dic/ta/ph/pco2a/pco2d`); v4.9 uses a dynamic polymorphic `variables_by_type`
  list. mCDR / biological / model-output sections are **absent**. Treat the legacy field mapping as
  a hint, re-derive everything from the V2.0 docx + xlsx.
- **The mapping is hand-written and large** (~1500 + ~1656 lines across two services + opaque jars).
  Do not try to port it 1:1; Patrick should generate the FastAPI mapping from the v4.9 schema.
- **No server-side XSD validation today** — this is a *new* requirement, not a port.
- **Save is delete-then-insert**, identified by a minted short-URL `datasetIdentifier`, not a stable
  PK. No optimistic-locking that actually works. Design clean upsert + versioning instead.
- **No auth, and DB passwords are committed** in `application.yml` (e.g. `webster`, `qc4socat3`
  across many environment blocks). Do not carry these forward; FastAPI needs real auth + secret
  management. Flag the committed secrets for rotation.
- **Inconsistent upload limits** (154 MB vs 10 MB) — pick one deliberately.
- **NCEI handoff is indirect** — the editor only POSTs XML to a registered dashboard callback; it
  never talks to NCEI itself. Confirm with Patrick whether FastAPI owns the full submission or keeps
  the dashboard-callback boundary.
- **Three binary jars** (`oads_xml`, `excel2oap`, `tws_util`) encode logic we can't read here; the
  spreadsheet-import path in particular has no source — budget time to re-implement or wrap it.
