# Regression baseline — Variables tab refactor

Captured before any refactor edits, against a live `python app.py` dev server
(dash 2.18.2 / dash-mantine-components 0.14.7 / dash-iconify 0.1.2).
See the approved plan at `C:\Users\malib\.claude\plans\i-am-refactoring-the-curious-llama.md`
(Part 3 — Verification) for how these are used.

**Delete this whole `.baseline/` directory once the refactor's final diff is verified** — it is
untracked scratch output, not a permanent test fixture.

## Files

- `deps_before.json` — full `/_dash-dependencies` response. 30 callbacks total app-wide; 8 mention
  `variable`/`var-` (the tab's own 8: `render_content`, `open_type_modal`, `confirm_add`,
  `close_type_modal`, `mutate`, `reorder_variables`, `toggle_visibility`, `array_edit`).
- `render_empty.json` — `variables-content.children` with `{"variables": [], "next_seq": 1}`,
  `active-variable-store: null`. 3370 chars.
- `render_type_<xsi_type>.json` — one variable of that type, active, empty `people-store`. One file
  per of the six types (`std_observed_variable`, `DIC`, `TALK`, `pH`, `co2_discrete_variable`,
  `co2_continuous_variable`). Sizes range 44.7K–70.4K chars (co2_continuous is the largest, 10 cards).
- `render_dup_ph_active_v1.json` / `render_dup_ph_active_v2.json` — two pH variables (`v1`, `v2`),
  each captured as the active one — exercises the ` #1`/` #2` ordinal-suffix logic. Both 51298 chars
  (same editor size; only the list-pane active-card marker differs).
- `render_people_populated_ph.json` — one pH variable, active, with a 2-person `people-store`
  (`ID001`/`ID002`) — exercises `personSelect` option population in the researchers card.
- `render_mixed_none_active.json` — 3 variables of different types, nothing active — list pane +
  disabled Sections nav only, no editor form. 7366 chars.
- `section_<id>.json` — `section-content.children` for all six top-level tabs (`import`,
  `investigators`, `citation`, `variables`, `extensions`, `overview`), captured via the same
  `active-section-store` → `render_section` path `app.py` uses. Proves no other tab errors before any
  edit; re-run and diff after each step to prove no cross-tab regression. Note `investigators`/
  `citation`/`variables` are intentionally tiny here (910–1761 chars) — their real content is filled
  by a separate store-driven callback that layout() does not call directly; `extensions` renders its
  full form inline in `layout()` (43181 chars) since it has no autofill dependency forcing a
  store-driven render.
- `capture.py` — the script that produced the `render_*.json` files above. Idempotent; safe to re-run
  after each step (server must be running on :8050 first) to regenerate for diffing.
- `server.log` — stdout/stderr of the baseline `python app.py` run (no traceback expected).

## D2 — visibility desync after rebuild (not captured here)

The plan's Step 0 asked for a manual browser recording of whether, after setting
`reporting_method = calculated` on an open pH variable and then adding a second variable (which
re-renders the whole tree from `vtype["defaults"]`), the calculated-branch fields stay visible or
snap back to the measured-branch default. **This could not be captured this session** — the
`claude-in-chrome` browser tool was declined by the user, and DMC's `persistence_type="session"`
values live in the browser's `sessionStorage`, which is not observable via a plain `curl` POST to
`/_dash-update-component` (that endpoint only reflects the request's own JSON `value`, never
real client-side persisted state).

**Do not skip this** — it's the one baseline fact in the plan that needs a real browser. Before
relying on Phase A's "byte-identical" guarantee for this specific interaction, either:
1. Run the check manually in a browser (`http://127.0.0.1:8050` → Variables → add a pH variable →
   set "Reporting method" to Calculated → add a second variable → observe whether the first pH
   variable's calculated-branch fields are still visible when you reselect it), or
2. Accept it as an already-flagged, unverified risk (D2 in the plan) and proceed — Step 5 changes
   *when* the editor subtree rebuilds (only on add/select, same as today) so it does not change this
   behavior either way; it was already exposed on every `render_content` fire before this refactor.

This session proceeds under option 2 (documented, unverified, unchanged by the refactor) since Step 5
does not alter which interactions trigger an editor rebuild — only *which unrelated* interactions
(reorder, deleting a non-active variable) stop triggering one.

## Step 5 — splitting `render_content` into `render_rail` / `render_editor`

- `step5_sections_nav_people_proof.py` — pure-Python (no server) proof that `view.sections_nav(data,
  active_id, [])` is byte-identical to passing the real people list, for pH and TALK (both have
  `personSelect` fields). Justifies `render_rail` never taking a `people-store` State. Re-run:
  `python .baseline/step5_sections_nav_people_proof.py`.
- `step5_reconstruction_diff.py` — the core correctness proof for Step 5. For each of the 10 states in
  `render_*.json`, POSTs to the new `variables-rail.children` and `variables-editor.children` +
  `variables-workspace.className` outputs, splices the OLD baseline tree and the NEW composed tree with
  the same 3 `id`s, and recursively diffs them — any difference beyond the 3 intentional `id` additions
  fails loudly. Requires a live server on :8050. All 10 states passed with zero unexpected diffs.
- `step5_capture_sections.py` — re-capture of `section-content.children` for all six tabs into
  `section_<id>_step5.json` (kept alongside the original `section_<id>.json` rather than overwriting, so
  the two can be diffed). Only `variables` differs from the original — expected, since `layout()` now
  returns the populated skeleton (with empty `variables-rail`/`variables-editor`) instead of an empty
  `<div id="variables-content">` waiting for the old callback. The other 5 tabs are byte-identical.
- `deps_step5.json` — `/_dash-dependencies` after Step 5. Diff vs. `deps_after.json`: `variables-content
  .children` (30→ removed) is gone; `variables-rail.children` and `variables-editor.children` +
  `variables-workspace.className` are new. All other 29 callbacks byte-identical.
- `step5_server.log` — stdout/stderr of the Step-5 `python app.py` run (no traceback).
- `step3_array_edit_live_test.py` / `step4_toggle_visibility_live_test.py` were each updated in-place
  (their one `render_body` POST that used to hit the removed `variables-content.children` output now
  hits `variables-editor.children` + `variables-workspace.className` instead) so they keep passing under
  the Step-5 API — this is the *only* content change made to either script; their assertions/behavior
  are otherwise untouched. Both still pass in full post-Step-5.

## Step 6 — pattern-id literals -> `shared/ids.py` factories, + store-ownership comments

Pure mechanical substitution: every hardcoded `{"type": "var-cond"/"var-branch"/"var-array-rows"/
"var-array-add"/"var-array-remove", ...}` literal in `array_edit`'s and `toggle_visibility`'s
`@app.callback(...)` decorators (only — `mutate`'s `variable-card`/`variable-remove` ids are a
different, unnamespaced id family with their own concrete-value factories and were correctly left
alone) was replaced with the matching `ids.cond_id`/`ids.branch_id`/`ids.array_rows_id`/
`ids.array_add_id`/`ids.array_remove_id` call from `shared/ids.py`. Zero behavior change — the
factories are verified to build byte-identical dicts (same `type`/`key`/`path`/`row` keys and values,
same `ALL`/`MATCH` placeholders) to the literals they replaced. Also comment-only: `state.py` now
documents, next to each of `STORE_VARIABLES` / `STORE_ACTIVE_VARIABLE` / `STORE_VARIABLES_REORDER` /
`STORE_PEOPLE`, exactly which callback in `sections/variables/variables.py` writes vs. reads it (per
§1.3 of the plan, re-verified against the live code before writing); `variables.py`'s module docstring
now points at those `state.py` comments instead of duplicating them.

- No new script needed — this step can't change rendered DOM (it only changes how id **dicts** are
  constructed on the Python side, not their contents), so the existing Step 5 proofs were re-run as
  the verification:
  - `deps_step6.json` — `/_dash-dependencies` captured after this step. Diff vs. `deps_step5.json`:
    **zero differences** (31 callbacks in both, dict-equal) — proves the factory calls produce
    identical registered signatures to the literals.
  - `step3_array_edit_live_test.py` — re-run, all cases pass (`array_edit` exercised for pH/TALK/
    CO2-discrete/citation/extensions, plus the fallback-no-active-variable case).
  - `step4_toggle_visibility_live_test.py` — re-run, `ALL OK` (every TALK/pH branch-toggle case,
    including the two fallback cases).
  - `step5_reconstruction_diff.py` — re-run against all 10 `render_*.json` states, `ALL 10 STATES
    MATCH` — confirms `render_rail`/`render_editor` output is still byte-identical to the pre-Step-5
    monolithic `render_content` baseline.
  - `step5_capture_sections.py` — re-run after backing up the existing `section_*_step5.json` files;
    5 of 6 tabs (`investigators`, `citation`, `variables`, `extensions`, `overview`) came back
    byte-identical. `import` differed only in the attribute order of the Autofill dropzone's "Choose
    files" button (`data-single`/`data-read-text`/`data-accept`, built from a `**{...}` dict literal in
    `sections/upload/upload.py:82`) — confirmed **not** a Step 6 regression: re-posting the same
    request twice against one running server returns identical output both times, so the ordering is a
    per-process artifact (unrelated to this step, and in a file this step never touches), not something
    this diff introduced.
  - `capture.py` (the pre-Step-5 monolith capture script) still 400s on its first request, exactly as
    it has since Step 5 removed the `variables-content.children` output it targets — expected, not a
    regression, and it raises before writing any file so no baseline JSON was touched by the attempt.
  - `python -m ruff check --select F .` — only the pre-existing, already-flagged `F841` in
    `step3_array_edit_live_test.py` (unused `remove_id_all`, a scratch script, not application code).
  - Dev server started clean (`python app.py`, `GET /` -> 200, no callback-registration error in
    `step6_server.log`), stopped cleanly afterward via `Stop-Process` on both the dash reloader's
    parent and child `python.exe` PIDs.
- `deps_step6.json`, `step6_server.log` — this step's outputs, alongside the Step 5 files above.
