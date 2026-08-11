"""Re-capture section-content.children for all six tabs + /_dash-dependencies,
mirroring how .baseline/section_*.json and deps_before.json were produced.
Read-only against the running dev server.
"""
import json
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"
DEPS_URL = "http://127.0.0.1:8050/_dash-dependencies"

SECTIONS = ["import", "investigators", "citation", "variables", "extensions", "overview"]


def post(body):
    req = urllib.request.Request(
        BASE, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status, resp.read().decode("utf-8")


def capture_section(section_id):
    body = {
        "output": "section-content.children",
        "outputs": {"id": "section-content", "property": "children"},
        "inputs": [
            {"id": "active-section-store", "property": "data", "value": section_id},
        ],
        "changedPropIds": ["active-section-store.data"],
    }
    status, text = post(body)
    path = f".baseline/section_{section_id}.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(section_id, status, len(text), "chars ->", path)


for s in SECTIONS:
    capture_section(s)

with urllib.request.urlopen(DEPS_URL, timeout=10) as resp:
    deps_text = resp.read().decode("utf-8")
with open(".baseline/deps_after.json", "w", encoding="utf-8") as f:
    f.write(deps_text)
print("deps", len(deps_text), "chars -> .baseline/deps_after.json")

print("done")
