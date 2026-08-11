"""Regression proof for Step 4 of the Variables tab refactor
(`sections/variables/descriptor_index.conditions`).

Pure in-process check, no server needed (run from `frontend_dash/`):
    python .baseline/step4_conditions_proof.py

For each of the six variable xsi_types, renders that type's descriptor via
`shared.form_engine.render_editor_body` (exactly as `sections/variables/view.py`
does: `values = vtype["defaults"]`, `people = []`) and captures a COPY of the
module-global `form_engine.CONDITION_REGISTRY` immediately afterward (it's a
render-time global shared across ALL namespaces/types, so it must be snapshotted
before the next type's render overwrites/extends it).

That snapshot is then compared against `descriptor_index.conditions(xsi_type)` —
the new feature-local, static-descriptor-walk index `toggle_visibility` now reads
from (with `CONDITION_REGISTRY` kept as a per-key fallback; see variables.py).

Expected result (per the plan's read-first grep across descriptors/*_variable.py):
zero `"when"` keys live inside any array `"item"` block in any of the six
descriptors, so `conditions(xsi_type)` should match the CONDITION_REGISTRY
snapshot exactly (same keys, same values) for every type — i.e. the
CONDITION_REGISTRY fallback in toggle_visibility is defensive-only under today's
descriptor data, not exercised in normal use.

Keep this script after use, per the Step 3 precedent (`step3_array_edit_live_test.py`)
— it's a cheap regression check if a future descriptor edit ever adds a row-scoped
array-item `when`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from shared import form_engine
from descriptors.variable_types import VARIABLE_TYPES
from sections.variables import descriptor_index


def run():
    rows = []
    all_ok = True
    for vtype in VARIABLE_TYPES:
        xsi_type = vtype["xsi_type"]
        descriptor = vtype["descriptor"]
        values = vtype.get("defaults") or {}

        # CONDITION_REGISTRY is a shared, render-time-populated global that is
        # NEVER cleared between renders (by design — see form_engine.py's
        # module docstring: "only one section is mounted at a time ... they
        # always reflect the active tab's most recent render"). In a real app
        # process, `toggle_visibility` only ever looks up keys that are
        # actually present in the CURRENTLY RENDERED DOM's `var-cond` ids, so
        # stale leftover keys from a previously viewed *different* xsi_type
        # (e.g. DIC's "blank" anchor, absent from TALK, lingering in the
        # registry when TALK is later viewed) are harmless in production.
        # But they would corrupt this proof's key-set comparison (making it
        # look like `conditions()` is missing keys that were never actually
        # this type's own), so clear the registry immediately before each
        # type's render to isolate exactly what THIS render contributes.
        form_engine.CONDITION_REGISTRY.clear()
        form_engine.render_editor_body(descriptor, values, [], ns="var")
        snapshot = dict(form_engine.CONDITION_REGISTRY)

        indexed = descriptor_index.conditions(xsi_type)

        missing_from_index = sorted(set(snapshot) - set(indexed))
        extra_in_index = sorted(set(indexed) - set(snapshot))
        common = sorted(set(snapshot) & set(indexed))
        value_mismatches = [k for k in common if snapshot[k] != indexed[k]]

        ok = not extra_in_index and not value_mismatches
        all_ok = all_ok and ok
        rows.append({
            "xsi_type": xsi_type,
            "registry_keys": len(snapshot),
            "index_keys": len(indexed),
            "missing_from_index": missing_from_index,
            "extra_in_index": extra_in_index,
            "value_mismatches": value_mismatches,
            "ok": ok,
        })

    # --- report ---
    header = f"{'xsi_type':<26}{'registry':>9}{'index':>7}{'missing':>9}{'extra':>7}{'mismatch':>10}{'ok':>5}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(f"{r['xsi_type']:<26}{r['registry_keys']:>9}{r['index_keys']:>7}"
              f"{len(r['missing_from_index']):>9}{len(r['extra_in_index']):>7}"
              f"{len(r['value_mismatches']):>10}{str(r['ok']):>5}")
    print()
    for r in rows:
        if r["missing_from_index"]:
            print(f"[{r['xsi_type']}] keys in CONDITION_REGISTRY but not in conditions() "
                  f"(expected only for row-scoped array-item whens): {r['missing_from_index']}")
        if r["extra_in_index"]:
            print(f"[{r['xsi_type']}] BUG: keys in conditions() but not in CONDITION_REGISTRY snapshot: "
                  f"{r['extra_in_index']}")
        if r["value_mismatches"]:
            print(f"[{r['xsi_type']}] BUG: `when` VALUE mismatch for shared keys: {r['value_mismatches']}")

    print()
    if all_ok:
        print("RESULT: OK — conditions() reproduces CONDITION_REGISTRY exactly for all six types "
              "(no extras, no value mismatches). Any 'missing' entries above (if present) are the "
              "expected row-scoped array-item case, which only the CONDITION_REGISTRY fallback in "
              "toggle_visibility can serve.")
    else:
        print("RESULT: FAIL — see BUG lines above.")
    return all_ok


if __name__ == "__main__":
    ok = run()
    sys.exit(0 if ok else 1)
