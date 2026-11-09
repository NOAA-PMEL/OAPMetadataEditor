"""Login page layout.

UI only: no form submission, no credential handling. The one callback is the
view switch in login/callbacks.py. Links without a supplied destination stay
inactive placeholders.

``build_login_layout(asset_url)`` takes the host app's asset-URL resolver
(e.g. ``app.get_asset_url``) so the layout works under any deployment prefix.
"""

from dash import dcc, html

PRODUCT_TITLE = "OAP Scientific Data Information System"
LOGIN_HEADING = "OAP Dashboard Login"
LOGIN_INTRO = "Please enter your OAP Dashboard login credentials."

NOTICE_FORM_LINES = (
    "NOAA FORM 24-13",
    "OMB No. 0648-0024",
    "Expires: 8/31/2028",
)

NOTICE_LEFT = (
    "Notwithstanding any other provision of the law, no person is required to "
    "respond to, nor shall any person be subject to a penalty for failure to "
    "comply with, a collection of information subject to the requirements of "
    "the Paperwork Reduction Act, unless that collection of information "
    "displays a currently valid OMB Control Number."
)

NOTICE_RIGHT = (
    "PAPERWORK REDUCTION ACT STATEMENT: A Federal agency may not conduct or "
    "sponsor, and a person is not required to respond to, nor shall a person "
    "be subject to a penalty for failure to comply with an information "
    "collection subject to the requirements of the Paperwork Reduction Act of "
    "1995 unless the information collection has a currently valid OMB Control "
    "Number. The approved OMB Control Number for this information collection "
    "is 0648-0024. Without this approval, we could not conduct this "
    "information collection. Public reporting for this information collection "
    "is estimated to be approximately 2 hours per response, including the time "
    "for reviewing instructions, searching existing data sources, gathering "
    "and maintaining the data needed, and completing and reviewing the "
    "information collection. All responses to this information collection are "
    "voluntary. Send comments regarding this burden estimate or any other "
    "aspect of this information collection, including suggestions for "
    "reducing this burden to the OAR, Eugene.Burger@noaa.gov. Geospatial "
    "metadata is requested in accordance with Executive Order 12906 and NOAA "
    "Administrative Order 212-5."
)

FOOTER_ITEMS = (
    ("NOAA", "https://www.noaa.gov/"),
    ("OAR", "https://research.noaa.gov/"),
    ("PMEL", "https://www.pmel.noaa.gov/"),
    ("Privacy Policy", None),
    ("Disclaimer", None),
    ("Accessibility", "https://www.noaa.gov/accessibility"),
)

# The three card views, all mounted once; login/callbacks.py switches between them.
VIEWS = ("login", "request-account", "login-help")
DEFAULT_VIEW = "login"
VIEW_STORE_ID = "login-view-store"
NAV_TARGETS = {
    "login-open-account": "request-account",
    "login-open-help": "login-help",
    "login-account-cancel": "login",
    "login-help-cancel": "login",
}
ACCOUNT_ATTEMPT_STORE_ID = "login-acct-attempted"
ACCOUNT_ERROR_ID = "login-acct-error"
ACCOUNT_SUBMIT_ID = "login-acct-submit"
# (id, required) in on-screen order; the agreement checkbox is handled separately.
ACCOUNT_FIELDS = (
    ("login-acct-first", True),
    ("login-acct-middle", False),
    ("login-acct-last", True),
    ("login-acct-email", True),
    ("login-acct-email-confirm", True),
    ("login-acct-phone", False),
    ("login-acct-ext", False),
    ("login-acct-org", True),
)
ACCOUNT_AGREE_ID = "login-acct-agree"
PENDING_TITLE = "Not connected yet; this will be available in a later implementation step."


def inactive_link(label):
    """A link-styled, non-navigating placeholder; replace with an anchor later."""
    return html.Span(
        label,
        className="login-link-placeholder",
        role="link",
        **{"aria-disabled": "true"},
    )


def footer_item(label, href):
    if href is not None:
        return html.A(label, href=href, className="login-footer-link")
    return inactive_link(label)


def _field(label, input_id, input_type="text", autocomplete=None, *, required=False):
    return html.Div(
        [
            html.Label(
                label + (" *" if required else ""),
                htmlFor=input_id,
                className="login-label",
            ),
            dcc.Input(
                id=input_id,
                type=input_type,
                autoComplete=autocomplete,
                required=required,
                persistence=False,
                className="login-input",
            ),
        ],
        className="login-field",
    )


def _row(kind, *fields):
    return html.Div(list(fields), className=f"login-row login-row--{kind}")


def _heading(view, text):
    # tabIndex -1: focusable by script after a view switch, not in the tab order.
    return html.H2(
        text,
        id=f"login-heading-{view}",
        tabIndex=-1,
        className="login-title login-heading",
    )


def _panel(view, children):
    """Shared panel wrapper. The fieldset is disabled while the panel is inactive
    so hidden controls are neither clickable nor focusable, even mid-fade."""
    active = view == DEFAULT_VIEW
    return html.Div(
        html.Fieldset(
            children,
            id=f"login-fields-{view}",
            disabled=not active,
            className="login-panel-fields",
        ),
        id=f"login-panel-{view}",
        className="login-panel is-active" if active else "login-panel",
        **{"aria-hidden": "false" if active else "true"},
    )


def _login_panel():
    return _panel(
        "login",
        [
            _heading("login", LOGIN_HEADING),
            html.P(LOGIN_INTRO, className="login-intro"),
            _field("Username", "login-username", "text", "username"),
            _field("Password", "login-password", "password", "current-password"),
            html.Div(
                [
                    html.Button(
                        "Log in",
                        type="button",
                        disabled=True,
                        className="login-submit",
                        title="Login will be connected in a later implementation step.",
                    ),
                    html.Div(
                        [
                            html.Button(
                                "Request an account.",
                                id="login-open-account",
                                type="button",
                                className="login-link-button",
                            ),
                            html.Button(
                                "Need login help?",
                                id="login-open-help",
                                type="button",
                                className="login-link-button",
                            ),
                        ],
                        className="login-card-links",
                    ),
                ],
                className="login-view__actions",
            ),
        ],
    )


def _account_panel():
    return _panel(
        "request-account",
        [
            _heading("request-account", "Request an account"),
            html.P("Create your OAP Dashboard account.", className="login-intro"),
            _row(
                "name",
                _field("First name", "login-acct-first", autocomplete="given-name", required=True),
                _field("Middle name", "login-acct-middle", autocomplete="additional-name"),
                _field("Last name", "login-acct-last", autocomplete="family-name", required=True),
            ),
            _row(
                "pair",
                _field("Email", "login-acct-email", "email", "email", required=True),
                _field("Confirm email", "login-acct-email-confirm", "email", "email", required=True),
            ),
            _row(
                "phone",
                _field("Telephone", "login-acct-phone", "tel", "tel"),
                _field("Ext.", "login-acct-ext"),
                _field("Organization", "login-acct-org", autocomplete="organization", required=True),
            ),
            html.Div(
                [
                    dcc.Checklist(
                        id=ACCOUNT_AGREE_ID,
                        options=[
                            {
                                "label": [
                                    "* I agree to the NCEI ",
                                    inactive_link("User Agreement"),
                                    ".",
                                ],
                                "value": "agree",
                            }
                        ],
                        value=[],
                        persistence=False,
                        inputClassName="login-check",
                        labelClassName="login-agree-label",
                    )
                ],
                className="login-agree",
            ),
            html.P(
                id=ACCOUNT_ERROR_ID,
                className="login-error",
                **{"aria-live": "polite"},
            ),
            html.Div(
                [
                    html.Span("* Required field.", className="login-required-note"),
                    html.Div(
                        [
                            html.Button(
                                "Cancel",
                                id="login-account-cancel",
                                type="button",
                                className="login-btn login-btn--outline",
                            ),
                            html.Button(
                                "Submit",
                                id=ACCOUNT_SUBMIT_ID,
                                type="button",
                                className="login-btn login-btn--solid",
                                title="Checks the form; account requests are not connected yet.",
                            ),
                        ],
                        className="login-actions",
                    ),
                ],
                className="login-account-footer",
            ),
        ],
    )


def _help_panel():
    return _panel(
        "login-help",
        [
            _heading("login-help", "SDIS Login Help"),
            html.P(
                "Enter your username or email address to recover access.",
                className="login-intro",
            ),
            html.Div(
                [
                    _field("Username or email address", "login-help-identifier", "text", "username"),
                    html.Div(
                        [
                            html.Button(
                                "Reset Password",
                                type="button",
                                disabled=True,
                                className="login-btn login-btn--solid",
                                title=PENDING_TITLE,
                            ),
                            html.Button(
                                "Request Username",
                                type="button",
                                disabled=True,
                                className="login-btn login-btn--outline",
                                title=PENDING_TITLE,
                            ),
                        ],
                        className="login-help-actions",
                    ),
                ],
                className="login-help-main",
            ),
            html.Div(
                html.Button(
                    "Cancel",
                    id="login-help-cancel",
                    type="button",
                    className="login-btn login-btn--outline",
                ),
                className="login-help-footer",
            ),
        ],
    )


def _login_card():
    # A section rather than a <form>: pressing Enter must not submit or reload.
    # The three panels overlay in one grid cell, so the card never moves.
    return html.Section(
        [_login_panel(), _account_panel(), _help_panel()],
        className="login-card",
        **{"aria-label": LOGIN_HEADING},
    )


def build_login_layout(asset_url):
    return html.Div(
        [
            # Memory-only; holds the active view name and nothing else.
            dcc.Store(id=VIEW_STORE_ID, storage_type="memory", data=DEFAULT_VIEW),
            # Memory-only flag: has Submit been pressed on the account form?
            dcc.Store(id=ACCOUNT_ATTEMPT_STORE_ID, storage_type="memory", data=False),
            html.Header(
                [
                    html.Img(
                        src=asset_url("noaaLogo.png"),
                        alt="National Oceanic and Atmospheric Administration",
                        className="login-logo",
                    ),
                    html.H1(PRODUCT_TITLE, className="login-title login-product"),
                ],
                className="login-header",
            ),
            html.Main(
                html.Section(
                    [_login_card()],
                    className="login-hero",
                    style={
                        "backgroundImage": f"url('{asset_url('loginpagebackground.jpg')}')"
                    },
                ),
                className="login-main",
            ),
            # Notice + footer share the bottom band (30% of the screen).
            html.Div(
                [
                    html.Section(
                        [
                            html.Div(
                                [
                                    html.P(
                                        [
                                            part
                                            for i, line in enumerate(NOTICE_FORM_LINES)
                                            for part in ((html.Br(), line) if i else (line,))
                                        ],
                                        className="login-notice-form",
                                    ),
                                    html.P(NOTICE_LEFT),
                                ],
                                className="login-notice-col",
                            ),
                            html.Div(
                                html.P(NOTICE_RIGHT),
                                className="login-notice-col login-notice-main",
                            ),
                        ],
                        className="login-notice",
                        **{"aria-label": "Paperwork Reduction Act notice"},
                    ),
                    html.Footer(
                        html.Ul(
                            [html.Li(footer_item(label, href)) for label, href in FOOTER_ITEMS],
                            className="login-footer-links",
                        ),
                        className="login-footer",
                    ),
                ],
                className="login-lower",
            ),
        ],
        className="login-page",
    )
