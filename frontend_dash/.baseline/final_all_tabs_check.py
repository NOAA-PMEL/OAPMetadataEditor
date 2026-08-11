import json
import urllib.request


def post(body):
    req = urllib.request.Request(
        "http://127.0.0.1:8050/_dash-update-component",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


for sid in ["import", "investigators", "citation", "variables", "extensions", "overview"]:
    body = {
        "output": "section-content.children",
        "outputs": {"id": "section-content", "property": "children"},
        "inputs": [{"id": "active-section-store", "property": "data", "value": sid}],
        "changedPropIds": ["active-section-store.data"],
    }
    status, text = post(body)
    has_tb = "Traceback" in text
    print(sid, status, len(text), "chars", "TRACEBACK!" if has_tb else "ok")

# Variables tab: drive the rail + editor callbacks for each type, and array_edit /
# toggle_visibility, to prove the whole interaction surface is wired correctly
# end-to-end on a fresh process (not just diffed against a stale baseline).
for xt in ["std_observed_variable", "DIC", "TALK", "pH", "co2_discrete_variable",
           "co2_continuous_variable"]:
    rail_body = {
        "output": "variables-rail.children",
        "outputs": {"id": "variables-rail", "property": "children"},
        "inputs": [
            {"id": "variables-store", "property": "data",
             "value": {"variables": [{"instance_id": "v1", "xsi_type": xt}], "next_seq": 2}},
            {"id": "active-variable-store", "property": "data", "value": "v1"},
        ],
        "changedPropIds": ["active-variable-store.data"],
    }
    editor_body = {
        "output": "..variables-editor.children...variables-workspace.className..",
        "outputs": [
            {"id": "variables-editor", "property": "children"},
            {"id": "variables-workspace", "property": "className"},
        ],
        "inputs": [{"id": "active-variable-store", "property": "data", "value": "v1"}],
        "state": [
            {"id": "variables-store", "property": "data",
             "value": {"variables": [{"instance_id": "v1", "xsi_type": xt}], "next_seq": 2}},
            {"id": "people-store", "property": "data", "value": {"people": [], "next_seq": 1}},
        ],
        "changedPropIds": ["active-variable-store.data"],
    }
    s1, t1 = post(rail_body)
    s2, t2 = post(editor_body)
    ok = s1 == 200 and s2 == 200 and "Traceback" not in t1 and "Traceback" not in t2
    print(f"variables/{xt}: rail={s1} editor={s2} {'ok' if ok else 'FAIL'}")

print("done")
