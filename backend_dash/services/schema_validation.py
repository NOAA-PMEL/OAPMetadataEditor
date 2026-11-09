"""OCADS v4.9 XSD validation at the export boundary, plus its diagnostics.

One service, three responsibilities that belong together:

  loading      the LOCAL schema bundle in `designref/xmlxsdfiles/`, compiled once
               and cached. The bundle's XSD modules declare their shared entities
               through `version.dtd`, so each module is parsed with DTD loading
               and entity resolution enabled and re-serialized with those entities
               expanded; the expanded copies are what `xs:include` then resolves
               against. Nothing is fetched from the network and nothing outside
               the bundle directory is resolvable.
  validation   `validate_xml_bytes`, which reports `valid` / `invalid` /
               `unavailable` and never raises for an ordinary bad document.
  diagnostics  `validation_summary`, `format_schema_issue` and
               `append_validation_comment`, the ONE wording both the results UI
               and the downloaded file's trailing comment are built from.

`lxml` is imported lazily inside the loader, so a missing dependency degrades to
`unavailable` at download time instead of breaking app startup, and the three
diagnostic helpers keep working without it.

Pure of Dash: no component, no callback, no store. The caller owns the UI and the
download response.

The result shape:

    {
      "status": "valid" | "invalid" | "unavailable",
      "issues": [{"message": str, "line": int | None, "path": str | None}, ...],
    }

This is the SCHEMA result and is deliberately NOT the editor's issue model
(`shared/validation.py`): the two are reported side by side and neither replaces
the other.
"""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path
from threading import RLock

_LOG = logging.getLogger(__name__)

# frontend_dash/shared/ -> frontend_dash/ -> repository root, where the bundle
# lives. The XSDs are used IN PLACE: nothing here writes, copies or moves them.
_SCHEMA_DIR = (Path(__file__).resolve().parents[2] / "designref" / "xmlxsdfiles").resolve()
_SCHEMA_ENTRY = _SCHEMA_DIR / "dataset_metadata.xsd"
_DTD_PATH = _SCHEMA_DIR / "version.dtd"

# Guards the cached compile so two first-use downloads cannot build two schemas,
# and covers reading an error log while it is still the validation's own.
_SCHEMA_LOCK = RLock()


class SchemaUnavailable(RuntimeError):
    """Validation could not be attempted. The message is user-facing; the
    technical detail stays on the exception's cause and in the log."""


@lru_cache(maxsize=1)
def _compiled_schema():
    """`(etree, XMLSchema)` for the local bundle, compiled once per process.

    Private and always called under `_SCHEMA_LOCK`. Raises `SchemaUnavailable`
    for every reason the bundle cannot be loaded; `lru_cache` does not cache a
    raised exception, so a fixed installation recovers on the next attempt.
    """
    # Lazy: a missing lxml must not break app startup, only this one feature.
    try:
        from lxml import etree
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise SchemaUnavailable("The XML validation dependency is unavailable.") from exc

    class BundleResolver(etree.Resolver):
        """Serves ONLY the files of the local bundle, by path or file URI.

        Anything else _ a remote schemaLocation, a path outside the bundle _ is
        refused rather than fetched.
        """

        def __init__(self, resources):
            self._resources = {}
            for path, payload in resources.items():
                self._resources[str(path)] = payload
                self._resources[path.as_uri()] = payload

        def resolve(self, url, public_id, context):
            payload = self._resources.get(url)
            if payload is None:
                raise OSError("Requested resource is outside the local schema bundle.")
            return self.resolve_string(payload, context, base_url=url)

    try:
        # Non-recursive on purpose: the bundle's own XSD modules and its DTD,
        # never the example documents beside them.
        resources = {path.resolve(): path.read_bytes() for path in _SCHEMA_DIR.glob("*.xsd")}
        resources[_DTD_PATH.resolve()] = _DTD_PATH.read_bytes()

        # Pass one: parse each module with the bundle's DTD entities resolved,
        # then re-serialize it with those entities expanded.
        entity_parser = etree.XMLParser(load_dtd=True, resolve_entities=True, no_network=True)
        entity_parser.resolvers.add(BundleResolver(resources))

        expanded = {}
        for path, payload in resources.items():
            if path.suffix != ".xsd":
                continue
            root = etree.fromstring(payload, parser=entity_parser, base_url=path.as_uri())
            expanded[path] = etree.tostring(root)

        # Pass two: compile from the expanded copies, so `xs:include` resolves
        # against them and no DTD is consulted again.
        schema_parser = etree.XMLParser(load_dtd=False, resolve_entities=False, no_network=True)
        schema_parser.resolvers.add(BundleResolver(expanded))

        root = etree.fromstring(
            expanded[_SCHEMA_ENTRY.resolve()],
            parser=schema_parser,
            base_url=_SCHEMA_ENTRY.as_uri(),
        )
        return etree, etree.XMLSchema(root)

    except (OSError, KeyError, ValueError, etree.LxmlError) as exc:
        raise SchemaUnavailable("The local OCADS schema could not be loaded.") from exc


def _copy_errors(error_log) -> list[dict]:
    """The log's ERROR-and-above entries as plain dicts, copied while the log is
    still ours. `entry.message` rather than `str(entry)`: the latter carries the
    filesystem location of the document, which must not reach the UI or the
    exported file."""
    return [
        {
            "message": entry.message,
            "line": entry.line if entry.line and entry.line > 0 else None,
            "path": getattr(entry, "path", None),
        }
        for entry in error_log
        if entry.level >= 2
    ]


def validate_xml_bytes(xml_bytes: bytes) -> dict:
    """Validate serialized OCADS bytes against the local v4.9 schema.

    Never raises for a document problem: a malformed or non-conforming document
    is `invalid`, and any reason validation could not run at all is `unavailable`
    with a safe message. Programming errors elsewhere are NOT swallowed here.
    """
    try:
        with _SCHEMA_LOCK:
            etree, schema = _compiled_schema()

            instance_parser = etree.XMLParser(
                load_dtd=False, resolve_entities=False, no_network=True, recover=False
            )
            try:
                document = etree.fromstring(xml_bytes, parser=instance_parser)
            except etree.XMLSyntaxError:
                return {"status": "invalid", "issues": _copy_errors(instance_parser.error_log)}

            try:
                valid = schema.validate(document)
                # Copied while the lock still holds: the log belongs to the
                # shared schema object and the next validation clears it.
                issues = [] if valid else _copy_errors(schema.error_log)
            except etree.LxmlError as exc:
                raise SchemaUnavailable("XML schema validation could not be completed.") from exc

            if not valid and not issues:
                issues = [
                    {
                        "message": "The XML does not match the OCADS schema.",
                        "line": None,
                        "path": None,
                    }
                ]
            return {"status": "valid" if valid else "invalid", "issues": issues}

    except SchemaUnavailable as exc:
        _LOG.warning("OCADS validation unavailable", exc_info=True)
        return {"status": "unavailable", "issues": [{"message": str(exc), "line": None, "path": None}]}


# ---------------------------------------------------------------------------
# Diagnostics: one wording, used by the results UI and by the exported comment.
# No lxml here, so these keep working when validation itself is unavailable.
# ---------------------------------------------------------------------------
_SUMMARIES = {
    "valid": "XSD validation passed.",
    "invalid": "XML validation failed.",
    "unavailable": "XSD validation was not performed.",
}


def validation_summary(result: dict) -> str:
    """The one-line neutral outcome for a schema result."""
    return _SUMMARIES[result["status"]]


def format_schema_issue(issue: dict) -> str:
    """One diagnostic as a single line: `path` when the validator gave one, else
    the line number, else the message alone."""
    location = issue.get("path")
    if not location and issue.get("line"):
        location = f"Line {issue['line']}"
    message = issue["message"]
    return f"{location}: {message}" if location else message


# XML 1.0's legal character range. A validator message could carry anything, and
# an illegal character would make the exported file unparseable.
_FORBIDDEN_XML_CHARS = re.compile(
    r"[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]"
)


def _safe_comment_text(text: str) -> str:
    """`text` made safe as XML comment content: illegal characters replaced, and
    every run of two or more hyphens separated (`--` may not appear inside a
    comment, at any length)."""
    text = _FORBIDDEN_XML_CHARS.sub("\ufffd", text)
    return re.sub(r"-{2,}", lambda match: " ".join(match.group(0)), text)


def append_validation_comment(xml_bytes: bytes, result: dict) -> bytes:
    """The exported bytes for this result.

    A passing result is returned UNCHANGED. Otherwise the complete diagnostic
    list is appended as one XML comment AFTER the document element: the metadata
    bytes are preserved verbatim as the prefix, nothing is inserted inside the
    root, and no diagnostic is truncated.
    """
    if result["status"] == "valid":
        return xml_bytes

    lines = ["OCADS export validation", validation_summary(result)]
    lines.extend(format_schema_issue(issue) for issue in result["issues"])
    text = _safe_comment_text("\n".join(lines))
    # The newline before `-->` also keeps a trailing hyphen in the last
    # diagnostic from running into the comment's own terminator.
    return xml_bytes + f"\n<!--\n{text}\n-->\n".encode("utf-8")
