"""ORCID lookup — the isolated external-service seam for the Investigators tab.

Same backend-swappable pattern as `shared/import_service.py`: every ORCID call
the UI makes funnels through `lookup()`, so when Patrick's backend exposes the
real ORCID + ROR proxy only this module changes. Nothing here knows about Dash,
stores, or components; the caller merges the returned record into the active
investigator's DRAFT (never into the committed people registry).

A canned record (Brendan Carter) wins for the offline demo; any other valid iD
is resolved against the real ORCID public API server-side (ported from the React
`/api/orcid/:id` mock + `mapOrcidRecord`).

`lookup()` returns an `OrcidResult` rather than a bare record-or-None, so the
caller can tell the three failure modes apart and say which one happened. The
statuses are an INTERNAL vocabulary — the caller owns the user-facing wording,
and no exception, URL, or response body ever leaves this module.

Moved here out of `shared/mock_data.py` so external request logic sits in one
service module instead of alongside the tab's static option lists.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

# Lookup outcomes (internal names, not display strings).
OK = "ok"                    # a record was resolved
INVALID = "invalid"          # not a well-formed ORCID iD — never reached the network
NOT_FOUND = "not_found"      # well-formed, but ORCID has no public record for it
UNAVAILABLE = "unavailable"  # timeout / network / ORCID service failure


class OrcidResult(NamedTuple):
    """One lookup outcome: a `status` above, plus the mapped record on success."""

    status: str
    record: dict | None = None

# Canned ORCID lookups (stand-in for the backend ORCID + ROR proxy).
MOCK_ORCID_RECORDS = {
    "0000-0002-1825-0097": {
        "first_name": "Brendan",
        "last_name": "Carter",
        "email": "brendan.carter@noaa.gov",
        "phone": "(206) 526-6811",
        "affiliations": [
            {
                "name": "Pacific Marine Environmental Laboratory",
                "ror_uri": "https://ror.org/02wcgmh74",
            },
            {
                "name": "Cooperative Institute for Climate, Ocean, and Ecosystem Studies (CICOES)",
                "ror_uri": "https://ror.org/00rsmjp83",
            },
        ],
    },
}


_ORCID_RE = re.compile(r"(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", re.IGNORECASE)


def normalize_orcid(raw: str) -> str:
    """Reduce free-typed input to a bare 16-digit iD (drops any URL prefix).

    Ported from the React `normalizeOrcid`. Returns "" if no iD is present.
    """
    m = _ORCID_RE.search(raw or "")
    return m.group(1).upper() if m else ""


def _orcid_value(node) -> str:
    """ORCID wraps scalar fields as {"value": ...}; return the value (or "")."""
    return (node or {}).get("value", "").strip() if isinstance(node, dict) else ""


def _map_orcid_record(personal: dict, employments: dict) -> dict:
    """Map ORCID public-API JSON to our person shape (name + affiliations).

    Ported from the React `mapOrcidRecord`: given/family names (or a credit-name
    fallback) and each employment's organization → an affiliation, with the ROR URI
    when the org's disambiguation source is ROR. ORCID rarely exposes email/phone,
    so those are left for the user (or a canned record) to fill.
    """
    name = (personal or {}).get("name") or {}
    given = _orcid_value(name.get("given-names"))
    family = _orcid_value(name.get("family-name"))
    credit = _orcid_value(name.get("credit-name"))
    if given or family:
        first_name, last_name = given, family
    elif credit:
        parts = credit.split()
        first_name, last_name = parts[0], " ".join(parts[1:])
    else:
        first_name, last_name = "", ""

    affiliations: list[dict] = []
    for group in (employments or {}).get("affiliation-group", []) or []:
        for summary in group.get("summaries", []) or []:
            org = (summary.get("employment-summary") or {}).get("organization") or {}
            org_name = org.get("name")
            if not org_name:
                continue
            dis = org.get("disambiguated-organization") or {}
            ror = ""
            if dis.get("disambiguation-source") == "ROR":
                ror = dis.get("disambiguated-organization-identifier") or ""
                if ror and not ror.startswith("http"):
                    ror = f"https://ror.org/{ror}"
            affiliations.append({"name": org_name, "ror_uri": ror})
    if not affiliations:
        affiliations = [{"name": "", "ror_uri": ""}]
    return {"first_name": first_name, "last_name": last_name, "affiliations": affiliations}


def _fetch_orcid_json(orcid: str, path: str) -> dict:
    """GET one ORCID public-API sub-record as JSON (server-side; no auth needed)."""
    url = f"https://pub.orcid.org/v3.0/{urllib.parse.quote(orcid)}/{path}"
    req = urllib.request.Request(
        url, headers={"Accept": "application/json", "User-Agent": "sdis-metaeditor"}
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)


def lookup(orcid: str) -> OrcidResult:
    """Resolve an ORCID iD to a person record, or say why it couldn't be.

    The submitted value is normalized + validated first, so a blank or malformed
    iD never reaches the network (INVALID). Canned records win (offline + they
    carry email/phone ORCID doesn't expose); otherwise the real ORCID public API
    is queried under the existing bounded timeout. A 404 from ORCID means the iD
    is well-formed but unknown (NOT_FOUND); every other request failure is
    reported as UNAVAILABLE. No exception escapes — the caller always gets a
    result and applies nothing unless the status is OK.

    The employments call still degrades to `{}` rather than failing the whole
    lookup: a name with no affiliations is a usable result.
    """
    orcid = normalize_orcid(orcid)
    if not orcid:
        return OrcidResult(INVALID)
    if orcid in MOCK_ORCID_RECORDS:
        return OrcidResult(OK, MOCK_ORCID_RECORDS[orcid])
    try:
        personal = _fetch_orcid_json(orcid, "personal-details")
    except urllib.error.HTTPError as exc:
        # HTTPError subclasses URLError, so it has to be caught first.
        return OrcidResult(NOT_FOUND if exc.code == 404 else UNAVAILABLE)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return OrcidResult(UNAVAILABLE)
    try:
        employments = _fetch_orcid_json(orcid, "employments")
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError):
        employments = {}
    return OrcidResult(OK, _map_orcid_record(personal, employments))
