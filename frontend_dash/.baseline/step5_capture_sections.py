"""Step 5: re-capture section-content.children for all six tabs into
`section_<id>_step5.json` (separate filenames from the pre-Step-5
`section_<id>.json` baseline, so the comparison script below can diff them
without clobbering the original baseline files)."""
import json
import urllib.request

BASE = "http://127.0.0.1:8050/_dash-update-component"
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
    path = f".baseline/section_{section_id}_step5.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(section_id, status, len(text), "chars ->", path)


for s in SECTIONS:
    capture_section(s)
print("done")
