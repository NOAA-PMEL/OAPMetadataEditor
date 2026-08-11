"""The app shell — navy header, top section tabs, content area, sticky footer.

Ported from the React frontend look (AppHeader + SectionTabs + ActionFooter):
a dark navy header with the dataset selector + global actions, a navy bar of
icon section tabs, a wide card-based content area, and a sticky action footer.
No completion UI anywhere (no donut / percentage / green checks).
"""

import dash_mantine_components as dmc
from dash import html

from shared import ids
from shared.components import icon
from state import DEFAULT_SECTION, SECTIONS, stores
from theme import MANTINE_THEME

# Shown while the record has neither a committed Dataset Information title nor a
# successful manual-upload filename to fall back on (app.py's `dataset_label`).
DEFAULT_DATASET_LABEL = "Untitled dataset"


def _header():
    brand = html.Div(
        className="app-header__brand",
        children=[
            html.Img(src="/assets/noaaLogo.png", alt="NOAA logo",
                    className="app-header__logo"),
        ],
    )
    title = html.Div(
        className="app-header__title-wrap",
        children=html.Span("Science Data Information System Metadata Editor",
                           className="app-header__title"),
    )
    dataset = html.Label(
        className="app-header__dataset",
        children=[
            html.Span("Dataset", className="app-header__dataset-label"),
            # Same control, same appearance — only its single option's text and
            # its hover title follow the current dataset (app.py's `dataset_label`).
            html.Select(
                id=ids.HEADER_DATASET_SELECT,
                className="app-header__dataset-select",
                title=DEFAULT_DATASET_LABEL,
                children=[html.Option(DEFAULT_DATASET_LABEL,
                                      value=DEFAULT_DATASET_LABEL)],
            ),
        ],
    )
    avatar = html.Span("RV", className="app-header__avatar", title="Signed in")
    # No header action group: "Save draft" is covered by the per-form Save plus the
    # nav bar's "Save & continue", and the dataset-wide "Preview XML" / "Validate"
    # actions now live in the Overview tab's action row (sections/overview/
    # overview.py). The dataset selector and the account avatar stay on the right.
    return html.Header(
        className="app-header",
        children=html.Div(
            className="app-header__inner",
            children=[brand, title,
                      html.Div(className="app-header__right", children=[dataset, avatar])],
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
    continue_btn = html.Button(
        [html.Span("Save & continue", id=ids.HEADER_CONTINUE_LABEL),
         icon("tabler:arrow-right", 16, className="app-btn__icon")],
        className="app-btn app-btn--primary shell-tab-continue",
        id=ids.HEADER_CONTINUE_BTN, n_clicks=0,
    )
    return html.Nav(
        className="shell-tabs",
        children=html.Div(
            className="shell-tabs__inner",
            children=[html.Ul(items, className="shell-tabs__list"), continue_btn],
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
                # Transient toasts, bottom-left. The provider renders nothing until
                # a callback drops a dmc.Notification into the (empty, zero-size)
                # container below — the smallest setup DMC 0.14 supports, and no
                # permanent visible element.
                dmc.NotificationProvider(position="bottom-left"),
                html.Div(id=ids.NOTIFICATIONS),
                _header(),
                _tabs(),
                html.Main(
                    id="main-content",
                    className="shell-main",
                    children=html.Div(id=ids.SECTION_CONTENT),
                ),
            ],
        ),
    )
