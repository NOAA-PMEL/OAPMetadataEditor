"""Live exercise of the Variables tab's `toggle_visibility` callback (post
Step-4 changes) via /_dash-update-component, mirroring Dash's actual
pattern-matching wire protocol the same way `step3_array_edit_live_test.py`
does for `array_edit`.

Covers, per the Step 4 verification checklist:
1. Two types with `when` conditions on BOTH branch values of `reporting_method`
   (TALK, pH — confirmed via descriptor_index.conditions(): every "when" in
   every one of the six descriptors gates on `reporting_method` == "measured"
   or "calculated"; none gate on `measured.sampling.type`, which has zero
   `when` references anywhere in descriptors/*_variable.py — see report).
   For each, both values of `reporting_method` are exercised, spot-checking a
   mix of card-anchor keys and their `step-<anchor>` counterparts (the only
   two condition-key SHAPES that exist in today's descriptors — no leaf-path
   or nested-group-path `when`s exist in any of the six types).
2. The FALLBACK path: active_id=None / a stale id not in variables_data,
   proving CONDITION_REGISTRY still serves correct styles when the static
   index can't resolve an xsi_type.
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"

BRANCH_ID = {"type": "var-branch", "path": "reporting_method"}


def post(body):
    req = urllib.request.Request(
        BASE, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def cond_id(key):
    return {"type": "var-cond", "key": key}


def toggle_request(reporting_method_value, cond_keys, active_id="v1", variables=None):
    cond_ids = [cond_id(k) for k in cond_keys]
    return {
        "output": '{"key":["ALL"],"type":"var-cond"}.style',
        "outputs": {"id": {"key": ["ALL"], "type": "var-cond"}, "property": "style"},
        "inputs": [{"id": {"path": ["ALL"], "type": "var-branch"}, "property": "value",
                    "value": [reporting_method_value]}],
        "state": [
            {"id": {"path": ["ALL"], "type": "var-branch"}, "property": "id", "value": [BRANCH_ID]},
            {"id": {"key": ["ALL"], "type": "var-cond"}, "property": "id", "value": cond_ids},
            {"id": "active-variable-store", "property": "data", "value": active_id},
            {"id": "variables-store", "property": "data", "value": variables},
        ],
        "changedPropIds": ['{"path":["reporting_method"],"type":"var-branch"}.value'],
    }


def expected_style(when, value):
    # Mirror evaluate_condition for the single "eq" shape used everywhere here.
    if when is None:
        return {}
    if "eq" in when:
        path, expect = when["eq"]
        assert path == "reporting_method"
        visible = (value == expect)
        return {} if visible else {"display": "none"}
    raise AssertionError(f"unexpected when shape in test: {when}")


def run_case(label, xsi_type, cond_map, reporting_method_value, active_id="v1", variables=None):
    """cond_map: {key: when} — the keys+expected `when`s to check (a mix of
    card-anchor and step-<anchor> keys, per descriptor_index.conditions())."""
    keys = list(cond_map.keys())
    body = toggle_request(reporting_method_value, keys, active_id=active_id, variables=variables)
    status, resp = post(body)
    # Dash keys the response by its own abstract-id stringification (compact
    # JSON, sorted keys) — rather than reproduce that exactly, just take the
    # single key present (there's only ever one ALL-output group here).
    (only_key,) = resp["response"].keys()
    styles = resp["response"][only_key]["style"]

    ok = True
    details = []
    for key, style in zip(keys, styles):
        want = expected_style(cond_map[key], reporting_method_value)
        match = (style == want)
        ok = ok and match
        details.append((key, style, want, match))

    print(f"{label} [{xsi_type} reporting_method={reporting_method_value}]: status={status} all_match={ok}")
    for key, style, want, match in details:
        mark = "OK" if match else "MISMATCH"
        print(f"    {mark:9s} key={key!r:22s} got={style!r:22s} want={want!r}")
    return ok


all_ok = True

talk_vars = {"variables": [{"instance_id": "v1", "xsi_type": "TALK"}], "next_seq": 2}
ph_vars = {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2}

talk_conditions = {
    "measurement": {"eq": ["reporting_method", "measured"]},
    "step-measurement": {"eq": ["reporting_method", "measured"]},
    "titration": {"eq": ["reporting_method", "measured"]},
    "calculation": {"eq": ["reporting_method", "calculated"]},
}
ph_conditions = {
    "analysis": {"eq": ["reporting_method", "measured"]},
    "step-analysis": {"eq": ["reporting_method", "measured"]},
    "calculation": {"eq": ["reporting_method", "calculated"]},
    "step-calculation": {"eq": ["reporting_method", "calculated"]},
}

for rm_value in ("measured", "calculated"):
    all_ok &= run_case("TALK/measured-branch-active", "TALK", talk_conditions, rm_value,
                        active_id="v1", variables=talk_vars)

for rm_value in ("measured", "calculated"):
    all_ok &= run_case("pH/measured-branch-active", "pH", ph_conditions, rm_value,
                        active_id="v1", variables=ph_vars)

# --- Fallback path: active_id not resolvable (stale / removed variable) ---
# The static index can't resolve an xsi_type, so toggle_visibility must fall
# back to CONDITION_REGISTRY. For this to prove something (not just "returns
# {} because the fallback is also empty"), render pH first so CONDITION_REGISTRY
# actually holds pH's keys, matching the pre-existing fallback semantics
# documented in variables.py + descriptor_index.py. Post-Step-5,
# `variables-content.children` is no longer a real Output (render_content was
# split into render_rail/render_editor); the descriptor form -- the thing that
# actually populates CONDITION_REGISTRY as a side effect of calling
# render_editor_body -- now lives behind `variables-editor.children`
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
post(render_body)  # populates CONDITION_REGISTRY with pH's keys, as today's code does

for rm_value in ("measured", "calculated"):
    all_ok &= run_case("FALLBACK(active_id=None)", "pH-via-fallback", ph_conditions, rm_value,
                        active_id=None, variables={"variables": [], "next_seq": 1})

for rm_value in ("measured", "calculated"):
    all_ok &= run_case("FALLBACK(active_id=stale)", "pH-via-fallback", ph_conditions, rm_value,
                        active_id="v_does_not_exist", variables={"variables": [], "next_seq": 1})

print()
print("ALL OK" if all_ok else "SOME MISMATCHES — see above")
