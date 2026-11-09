"""Standalone login-page preview (UI only; no authentication).

Run from the repository root:  python -m frontend_dash.login.app  ->  http://127.0.0.1:8051
This is a local preview, not a security boundary. It does not import the
editor app or register any editor callbacks.
"""

from pathlib import Path

from dash import Dash
from flask import send_from_directory

from .callbacks import register_callbacks
from .layout import build_login_layout

LOGIN_DIR = Path(__file__).resolve().parent
PROJECT_DIR = LOGIN_DIR.parent

app = Dash(
    __name__,
    title="SDIS | Log in",
    assets_folder=str(PROJECT_DIR / "assets"),
    # Preview needs the images/fonts, not editor-wide CSS or JavaScript
    # (styles.css locks html/body scrolling), so asset CSS is not auto-loaded;
    # the shared font stylesheet is loaded explicitly, before the login styles.
    assets_ignore=r".*\.(css|js)$",
    external_stylesheets=["/assets/fonts.css", "/login-static/login.css"],
)


# Serves only this one stylesheet; the package directory is not exposed.
@app.server.route("/login-static/login.css")
def login_stylesheet():
    return send_from_directory(str(LOGIN_DIR), "login.css")


app.layout = build_login_layout(app.get_asset_url)
register_callbacks(app)

if __name__ == "__main__":
    app.run(debug=True, port=8051)
