"""Small reusable UI builders shared across sections.

Only things used by more than one tab live here (per the project's file-org
rule). Each function returns a Dash or DMC component; none register callbacks.
"""

import dash_mantine_components as dmc
from dash import html
from dash_iconify import DashIconify


def icon(name: str, width: int = 18, color: str | None = None, className: str | None = None):
    return DashIconify(icon=name, width=width, color=color, className=className)


def section_header(title: str, subtitle: str = "", right=None):
    """The title block at the top of a section's content area."""
    left = html.Div(
        [
            html.H2(title, className="section-header__title"),
            html.P(subtitle, className="section-header__sub") if subtitle else None,
        ]
    )
    return html.Div(
        className="section-header",
        children=[left, html.Div(right) if right is not None else None],
    )


def card(title: str, children, badge=None, right=None, className="", id=None):
    """A white content card with a header row (title + optional badge/action).

    Pass `id` to make the card a scroll target for the left step-card nav (the
    card keeps the `editor-card` class the scroll-spy watches).
    """
    header = html.Div(
        className="card-header",
        children=[
            html.Div(
                className="card-header__left", children=[dmc.Text(title, fw=600, size="sm"), badge]
            ),
            right,
        ],
    )
    extra = {"id": id} if id else {}
    return dmc.Card(
        withBorder=True,
        className=f"editor-card form-anchor {className}".strip(),
        children=[header, html.Div(children, className="card-body")],
        **extra,
    )


def stepcard(step_id, number: int, label: str, target: str):
    """One left in-form nav button. Clicking it scroll-spies to `target` (a DOM id
    of an `.editor-card`); the browser JS (assets/scrollspy.js) handles the scroll
    + active highlight via the `data-target` attribute."""
    return html.Button(
        id=step_id,
        n_clicks=0,
        className="stepcard",
        **{"data-target": target},
        children=html.Span(
            className="stepcard__body",
            children=html.Span(
                [html.Span(f"{number}.", className="stepcard__num"), f" {label}"],
                className="stepcard__label",
            ),
        ),
    )


def section_nav_card(
    steps, *, title="Sections", subtitle="Jump to a section", helper=None, disabled=False
):
    """The left-rail "Sections" navigation card (a white card wrapping the step nav).

    `steps` is a list of `html.Li` items (clickable `stepcard`s). Pass `disabled=True`
    for the inactive state shown when nothing is selected (an empty `steps` list);
    `helper` adds a muted hint line at the bottom. Pure navigation: no completion
    UI (counts, progress or status dots).
    """
    cls = "section-nav-card" + (" section-nav-card--disabled" if disabled else "")
    return html.Nav(
        className=cls,
        children=[
            html.Div(
                className="stepnav__head",
                children=[
                    html.H2(title, className="stepnav__title"),
                    html.P(subtitle, className="stepnav__sub") if subtitle else None,
                ],
            ),
            html.Ul(steps, className="stepnav__list") if steps else None,
            html.P(helper, className="section-nav-card__helper") if helper else None,
        ],
    )


def empty_editor_state(icon_name: str, heading: str, helper: str, *, action=None, link=None):
    """The polished empty state that fills the wide right-hand editor shell.

    Centered icon + heading + helper text (+ optional primary `action` button and
    `link`), inside a large `editor-card` so the layout doesn't jump once an item is
    added and the real editor takes its place."""
    body = [
        html.Div(icon(icon_name, 44, "#94a3b8"), className="empty-editor__icon"),
        html.H3(heading, className="empty-editor__title"),
        html.P(helper, className="empty-editor__help"),
    ]
    if action is not None:
        body.append(html.Div(action, className="empty-editor__action"))
    if link is not None:
        body.append(link)
    return html.Div(
        html.Div(body, className="empty-editor"),
        className="editor-card editor-card--empty",
    )


def placeholder(label: str, subtitle: str = ""):
    """A section heading plus one line describing what the section will do.

    Left-aligned, with no "coming soon" chrome.
    """
    return html.Div(
        className="shell-main__inner section-placeholder",
        children=[
            html.H2(label, className="section-placeholder__title"),
            html.P(subtitle, className="section-placeholder__intro") if subtitle else None,
        ],
    )
