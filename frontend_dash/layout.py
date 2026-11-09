"""The app shell: navy header, section tab bar, and the content mount point.

The header carries the logo, title, the dataset selector (one option per dataset
in the registry), the "Import" and "Saved datasets" buttons that open the
root-mounted modals, and the account avatar. The tab bar below it holds the
section tabs plus the single shared green "Save" button, visible on every tab.
`app_layout()` also mounts every `dcc.Store` (from `state.stores()`), the import
modal and the notification sink. There is no completion UI anywhere.
"""

import dash_mantine_components as dmc
from dash import dcc, html

from frontend_dash.sections import conflict_recovery, saved_datasets
from frontend_dash.sections.upload import upload
from frontend_dash.shared import ids
from frontend_dash.shared.components import icon
from frontend_dash.state import DEFAULT_SECTION, SECTIONS, stores
from frontend_dash.theme import MANTINE_THEME

# Shown while the record has neither a committed Dataset Information title nor a
# successful manual-upload filename to fall back on (app.py's `dataset_label`).
DEFAULT_DATASET_LABEL = "Untitled dataset"


def dataset_control(options, active_id, disabled=False):
    """The header's dataset label + selector, as the CHILDREN of the labelled
    wrapper (`ids.HEADER_DATASET_CONTROL`).

    app.py re-renders the whole control rather than patching the selector's
    `value`, because that prop is the Input that REQUESTS a dataset switch: Dash
    rejects dependency cycles that span callbacks, so nothing downstream of it
    may write it back. Re-rendering is what settles the visible selection on the
    active dataset again after a completed or a rejected transition.

    `options` is a list of
    `{"value": <dataset_id>, "label": <shortened label>, "title": <full label>}`
    (built by `dataset_state.display_options`). The value is always the stable
    dataset id, never a title or filename; `label` is already shortened to one
    line in Python, because native/DMC option styling cannot be relied on to
    truncate it.

    The selector sits inside a KEYED wrapper whose key changes with the active
    dataset and its label. DMC's Select keeps its displayed text in internal
    state, so a `value` that changes in the same render as `data` (exactly what a
    successful import produces) can leave the closed control showing the previous
    dataset until it is opened. Changing the key remounts it, so the displayed
    value always follows STORE_ACTIVE_DATASET_ID with no second callback writing
    that prop. `display: contents` keeps the wrapper out of the header's layout.
    """
    active_label = next(
        (o.get("label") for o in options if o.get("value") == active_id), ""
    )
    return [
        html.Span("Dataset", className="app-header__dataset-label"),
        html.Div(
            key=f"{active_id}|{active_label}",
            style={"display": "contents"},
            children=dmc.Select(
                id=ids.HEADER_DATASET_SELECT,
                data=options,
                value=active_id,
                # Disabled for the duration of a switch, so a second transition
                # cannot start on top of one already running.
                disabled=disabled,
                allowDeselect=False,
                withCheckIcon=False,
                size="xs",
                className="app-header__dataset-select-root",
                # The native <select> this replaced is gone (an html.Select cannot
                # report its value to a callback), so its styling is reused verbatim
                # on the DMC input instead of restyling the header.
                classNames={
                    "input": "app-header__dataset-select",
                    "option": "app-header__dataset-option",
                },
            ),
        ),
    ]


def _switch_modal():
    """The blocking progress dialog shown while a dataset transition runs: a
    header Save, a dataset switch, or opening a saved dataset.

    Deliberately NOT a confirmation: the transition proceeds on its own, and
    unsaved work is preserved (saved when it must be) rather than being guarded
    by an "Are you sure?". It therefore has no close button and ignores Escape and
    backdrop clicks: it closes only when the transition succeeds or fails. Being a
    modal, it also keeps every other control, tab navigation included, out of
    reach while the transition is in flight.
    """
    return dmc.Modal(
        id=ids.DATASET_SWITCH_MODAL,
        opened=False,
        centered=True,
        withCloseButton=False,
        closeOnEscape=False,
        closeOnClickOutside=False,
        size="xs",
        className="dataset-switch-modal",
        children=dmc.Group(
            gap="sm",
            justify="center",
            children=[
                dmc.Loader(size="sm", type="oval"),
                dmc.Text(
                    "Switching datasets...", id=ids.DATASET_OPERATION_TEXT, size="sm", fw=600
                ),
            ],
        ),
    )


def _header():
    brand = html.Div(
        className="app-header__brand",
        children=[
            html.Img(src="/assets/noaaLogo.png", alt="NOAA logo", className="app-header__logo"),
        ],
    )
    title = html.Div(
        className="app-header__title-wrap",
        children=html.Span(
            "Science Data Information System Metadata Editor", className="app-header__title"
        ),
    )
    # One option per dataset in the registry, rebuilt by app.py's
    # `render_dataset_control`; the wrapper's `title` carries the full active
    # label, which CSS truncates in the option itself.
    dataset = html.Label(
        id=ids.HEADER_DATASET_CONTROL,
        className="app-header__dataset",
        title=DEFAULT_DATASET_LABEL,
        children=dataset_control(
            [{"value": "dataset-1", "label": DEFAULT_DATASET_LABEL}], "dataset-1"
        ),
    )
    # Importing an existing record is not a tab, so its entry point lives here
    # and is reachable from every section. Outlined/secondary on purpose: it must
    # stay visually below the tab bar's green "Save".
    import_btn = html.Button(
        [
            icon("tabler:file-import", 16, className="app-btn__icon"),
            html.Span("Import"),
        ],
        className="app-btn app-btn--header-outline",
        id=ids.HEADER_IMPORT_BTN,
        n_clicks=0,
        title="Import dataset",
    )
    # Opens the explicit "Saved datasets" list (sections/saved_datasets.py), the
    # way a stored dataset is reopened. Same outlined treatment as Import.
    saved_btn = html.Button(
        [
            icon("tabler:database", 16, className="app-btn__icon"),
            html.Span("Saved datasets"),
        ],
        className="app-btn app-btn--header-outline",
        id=ids.HEADER_SAVED_BTN,
        n_clicks=0,
        title="Open a saved dataset",
    )
    # A PREVIEW of the account control only: there is no sign-in behind it, so it
    # names no user and claims no signed-in state.
    avatar = html.Span(
        icon("tabler:user", 16),
        className="app-header__avatar",
        title="Account preview (sign-in is not available yet)",
        role="img",
        **{"aria-label": "Account preview"},
    )
    # No other header action group. Saving is the tab bar's one "Save", and the
    # dataset-wide "Preview XML" and "Download XML" actions live in the Overview
    # tab's action row (there is no Validate button: that tab validates
    # automatically on entry). Only the dataset selector, the Import and Saved
    # datasets buttons and the account avatar sit on the right.
    return html.Header(
        className="app-header",
        children=html.Div(
            className="app-header__inner",
            children=[
                brand,
                title,
                html.Div(
                    className="app-header__right", children=[dataset, import_btn, saved_btn, avatar]
                ),
            ],
        ),
    )


def _tabs():
    items = []
    for s in SECTIONS:
        active = s["id"] == DEFAULT_SECTION
        items.append(
            html.Li(
                html.Button(
                    id=ids.section_tab(s["id"]),
                    n_clicks=0,
                    className="shell-tab" + (" is-active" if active else ""),
                    children=[
                        html.Span(icon(s["icon"], 18), className="shell-tab__icon"),
                        html.Span(s["label"], className="shell-tab__label"),
                    ],
                )
            )
        )
    # The one manual Save: the whole active dataset, from any tab, with no
    # navigation. app.py relabels it "Saving..." and disables it while a
    # transition is in flight.
    save_btn = html.Button(
        [
            icon("tabler:device-floppy", 16, className="app-btn__icon"),
            html.Span("Save", id=ids.HEADER_SAVE_LABEL),
        ],
        className="app-btn app-btn--save shell-tab-save",
        id=ids.HEADER_SAVE_BTN,
        type="button",
        n_clicks=0,
    )
    return html.Nav(
        className="shell-tabs",
        children=html.Div(
            className="shell-tabs__inner",
            children=[html.Ul(items, className="shell-tabs__list"), save_btn],
        ),
    )


def app_layout():
    return dmc.MantineProvider(
        forceColorScheme="light",
        theme=MANTINE_THEME,
        children=html.Div(
            className="app-shell",
            children=[
                *stores(),
                # Transient toasts, bottom-left. The provider renders nothing
                # until a callback drops a dmc.Notification into the empty,
                # zero-size container below: the smallest setup DMC 0.14 supports,
                # with no permanently visible element.
                dmc.NotificationProvider(position="bottom-left"),
                html.Div(id=ids.NOTIFICATIONS),
                # The dataset transitions' toast sink (header Save, switch, open
                # and import persistence), reusing the provider above. It is
                # separate from every section's sink: a second module writing
                # another module's output would cluster their callbacks into one
                # duplicate-output group.
                html.Div(id=ids.DATASET_NOTIFICATIONS),
                # Dataset Information's own sink, kept mounted HERE and not in
                # citation.layout() so its id stays owned by the persistent shell
                # whatever section is routed in. Nothing writes it since the
                # per-tab Save was replaced by the header Save. Exactly ONE
                # component may carry this id.
                html.Div(id=ids.CITATION_NOTIFICATIONS),
                _header(),
                _tabs(),
                # The Import dataset modal, mounted ONCE at the app root: it must
                # outlive navigation, since SECTION_CONTENT below is destroyed
                # and rebuilt whenever the active section changes. Importing the
                # module registers nothing; app.py still owns callback
                # registration.
                upload.import_modal(),
                # Its delete confirmation, root-mounted beside it for the same
                # reason; it opens on top of the Import modal.
                upload.delete_confirm_modal(),
                # The Saved datasets modal, root-mounted for the same reason: the
                # routed section content is rebuilt on every navigation.
                saved_datasets.saved_modal(),
                # Revision-conflict recovery: the conflict prompt and the
                # Compare with latest dialog (sections/conflict_recovery.py).
                conflict_recovery.conflict_modal(),
                conflict_recovery.compare_modal(),
                # Read by assets/unload_guard.js at unload time; app.py's
                # `arm_unload_guard` owns its class. Empty and zero-size.
                html.Div(id=ids.UNLOAD_GUARD, className="unload-guard"),
                # The dataset-switch progress dialog and the short interval that
                # gives the browser a frame to paint it before the capture and
                # the atomic store replacement run. Root-mounted for the same
                # reason as the import modal: SECTION_CONTENT is rebuilt on every
                # navigation. The interval ships disabled; app.py's `advance_transition`
                # arms it once per accepted request and disarms it again.
                _switch_modal(),
                dcc.Interval(
                    id=ids.DATASET_SWITCH_TIMER,
                    interval=400,
                    max_intervals=1,
                    disabled=True,
                ),
                # Bounds a transition's capture phase (see ids.py); armed and
                # disarmed only by app.py's coordinator.
                dcc.Interval(
                    id=ids.DATASET_TRANSITION_WATCHDOG,
                    interval=15000,
                    max_intervals=1,
                    disabled=True,
                ),
                html.Main(
                    id="main-content",
                    className="shell-main",
                    children=html.Div(id=ids.SECTION_CONTENT),
                ),
            ],
        ),
    )
