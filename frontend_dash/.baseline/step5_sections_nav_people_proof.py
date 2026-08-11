"""Step 5 proof: does `view.sections_nav(data, active_id, people)`'s output
depend on `people` at all?

The plan's design for `render_rail` passes `people=[]` unconditionally (never
threading the real people-store through), on the theory that `sections_nav`
only uses `people` to build the `cards` half of `render_editor_body`'s
`(cards, steps)` return, which it discards -- returning only `steps`. This
script renders `sections_nav` with an empty list vs. a 2-person list, for two
types with personSelect fields (pH and TA both have measurement_researcher /
qc_researcher pickers), and asserts the two results are byte-identical (via
Dash's own JSON serializer, so any hidden difference not visible via `==` on
the component tree would still show up).

Pure Python, no server needed -- run with `python .baseline/step5_sections_nav_people_proof.py`
from the frontend_dash/ directory.
"""
import sys
import json

sys.path.insert(0, ".")

from sections.variables import view

REAL_PEOPLE = [
    {"object_id": "ID001", "full_name": "Ada Lovelace", "affiliations": []},
    {"object_id": "ID002", "full_name": "Grace Hopper", "affiliations": []},
]

CASES = [
    ("pH", {"variables": [{"instance_id": "v1", "xsi_type": "pH"}], "next_seq": 2}, "v1"),
    ("TALK", {"variables": [{"instance_id": "v1", "xsi_type": "TALK"}], "next_seq": 2}, "v1"),
]

def to_json(component):
    # Mirrors how Dash serializes component trees for _dash-update-component
    # responses (component_to_dict via the `to_plotly_json` protocol).
    return json.dumps(component, default=lambda o: o.to_plotly_json(), sort_keys=True)


all_ok = True
for xsi_type, data, active_id in CASES:
    nav_empty = view.sections_nav(data, active_id, [])
    nav_real = view.sections_nav(data, active_id, REAL_PEOPLE)
    j_empty = to_json(nav_empty)
    j_real = to_json(nav_real)
    same = j_empty == j_real
    all_ok = all_ok and same
    print(f"{xsi_type}: people=[] vs people=REAL sections_nav identical? {same}  "
          f"(len_empty={len(j_empty)}, len_real={len(j_real)})")
    if not same:
        # Print a short diff hint.
        for i, (a, b) in enumerate(zip(j_empty, j_real)):
            if a != b:
                print(f"  first diff at char {i}: ...{j_empty[max(0,i-40):i+40]}...")
                print(f"                      vs: ...{j_real[max(0,i-40):i+40]}...")
                break

print("ALL EQUAL" if all_ok else "MISMATCH FOUND")
sys.exit(0 if all_ok else 1)
