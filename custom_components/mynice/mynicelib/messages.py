"""Deterministic NHK XML message building and parsing.

We emit the XML **ourselves**, byte-for-byte, rather than via a generic serializer,
because the ``<Sign>`` signature covers the literal serialized bytes. The layout is
the one verified in ``docs/capture-findings.md`` §5 (STATUS) and §7 (CHANGE):

* No ``<?xml?>`` prolog — the document starts at ``<Request``.
* Envelope attributes in **alphabetical** order:
  ``gw id protocolType protocolVersion source target type``.
* ``gw=""`` is always present (never omitted); ``target`` keeps its colons.
* 3-space indent, **CRLF** line endings.
* ``<Sign>`` is always the **last** child, on its own line, and its signature covers
  every byte before the literal ``<Sign>`` tag. For a body-less request (STATUS) that
  is just the envelope + indent; for a body-bearing request (CHANGE) the signature
  therefore also covers the ``<Devices>`` body.

Framing (STX/ETX) is handled by ``transport``; this module returns/consumes the raw
XML string only.
"""

from __future__ import annotations

import base64
import enum
import xml.etree.ElementTree as ET
from dataclasses import dataclass

from . import crypto

INDENT = "   "  # 3 spaces, per capture
CRLF = "\r\n"

PROTOCOL_TYPE = "NHK"
PROTOCOL_VERSION = "1.0"


class T4Action(str, enum.Enum):
    """IT4WIFI gate-move command codes (``AutomationAction.Type``).

    The enum value is the 3-char ASCII code; on the wire it is sent as
    ``base64(value)`` inside a ``<T4Action>`` element (see ``docs/protocol/03`` and the
    byte-captured golden vector in ``docs/capture-findings.md`` §7). Use :attr:`wire` to
    get that base64 text.

    The MyNice app tile always sends :attr:`STEP_BY_STEP` (``001``) — for a step-by-step
    gate the device's own state machine decides open vs close. The explicit
    ``OPEN``/``CLOSE``/``STOP`` "as remote" codes and the rest are available only where
    the hardware advertises them (a support bitmask,
    ``SupportedAutomationActionsKt``); ``001`` is the only code byte-verified against our
    device.
    """

    STEP_BY_STEP = "001"  # the app tile; byte-captured
    STOP = "002"
    OPEN = "003"
    CLOSE = "004"
    PARTIAL_OPEN_1 = "005"
    PARTIAL_OPEN_2 = "006"
    PARTIAL_OPEN_3 = "007"
    APARTMENT_STEP_BY_STEP = "00b"
    STEP_BY_STEP_HP = "00c"
    OPEN_AND_BLOCK = "00d"
    CLOSE_AND_BLOCK = "00e"
    BLOCK = "00f"
    RELEASE = "010"
    LIGHT_TIMER_ON = "011"
    LIGHT_TIMER_TOGGLE = "012"
    STEP_BY_STEP_DOOR_MASTER = "013"
    OPEN_DOOR_MASTER = "014"
    CLOSE_DOOR_MASTER = "015"
    STEP_BY_STEP_DOOR_SLAVE = "016"
    OPEN_DOOR_SLAVE = "017"
    CLOSE_DOOR_SLAVE = "018"
    RELEASE_AND_OPEN = "019"
    RELEASE_AND_CLOSE = "01a"
    ENABLE_BLUEBUS_INPUTS = "01b"
    DISABLE_BLUEBUS_INPUTS = "01c"

    @property
    def wire(self) -> str:
        """The base64 text carried inside ``<T4Action>`` (e.g. ``001`` -> ``MDAx``)."""
        return base64.b64encode(self.value.encode("ascii")).decode("ascii")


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

    ``<Sign>`` is emitted **last**, so the signed prefix is the envelope plus any
    ``body_children`` (already-indented relative to the envelope's children) up to the
    ``<Sign>`` tag. For a body-less STATUS that is just the envelope + 3-space indent;
    for a CHANGE the signature covers the ``<Devices>`` body too — both verified
    byte-exactly (``docs/capture-findings.md`` §5 and §7).
    """
    open_tag = _request_open_tag(
        gw=gw, msg_id=msg_id, source=source, target=target, req_type=req_type
    )
    children = list(body_children) if body_children else []
    children.append("<Sign></Sign>")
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
                         action: T4Action = T4Action.STEP_BY_STEP, device_id: str = "1",
                         gw: str = "") -> str:
    """A signed ``CHANGE`` request carrying ``<T4Action>`` for an IT4WIFI gate.

    Byte-captured live from ``com.niceforyou.welcome`` 1.3.1 — see
    ``docs/capture-findings.md`` §7 for the golden vector. The command element is
    ``<T4Action>`` whose text is ``base64(code)`` (:attr:`T4Action.wire`); ``<Sign>``
    follows the body and its signature covers the body. The default
    :attr:`T4Action.STEP_BY_STEP` reproduces the app tile exactly.
    """
    body = [
        "<Devices>",
        f'{INDENT}<Device id="{device_id}">',
        f"{INDENT * 2}<Services>",
        f"{INDENT * 3}<T4Action>{action.wire}</T4Action>",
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
