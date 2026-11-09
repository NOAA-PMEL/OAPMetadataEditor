"""Dash declarations for the dataset's live stores.

The one Dash-aware layer over `shared/dataset_state.LIVE_STORE_BINDINGS`: the
coordinated import callbacks (sections/upload/upload.py) and the atomic dataset
switch (app.py) build their live-store `State` and `Output` blocks from here, so
the store list, the snapshot key order and the callbacks' argument order are all
one declaration.

Both helpers return a plain list in `LIVE_STORE_BINDINGS` order, which is the
same order `dataset_state.snapshot_from_live` consumes and
`dataset_state.snapshot_to_outputs` returns. Splice them with `*` into a
decorator; everything before and after the spliced block stays a
callback-specific declaration.

Nothing is cached: each call constructs fresh Dash dependency objects, because a
`State`/`Output` belongs to the one callback it is declared on. This module
registers no callbacks and holds no state; `dataset_state.py` stays Dash-free and
does not import this module.
"""

from dash import Input, Output, State

from frontend_dash.shared.dataset_state import LIVE_STORE_BINDINGS


def live_inputs(keys=None):
    """The live dataset stores as `Input`, in `LIVE_STORE_BINDINGS` order.

    `keys` limits them to those snapshot keys (still in binding order), for a
    callback that only needs part of the dataset; the values then arrive in that
    order and pair with `[key for key in SNAPSHOT_KEYS if key in keys]`.
    """
    return [
        Input(store_id, "data")
        for key, store_id in LIVE_STORE_BINDINGS
        if keys is None or key in keys
    ]


def live_states():
    """Every live dataset store as `State`, in `LIVE_STORE_BINDINGS` order.

    Read by the callbacks that must snapshot the OUTGOING dataset before it is
    replaced; `dataset_state.snapshot_from_live` consumes the collected values
    positionally in this same order.
    """
    return [State(store_id, "data") for _key, store_id in LIVE_STORE_BINDINGS]


def live_outputs():
    """Every live dataset store as `Output`, in `LIVE_STORE_BINDINGS` order.

    `allow_duplicate=True` on all of them: each store is also written by its own
    section's Save/Discard/Clear callbacks, so these coordinated writers are
    never that store's only writer.
    """
    return [
        Output(store_id, "data", allow_duplicate=True) for _key, store_id in LIVE_STORE_BINDINGS
    ]
