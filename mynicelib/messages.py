"""Deterministic NHK XML message building and parsing.

We emit the XML **ourselves**, byte-for-byte, rather than via a generic serializer,
because the ``<Sign>`` signature covers the literal serialized bytes. The layout is
the one verified in ``docs/capture-findings.md`` §5:

* No ``<?xml?>`` prolog — the document starts at ``<Request``.
* Envelope attributes in **alphabetical** order:
  ``gw id protocolType protocolVersion source target type``.
* ``gw=""`` is always present (never omitted); ``target`` keeps its colons.
* 3-space indent, **CRLF** line endings; ``<Sign>`` is the first child, on its own line.

Framing (STX/ETX) is handled by ``transport``; this module returns/consumes the raw
XML string only.
"""

from __future__ import annotations

import enum
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from . import crypto

INDENT = "   "  # 3 spaces, per capture
CRLF = "\r\n"

PROTOCOL_TYPE = "NHK"
PROTOCOL_VERSION = "1.0"


class DoorAction(str, enum.Enum):
    OPEN = "open"
    CLOSE = "close"
    STOP = "stop"


class DoorStatus(str, enum.Enum):
    OPEN = "open"
    OPENING = "opening"
    CLOSING = "closing"
    CLOSED = "closed"
    STOPPED = "stopped"
    UNKNOWN = "unknown"

    @classmethod
    def parse(cls, value: str | None) -> "DoorStatus":
        if not value:
            return cls.UNKNOWN
        try:
            return cls(value.strip().lower())
        except ValueError:
            return cls.UNKNOWN


def _xml_escape_attr(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _request_open_tag(*, gw: str, msg_id: int, source: str, target: str, req_type: str) -> str:
    """The ``<Request ...>`` open tag with attributes in the verified alphabetical order."""
    attrs = {
        "gw": gw,
        "id": str(msg_id),
        "protocolType": PROTOCOL_TYPE,
        "protocolVersion": PROTOCOL_VERSION,
        "source": source,
        "target": target,
        "type": req_type,
    }
    rendered = " ".join(f'{k}="{_xml_escape_attr(v)}"' for k, v in attrs.items())
    return f"<Request {rendered}>"


def _assemble(open_tag: str, child_lines: list[str]) -> str:
    """Join the open tag, indented children, and closing tag with CRLF."""
    lines = [open_tag, *(INDENT + line if line else line for line in child_lines), "</Request>"]
    return CRLF.join(lines)


def build_signed_request(
    *,
    req_type: str,
    msg_id: int,
    source: str,
    target: str,
    session_password: bytes,
    gw: str = "",
    body_children: list[str] | None = None,
) -> str:
    """Build a session-authenticated request and fill in ``<Sign>``.

    ``<Sign>`` is emitted first, so the signed prefix is just the envelope plus the
    3-space indent — matching the captured STATUS layout exactly. Any ``body_children``
    (already-indented relative to the envelope's children) follow the Sign line.
    """
    open_tag = _request_open_tag(
        gw=gw, msg_id=msg_id, source=source, target=target, req_type=req_type
    )
    children = ["<Sign></Sign>"]
    if body_children:
        children.extend(body_children)
    message = _assemble(open_tag, children)

    marker = "<Sign>"
    idx = message.index(marker)
    prefix = message[:idx].encode("utf-8")
    sig = crypto.sign_prefix(prefix, session_password)
    return message.replace("<Sign></Sign>", f"<Sign>{sig}</Sign>", 1)


def build_status_request(*, msg_id: int, source: str, target: str, session_password: bytes,
                         gw: str = "") -> str:
    """A signed ``STATUS`` request (no body beyond ``<Sign>``)."""
    return build_signed_request(
        req_type="STATUS",
        msg_id=msg_id,
        source=source,
        target=target,
        session_password=session_password,
        gw=gw,
    )


def build_change_request(*, msg_id: int, source: str, target: str, session_password: bytes,
                         action: DoorAction, device_id: str = "1", gw: str = "") -> str:
    """A signed ``CHANGE`` request carrying ``<DoorAction>`` for an IT4WIFI gate.

    Body layout follows ``docs/protocol/03``; it was not byte-captured, so validate it
    against the live device on first use.
    """
    body = [
        "<Devices>",
        f'{INDENT}<Device id="{device_id}">',
        f"{INDENT * 2}<Services>",
        f"{INDENT * 3}<DoorAction>{action.value}</DoorAction>",
        f"{INDENT * 2}</Services>",
        f"{INDENT}</Device>",
        "</Devices>",
    ]
    return build_signed_request(
        req_type="CHANGE",
        msg_id=msg_id,
        source=source,
        target=target,
        session_password=session_password,
        gw=gw,
        body_children=body,
    )


def build_connect_request(*, msg_id: int, source: str, target: str, username: str,
                          cc: str, gw: str = "") -> str:
    """An unsigned ``CONNECT`` request (starts a session; no ``<Sign>``)."""
    open_tag = _request_open_tag(
        gw=gw, msg_id=msg_id, source=source, target=target, req_type="CONNECT"
    )
    child = f'<Authentication cc="{_xml_escape_attr(cc)}" username="{_xml_escape_attr(username)}"/>'
    return _assemble(open_tag, [child])


def build_pair_request(*, msg_id: int, source: str, target: str, username: str, cc: str,
                       check: str, os_type: str = "android", os_ver: str = "14",
                       desc: str = "mynicelib", gw: str = "") -> str:
    """An unsigned ``PAIR`` request (first pairing with a setup code).

    Fallback path — only needed when no reusable ``pairingPassword`` exists. Creates a
    ``wait`` user that an admin must approve.
    """
    open_tag = _request_open_tag(
        gw=gw, msg_id=msg_id, source=source, target=target, req_type="PAIR"
    )
    attrs = {
        "CType": "phone",
        "OSType": os_type,
        "OSVer": os_ver,
        "cc": cc,
        "check": check,
        "desc": desc,
        "username": username,
    }
    rendered = " ".join(f'{k}="{_xml_escape_attr(v)}"' for k, v in attrs.items())
    return _assemble(open_tag, [f"<Authentication {rendered}/>"])


# --- Parsing -------------------------------------------------------------------


@dataclass
class Envelope:
    """A parsed ``<Request>`` / ``<Response>`` / ``<Event>`` top-level frame."""

    tag: str  # "Response" | "Event" | "Request"
    msg_id: int | None
    type: str | None
    source: str | None
    target: str | None
    root: ET.Element

    @property
    def has_error(self) -> bool:
        return self.root.find("Error") is not None


def _clean_xml(xml_text: str) -> str:
    """Mirror ``ParserMethods.cleanXmlResponse``: drop control chars and any prolog."""
    text = xml_text.strip().lstrip("﻿")
    if text.startswith("<?xml"):
        text = text[text.index("?>") + 2 :].lstrip()
    # Strip stray control characters the device may emit (except CR/LF/TAB).
    return "".join(ch for ch in text if ch >= " " or ch in "\r\n\t")


def parse_envelope(xml_text: str) -> Envelope:
    """Parse a received NHK frame (STX/ETX already stripped) into an ``Envelope``."""
    root = ET.fromstring(_clean_xml(xml_text))
    raw_id = root.get("id")
    return Envelope(
        tag=root.tag,
        msg_id=int(raw_id) if raw_id is not None and raw_id.lstrip("-").isdigit() else None,
        type=root.get("type"),
        source=root.get("source"),
        target=root.get("target"),
        root=root,
    )


def parse_authentication(envelope: Envelope) -> dict[str, str]:
    """Extract the ``<Authentication>`` attributes from a CONNECT/PAIR response."""
    auth = envelope.root.find("Authentication")
    if auth is None:
        return {}
    return dict(auth.attrib)


def parse_door_status(envelope: Envelope, device_id: str = "1") -> DoorStatus:
    """Read ``<DoorStatus>`` for a device out of a STATUS response or CHANGE event."""
    for device in envelope.root.iter("Device"):
        if device.get("id") == device_id:
            node = device.find(".//DoorStatus")
            if node is not None:
                return DoorStatus.parse(node.text)
    # Fall back to the first DoorStatus anywhere in the tree.
    node = envelope.root.find(".//DoorStatus")
    return DoorStatus.parse(node.text if node is not None else None)
