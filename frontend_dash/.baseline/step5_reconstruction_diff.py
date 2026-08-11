"""Step 5 reconstruction diff.

The OLD baseline (`.baseline/render_*.json`) captured a single
`variables-content.children` payload per state. The NEW code (Step 5) splits
that same content across two callbacks/Outputs: `variables-rail.children` and
`variables-editor.children` + `variables-workspace.className`.

For each of the 10 captured states, this script:
  1. POSTs the same store values to `render_rail`'s new signature.
  2. POSTs the same store values to `render_editor`'s new signature.
  3. Reconstructs what the OLD single-callback output would look like by
     taking the OLD baseline JSON and splicing in the NEW rail/editor
     payloads plus exactly three added `id` props, at exactly the three
     known locations:
       - the `.left-rail` node gets id: "variables-rail"
       - the `.editor-scroll` node gets id: "variables-editor"
       - the workspace node (className "workspace-split variables-workspace...")
         gets id: "variables-workspace"
  4. Diffs the reconstructed tree against a tree built the same way but with
     the OLD baseline's own rail/editor content (i.e. proves the OLD content,
     with only those 3 ids added, is byte-identical to what the NEW split
     callbacks actually produced for that state) -- any other difference
     (extra/missing node, different className, text, or other prop) fails
     loudly.

Pure stdlib + urllib; run against a live `python app.py` dev server on :8050.
"""
import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"

STATES = [
    ("empty", {"variables": [], "next_seq": 1}, None, None),
    ("type_std_observed_variable",
     {"variables": [{"instance_id": "v1", "xsi_type": "std_observed_variable"}], "next_seq": 2}, "v1", None),
    ("type_DIC", {"variables": [{"instance_id": "v1", "xsi_type": "DIC"}], "next_seq": 2}, "v1", None),
    ("type_TALK", {"variables": [{"instance_id": "v1", "xsi_type": "TALK"}], "next_seq": 2}, "v1", None),
    ("type_pH", {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2}, "v1", None),
    ("type_co2_discrete_variable",
     {"variables": [{"instance_id": "v1", "xsi_type": "co2_discrete_variable"}], "next_seq": 2}, "v1", None),
    ("type_co2_continuous_variable",
     {"variables": [{"instance_id": "v1", "xsi_type": "co2_continuous_variable"}], "next_seq": 2}, "v1", None),
    ("dup_ph_active_v1",
     {"variables": [{"instance_id": "v1", "xsi_type": "pH"}, {"instance_id": "v2", "xsi_type": "pH"}],
      "next_seq": 3}, "v1", None),
    ("dup_ph_active_v2",
     {"variables": [{"instance_id": "v1", "xsi_type": "pH"}, {"instance_id": "v2", "xsi_type": "pH"}],
      "next_seq": 3}, "v2", None),
    ("people_populated_ph",
     {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2}, "v1",
     {"people": [{"object_id": "ID001", "full_name": "Ada Lovelace", "affiliations": []},
                 {"object_id": "ID002", "full_name": "Grace Hopper", "affiliations": []}],
      "next_seq": 3}),
    ("mixed_none_active",
     {"variables": [{"instance_id": "v1", "xsi_type": "std_observed_variable"},
                     {"instance_id": "v2", "xsi_type": "DIC"},
                     {"instance_id": "v3", "xsi_type": "TALK"}], "next_seq": 4}, None, None),
]


def post(body):
    req = urllib.request.Request(
        BASE, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))


def call_render_rail(variables_data, active_id):
    body = {
        "output": "variables-rail.children",
        "outputs": {"id": "variables-rail", "property": "children"},
        "inputs": [
            {"id": "variables-store", "property": "data", "value": variables_data},
            {"id": "active-variable-store", "property": "data", "value": active_id},
        ],
        "state": [],
        "changedPropIds": ["variables-store.data"],
    }
    status, resp = post(body)
    assert status == 200, f"render_rail POST failed: {status} {resp}"
    return resp["response"]["variables-rail"]["children"]


def call_render_editor(active_id, variables_data, people_data):
    body = {
        "output": "..variables-editor.children...variables-workspace.className..",
        "outputs": [
            {"id": "variables-editor", "property": "children"},
            {"id": "variables-workspace", "property": "className"},
        ],
        "inputs": [
            {"id": "active-variable-store", "property": "data", "value": active_id},
        ],
        "state": [
            {"id": "variables-store", "property": "data", "value": variables_data},
            {"id": "people-store", "property": "data", "value": people_data or {"people": [], "next_seq": 1}},
        ],
        "changedPropIds": ["active-variable-store.data"],
    }
    status, resp = post(body)
    assert status == 200, f"render_editor POST failed: {status} {resp}"
    editor_children = resp["response"]["variables-editor"]["children"]
    workspace_class = resp["response"]["variables-workspace"]["className"]
    return editor_children, workspace_class


def load_old(name):
    with open(f".baseline/render_{name}.json", encoding="utf-8") as f:
        return json.load(f)["response"]["variables-content"]["children"]


def diff(path, old, new, diffs):
    """Recursively diff two JSON-serializable trees, both of which already
    have the 3 expected `id` props spliced in identically (see
    `build_old_with_ids` / `reconstruct_new` below) — so a plain structural
    equality walk here is exactly the right check: ANY difference at this
    point (extra/missing node, different className, text, or other prop) is
    a real regression, not an expected id addition."""
    if isinstance(old, dict) and isinstance(new, dict):
        old_keys = set(old.keys())
        new_keys = set(new.keys())
        if old_keys != new_keys:
            diffs.append(f"{path}: key sets differ old-only={old_keys-new_keys} new-only={new_keys-old_keys}")
        for k in old_keys & new_keys:
            diff(f"{path}.{k}", old[k], new[k], diffs)
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            diffs.append(f"{path}: list length differs old={len(old)} new={len(new)}")
        else:
            for i, (o, n) in enumerate(zip(old, new)):
                diff(f"{path}[{i}]", o, n, diffs)
    else:
        if old != new:
            diffs.append(f"{path}: value differs old={old!r} new={new!r}")


def reconstruct_new(old_content, rail_children, editor_children, workspace_class):
    """Build the tree the NEW code produces (rail + editor composed the same
    way layout()/callbacks assemble them), reusing the OLD tree's untouched
    parts (section_header) verbatim so the diff isolates exactly the 3
    workspace/rail/editor nodes."""
    import copy
    new_content = copy.deepcopy(old_content)
    workspace_node = new_content["props"]["children"][1]
    assert workspace_node["type"] == "Div"
    workspace_node["props"]["id"] = "variables-workspace"
    workspace_node["props"]["className"] = workspace_class

    rail_node = workspace_node["props"]["children"][0]
    assert rail_node["props"].get("className") == "left-rail", rail_node["props"].get("className")
    rail_node["props"]["id"] = "variables-rail"
    rail_node["props"]["children"] = rail_children

    editor_pane_node = workspace_node["props"]["children"][1]
    assert editor_pane_node["props"].get("className") == "editor-pane"
    editor_scroll_node = editor_pane_node["props"]["children"]
    assert editor_scroll_node["props"].get("className") == "editor-scroll"
    editor_scroll_node["props"]["id"] = "variables-editor"
    editor_scroll_node["props"]["children"] = editor_children

    return new_content


def build_old_with_ids(old_content):
    """The OLD tree, with exactly the 3 expected ids spliced in (no content
    change) -- the ground truth to diff the reconstructed NEW tree against."""
    import copy
    ref = copy.deepcopy(old_content)
    workspace_node = ref["props"]["children"][1]
    workspace_node["props"]["id"] = "variables-workspace"
    rail_node = workspace_node["props"]["children"][0]
    rail_node["props"]["id"] = "variables-rail"
    editor_pane_node = workspace_node["props"]["children"][1]
    editor_scroll_node = editor_pane_node["props"]["children"]
    editor_scroll_node["props"]["id"] = "variables-editor"
    return ref


all_ok = True
for name, variables_data, active_id, people_data in STATES:
    old_content = load_old(name)
    rail_children = call_render_rail(variables_data, active_id)
    editor_children, workspace_class = call_render_editor(active_id, variables_data, people_data)

    new_content = reconstruct_new(old_content, rail_children, editor_children, workspace_class)
    old_with_ids = build_old_with_ids(old_content)

    diffs = []
    diff("root", old_with_ids, new_content, diffs)
    ok = len(diffs) == 0
    all_ok = all_ok and ok
    print(f"{name}: {'OK' if ok else 'MISMATCH'}" + (f" ({len(diffs)} diffs)" if diffs else ""))
    for d in diffs[:20]:
        print(f"    {d}")

print()
print("ALL 10 STATES MATCH (ids-only diff)" if all_ok else "MISMATCH FOUND -- see above")
sys.exit(0 if all_ok else 1)
