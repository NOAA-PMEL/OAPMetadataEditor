"""Throwaway proof script for Step 3: for each of the six xsi_types, render
the descriptor through render_editor_body (populates ARRAY_ITEMS as a side
effect) and assert descriptor_index.array_item(xsi_type, path) == that value
for every array path found. Run from frontend_dash/.
"""
import sys
sys.path.insert(0, ".")

from descriptors.variable_types import VARIABLE_TYPES
from shared import form_engine
from sections.variables import descriptor_index

ok = True
report = {}

for vt in VARIABLE_TYPES:
    xsi = vt["xsi_type"]
    descriptor = vt["descriptor"]

    # Clear the global so paths from a previous type can't leak into this check.
    form_engine.ARRAY_ITEMS.clear()
    form_engine.CONDITION_REGISTRY.clear()
    form_engine.render_editor_body(descriptor, {}, [], ns="var")
    rendered = dict(form_engine.ARRAY_ITEMS)

    paths = list(rendered.keys())
    report[xsi] = paths

    for path in paths:
        expected = rendered[path]
        actual = descriptor_index.array_item(xsi, path)
        if actual != expected:
            ok = False
            print(f"MISMATCH type={xsi} path={path!r}\n  expected={expected}\n  actual={actual}")

    # Also confirm no extras/missing vs a full statically-built index.
    static_index = descriptor_index._build_index(xsi)
    if set(static_index.keys()) != set(rendered.keys()):
        ok = False
        print(f"KEYSET MISMATCH type={xsi}\n  rendered={sorted(rendered.keys())}\n  static={sorted(static_index.keys())}")

print("\n--- array paths per type ---")
for xsi, paths in report.items():
    print(f"{xsi}: {paths}")

print("\nRESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
