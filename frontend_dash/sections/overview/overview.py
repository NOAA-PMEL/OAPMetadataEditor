"""Overview tab: a placeholder for section statuses, missing fields and Submit.

It also hosts the dataset-wide review actions, "Preview XML" and "Validate",
which act on the whole record rather than on whichever tab is being edited. Both
are PLACEHOLDERS awaiting the backend: nothing here builds, validates, exports or
submits XML, and neither button has callback wiring yet.
"""

import dash_mantine_components as dmc
from dash import html

from shared.components import icon


def layout():
    # The same heading and intro markup `shared.components.placeholder` builds,
    # plus this tab's submission and export action row below it.
    return html.Div(
        className="shell-main__inner section-placeholder",
        children=[
            html.H2("Overview", className="section-placeholder__title"),
            html.P(
                "Section statuses (Needs attention / Ready / Not started), missing required "
                "fields, and a mock Submit to NCEI action.",
                className="section-placeholder__intro",
            ),
            # Stable ids so the wiring added later has something to bind to.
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
