"""Live exercise of the Variables tab's `array_edit` callback (post Step-3
changes) via /_dash-update-component, mirroring Dash's actual pattern-matching
wire protocol (dash._utils.stringify_id / inputs_to_dict / inputs_to_vals):
- MATCH-wildcard positions send ONE dict entry with the concrete id.
- ALL-wildcard positions send a LIST of dict entries (empty list if zero
  matches currently rendered), never a bare dict.
Also exercises citation.py's and extensions.py's own array_edit callbacks
(unchanged _build_array_row-based path) as a regression check per the plan's
verification step 8.
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"


def stringify_id(id_):
    parts = [f"{json.dumps(k)}:{json.dumps(id_[k])}" for k in sorted(id_)]
    return "{" + ",".join(parts) + "}"


def post(body):
    req = urllib.request.Request(
        BASE, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


def array_add_request(ns, path, xsi_type=None, active_id="v1", variables=None, people=None):
    """Build a realistic array_edit-style request for namespace `ns`
    ("var" | "citation" | "special"), adding a row to the array at `path`,
    with zero existing rows and zero existing remove buttons."""
    add_id = {"type": f"{ns}-array-add", "path": path}
    rows_id = {"type": f"{ns}-array-rows", "path": path}
    remove_id_all = {"type": f"{ns}-array-remove", "path": path, "row": "ALL"}  # unused directly; ALL group sent as []

    output_abstract = f'{{"path":["MATCH"],"type":"{ns}-array-rows"}}.children'

    state = [
        {"id": rows_id, "property": "children", "value": []},
        {"id": rows_id, "property": "id", "value": rows_id},
        [],  # {ns}-array-remove ALL ids -> zero matches
    ]
    if ns == "var":
        # Only the Variables tab's array_edit takes a people-store State (and,
        # post-Step-3, active-variable-store + variables-store). citation.py
        # and extensions.py's array_edit callbacks take neither people nor
        # variable state — see their signatures in sections/citation/citation.py
        # and sections/extensions/extensions.py.
        state.append({"id": "people-store", "property": "data", "value": people or {"people": [], "next_seq": 1}})
        state.append({"id": "active-variable-store", "property": "data", "value": active_id})
        state.append({"id": "variables-store", "property": "data", "value": variables})

    body = {
        "output": output_abstract,
        "outputs": {"id": rows_id, "property": "children"},
        "inputs": [
            {"id": add_id, "property": "n_clicks", "value": 1},
            [],  # {ns}-array-remove ALL n_clicks -> zero matches
        ],
        "state": state,
        "changedPropIds": [stringify_id(add_id) + ".n_clicks"],
    }
    return body


def run(label, ns, path, **kw):
    body = array_add_request(ns, path, **kw)
    status, text = post(body)
    ok = status == 200 and '"error"' not in text[:50].lower() and "Traceback" not in text
    print(f"{label}: status={status} ok={ok} len={len(text)}")
    if not ok:
        print("  BODY:", text[:2000])
    path_out = f".baseline/array_edit_{label}.json"
    with open(path_out, "w", encoding="utf-8") as f:
        f.write(text)
    return status, text


# --- Variables tab: pH, deeply-nested array (pH-only, not shared w/ other types) ---
ph_vars = {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2}
run("var_pH_pH_standards", "var", "analysis.analyzing_instrument.calibration.pH_standards",
    active_id="v1", variables=ph_vars)

# --- Variables tab: co2_discrete_variable, deeply-nested array under a named group ---
co2d_vars = {"variables": [{"instance_id": "v1", "xsi_type": "co2_discrete_variable"}], "next_seq": 2}
run("var_co2discrete_gases", "var", "analysis.gas_detector.calibration.standard_gases.gases",
    active_id="v1", variables=co2d_vars)

# --- Fallback path: no active variable resolved (active_id not in variables list) ---
# Still must succeed (falls back to _build_array_row / ARRAY_ITEMS) rather than error.
# NOTE: this only behaves correctly if ARRAY_ITEMS still holds this path from a
# prior render in this server process (matches pre-Step-3 semantics exactly) --
# render a pH variable first to populate it. Post-Step-5, `variables-content.children`
# is no longer a real Output (render_content was split into render_rail/render_editor);
# the descriptor form -- the thing that actually populates ARRAY_ITEMS as a side
# effect of calling render_editor_body -- now lives behind `variables-editor.children`
# (render_editor), so hit that endpoint instead.
render_body = {
    "output": "..variables-editor.children...variables-workspace.className..",
    "outputs": [
        {"id": "variables-editor", "property": "children"},
        {"id": "variables-workspace", "property": "className"},
    ],
    "inputs": [
        {"id": "active-variable-store", "property": "data", "value": "v1"},
    ],
    "state": [
        {"id": "variables-store", "property": "data", "value": ph_vars},
        {"id": "people-store", "property": "data", "value": {"people": [], "next_seq": 1}},
    ],
    "changedPropIds": ["active-variable-store.data"],
}
post(render_body)  # populate ARRAY_ITEMS as today's code does
run("var_fallback_missing_active", "var", "analysis.analyzing_instrument.calibration.pH_standards",
    active_id="v_does_not_exist", variables={"variables": [], "next_seq": 1})

# --- citation.py's own array_edit (ns="citation") — unchanged-behaviour check ---
# citation-content is only filled by a STORE_CITATION-reactive callback (not by
# layout() and not by the section-content wrapper, which the README notes stays
# tiny for this tab) so ARRAY_ITEMS won't have citation-* paths until we hit that
# callback directly with a real citation-store value.
citation_render_body = {
    "output": "citation-content.children",
    "outputs": {"id": "citation-content", "property": "children"},
    "inputs": [{"id": "citation-store", "property": "data", "value": {}}],
    "changedPropIds": ["citation-store.data"],
}
status, text = post(citation_render_body)
print("citation-content render:", status, len(text))
run("citation_expocodes", "citation", "expocodes")

# --- extensions.py's own array_edit (ns="special") — unchanged-behaviour check ---
# extensions.layout() renders the full form directly (no store dependency), and
# our earlier capture_sections.py run already hit section-content for
# "extensions" in this same process, which populates ARRAY_ITEMS for special-*
# paths as a side effect. Re-render explicitly here anyway so this script is
# self-contained / order-independent.
section_extensions_body = {
    "output": "section-content.children",
    "outputs": {"id": "section-content", "property": "children"},
    "inputs": [{"id": "active-section-store", "property": "data", "value": "extensions"}],
    "changedPropIds": ["active-section-store.data"],
}
status, text = post(section_extensions_body)
print("extensions section render:", status, len(text))
run("special_permits", "special", "permits")

print("\nDone. See .baseline/array_edit_*.json for raw responses.")
