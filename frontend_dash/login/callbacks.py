"""Clientside callbacks for the login card (view switch, account-form errors).
Both run in the browser: no server round trip, and no form values are stored."""

import json

from dash import Input, Output, State, clientside_callback

from .layout import (
    ACCOUNT_AGREE_ID,
    ACCOUNT_ATTEMPT_STORE_ID,
    ACCOUNT_ERROR_ID,
    ACCOUNT_FIELDS,
    ACCOUNT_SUBMIT_ID,
    NAV_TARGETS,
    VIEW_STORE_ID,
    VIEWS,
)

FADE_MS = 140  # must match --login-fade in login.css

_SWITCH_JS = """
function () {
  const targets = %(targets)s;
  const views = %(views)s;
  const nc = window.dash_clientside.no_update;
  const id = window.dash_clientside.callback_context.triggered_id;
  const current = arguments[arguments.length - 1];
  if (!id || !(id in targets) || targets[id] === current) {
    return Array(1 + views.length * 3).fill(nc);
  }
  const view = targets[id];
  // Never leave focus in the outgoing panel.
  const card = document.querySelector('.login-card');
  const ae = document.activeElement;
  if (card && ae && card.contains(ae)) { ae.blur(); }
  // Latest request wins: drop any pending focus move from an earlier switch.
  clearTimeout(window.__loginFocusTimer);
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  window.__loginFocusTimer = setTimeout(function () {
    const h = document.getElementById('login-heading-' + view);
    if (h) { h.focus({preventScroll: true}); }
  }, reduced ? 30 : %(fade)d + 20);
  const out = [view];
  views.forEach(function (v) {
    const on = v === view;
    out.push(on ? 'login-panel is-active' : 'login-panel', on ? 'false' : 'true', !on);
  });
  return out;
}
"""


def register_callbacks(app):
    register_account_validation(app)
    outputs = [Output(VIEW_STORE_ID, "data")]
    for view in VIEWS:
        outputs += [
            Output(f"login-panel-{view}", "className"),
            Output(f"login-panel-{view}", "aria-hidden"),
            Output(f"login-fields-{view}", "disabled"),
        ]
    clientside_callback(
        _SWITCH_JS
        % {"targets": json.dumps(NAV_TARGETS), "views": json.dumps(list(VIEWS)), "fade": FADE_MS},
        *outputs,
        *[Input(button_id, "n_clicks") for button_id in NAV_TARGETS],
        State(VIEW_STORE_ID, "data"),
    )


# Account form: errors are derived from "Submit was pressed" + current values, so a
# fresh form is neutral, editing a field clears its error, and leaving the view
# resets the attempt. Values are read here in the browser only; nothing is stored.
_ACCOUNT_JS = """
function () {
  const fields = %(fields)s;
  const agreeId = %(agree)s;
  const errId = %(err)s;
  const args = Array.from(arguments);
  const prev = args[args.length - 1];
  const values = args.slice(2, 2 + fields.length);
  const agreed = (args[2 + fields.length] || []).length > 0;
  const t = window.dash_clientside.callback_context.triggered_id;
  let attempted = !!prev;
  if (t === %(submit)s) { attempted = true; }
  else if (t === %(view)s) { attempted = false; }
  const classes = [];
  const bad = [];
  let missing = false, format = false;
  fields.forEach(function (f, i) {
    const el = document.getElementById(f[0]);
    const text = String(values[i] == null ? '' : values[i]).trim();
    const isMissing = f[1] && !text;
    const badFormat = !!text && el && !el.validity.valid;
    const invalid = attempted && (isMissing || badFormat);
    if (invalid) { bad.push(el); missing = missing || isMissing; format = format || badFormat; }
    if (el) {
      if (invalid) {
        el.setAttribute('aria-invalid', 'true');
        el.setAttribute('aria-describedby', errId);
      } else {
        el.removeAttribute('aria-invalid');
        el.removeAttribute('aria-describedby');
      }
    }
    classes.push(invalid ? 'login-input is-invalid' : 'login-input');
  });
  const agreeBad = attempted && !agreed;
  const box = document.querySelector('#' + agreeId + ' input');
  if (box) {
    if (agreeBad) {
      box.setAttribute('aria-invalid', 'true');
      box.setAttribute('aria-describedby', errId);
      bad.push(box);
    } else {
      box.removeAttribute('aria-invalid');
      box.removeAttribute('aria-describedby');
    }
  }
  const msg = [];
  if (missing) { msg.push('Please complete the highlighted fields.'); }
  if (format) { msg.push('Please enter a valid email address.'); }
  if (agreeBad) { msg.push('Please agree to the User Agreement.'); }
  if (t === %(submit)s && bad.length) { bad[0].focus(); }
  return [attempted].concat(classes, [agreeBad ? 'login-check is-invalid' : 'login-check', msg.join(' ')]);
}
"""


def register_account_validation(app):
    clientside_callback(
        _ACCOUNT_JS
        % {
            "fields": json.dumps(ACCOUNT_FIELDS),
            "agree": json.dumps(ACCOUNT_AGREE_ID),
            "err": json.dumps(ACCOUNT_ERROR_ID),
            "submit": json.dumps(ACCOUNT_SUBMIT_ID),
            "view": json.dumps(VIEW_STORE_ID),
        },
        Output(ACCOUNT_ATTEMPT_STORE_ID, "data"),
        *[Output(field_id, "className") for field_id, _ in ACCOUNT_FIELDS],
        Output(ACCOUNT_AGREE_ID, "inputClassName"),
        Output(ACCOUNT_ERROR_ID, "children"),
        Input(ACCOUNT_SUBMIT_ID, "n_clicks"),
        Input(VIEW_STORE_ID, "data"),
        *[Input(field_id, "value") for field_id, _ in ACCOUNT_FIELDS],
        Input(ACCOUNT_AGREE_ID, "value"),
        State(ACCOUNT_ATTEMPT_STORE_ID, "data"),
    )
