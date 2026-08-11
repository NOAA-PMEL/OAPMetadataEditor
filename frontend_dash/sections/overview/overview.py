"""Overview tab — placeholder until built (section statuses + missing fields + Submit).

This is also where the dataset-wide review actions live: "Preview XML" and
"Validate" moved off the app header, since they act on the whole record rather
than on whichever tab is being edited. Both are still PLACEHOLDERS — nothing here
builds, validates, exports, or submits XML (the backend owns that), and neither
button has callback wiring, exactly as when they sat in the header.
"""

import dash_mantine_components as dmc
from dash import html

from shared.components import icon


def layout():
    # Same heading/intro markup `shared.components.placeholder` produced, plus the
    # tab's submission/export action row below it.
    return html.Div(
        className="shell-main__inner section-placeholder",
        children=[
            html.H2("Overview", className="section-placeholder__title"),
            html.P(
                "Section statuses (Needs attention / Ready / Not started), missing required "
                "fields, and a mock Submit to NCEI action.",
                className="section-placeholder__intro",
            ),
            # Same labels, ids and icons the header buttons carried, so any wiring
            # added later still matches.
            dmc.Group(
                gap="sm",
                mt="md",
                children=[
                    dmc.Button(
                        "Preview XML",
                        id="header-preview-btn",
                        n_clicks=0,
                        variant="default",
                        size="sm",
                        leftSection=icon("tabler:file-code", 16),
                    ),
                    dmc.Button(
                        "Validate",
                        id="header-validate-btn",
                        n_clicks=0,
                        variant="default",
                        size="sm",
                        leftSection=icon("tabler:shield-check", 16),
                    ),
                ],
            ),
        ],
    )


def register_callbacks(app):  # noqa: ARG001 - none yet
    pass
