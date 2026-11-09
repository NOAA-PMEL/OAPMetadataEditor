"""The dataset-boundary capture decision, as one pure function.

A requested dataset TRANSITION (the header Save, a dataset switch, opening a
saved dataset, or an import whose record has been parsed and accepted) is a
draft-capture boundary for whichever editable section is on screen. The pending
request's `kind` says which. Every editable section's
`capture_for_dataset_boundary` callback opens with the identical decision
prologue, so it is written once here.

Opening the Import modal is NOT a capture boundary any more: an import captures
the outgoing form only once its record has been staged and accepted by app.py's
coordinator, through this same request-specific path.

The decision only; the CAPTURE itself stays in each section, because each one
snapshots a different editor. Returns `(should_capture, ready_payload)`:

    (False, None)   skip: not this section, no capture tick, or no request in
                    its capture phase
    (True, {...})   capture for the transition; echo this acknowledgement back

The acknowledgement names the pending request's own `token` and `outgoing_id`
plus the section that captured, which is how app.py's coordinator verifies that
THIS request's outgoing editor, on THIS tab, is safe to replace or to save. A
caller must return it even when nothing was mounted to capture, or a pending
transition waits for the watchdog; `acknowledgement()` below adds whether the
capture really happened.

No `dash` import (the caller maps a `None` payload onto `no_update` itself), no
section module, no dataset finalizer, no module-level mutable state.
"""

CAPTURING = "capturing"


def capture_boundary_decision(
    *,
    switching,
    pending,
    active_section,
    section,
):
    """Return whether to capture and the acknowledgement to echo."""
    if active_section != section or not switching:
        return False, None
    if not isinstance(pending, dict) or pending.get("phase") != CAPTURING:
        return False, None
    return True, {
        "token": pending.get("token"),
        "outgoing_id": pending.get("outgoing_id"),
        "target": pending.get("target"),
        "section": section,
    }


def acknowledgement(ready_payload, captured=True):
    """`ready_payload` plus a `captured` flag, or None when there is no payload.

    `captured` is False when an editor that SHOULD have been mounted could not be
    read back. The acknowledgement is still sent, because a transition must be
    answered, but the coordinator settles it with an error instead of saving or
    switching on stale drafts. A legitimately empty editor (nobody selected,
    nothing built) is `captured=True`.
    """
    if ready_payload is None:
        return None
    return {**ready_payload, "captured": bool(captured)}
