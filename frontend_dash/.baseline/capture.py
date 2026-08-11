"""Regression baseline capture for the Variables tab refactor.

Hits /_dash-update-component for a matrix of states and writes each JSON
response to .baseline/. Read-only against the running dev server; makes no
edits to the app. Delete this whole .baseline/ dir when the refactor is done.
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"

XSI_TYPES = [
    "std_observed_variable",
    "DIC",
    "TALK",
    "pH",
    "co2_discrete_variable",
    "co2_continuous_variable",
]

SAMPLE_PEOPLE = {
    "people": [
        {"object_id": "ID001", "full_name": "Ada Lovelace", "affiliations": []},
        {"object_id": "ID002", "full_name": "Grace Hopper", "affiliations": []},
    ],
    "next_seq": 3,
}


def post(body):
    req = urllib.request.Request(
        BASE, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


def capture(name, variables_data, active_id, people_data=None):
    body = {
        "output": "variables-content.children",
        "outputs": {"id": "variables-content", "property": "children"},
        "inputs": [
            {"id": "variables-store", "property": "data", "value": variables_data},
            {"id": "active-variable-store", "property": "data", "value": active_id},
        ],
        "state": [
            {"id": "people-store", "property": "data", "value": people_data or {"people": [], "next_seq": 1}},
        ],
        "changedPropIds": ["active-variable-store.data"],
    }
    status, text = post(body)
    path = f".baseline/render_{name}.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(name, status, len(text), "chars ->", path)


# 1. Empty state
capture("empty", {"variables": [], "next_seq": 1}, None)

# 2. Each of the six xsi_types, one variable, active
for i, xt in enumerate(XSI_TYPES, start=1):
    data = {"variables": [{"instance_id": "v1", "xsi_type": xt}], "next_seq": 2}
    capture(f"type_{xt}", data, "v1")

# 3. Duplicate-type case (two pH variables) -> ordinal suffixes " #1"/" #2"
dup_data = {
    "variables": [
        {"instance_id": "v1", "xsi_type": "pH"},
        {"instance_id": "v2", "xsi_type": "pH"},
    ],
    "next_seq": 3,
}
capture("dup_ph_active_v1", dup_data, "v1")
capture("dup_ph_active_v2", dup_data, "v2")

# 4. Non-empty people (personSelect options) on a type that has researchers (pH)
capture("people_populated_ph", {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2},
        "v1", SAMPLE_PEOPLE)

# 5. Mixed list, nothing active (list pane + disabled nav only)
mixed_data = {
    "variables": [
        {"instance_id": "v1", "xsi_type": "std_observed_variable"},
        {"instance_id": "v2", "xsi_type": "DIC"},
        {"instance_id": "v3", "xsi_type": "TALK"},
    ],
    "next_seq": 4,
}
capture("mixed_none_active", mixed_data, None)

print("done")
