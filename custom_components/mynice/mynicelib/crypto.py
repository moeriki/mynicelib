"""NHK crypto primitives (port of ``com.niceforyou.nhk.util.Algorithms``).

All functions are pure and unit-testable. The reference golden vectors live in
``docs/capture-findings.md`` §5 and are reproduced in ``tests/test_crypto.py``.

Conventions (from ``docs/protocol/02-crypto-and-auth.md``):

* hex strings are uppercase; ``invert`` reverses a byte array end-to-end.
* ``sha256(*parts)`` feeds all parts, in order, into a single digest.
* base64 uses ``NO_WRAP`` (no trailing newline) — Python's ``b64encode`` default.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import zlib

__all__ = [
    "hex_to_bytes",
    "bytes_to_hex_upper",
    "invert",
    "sha256",
    "next_hex_int",
    "next_msg_id",
    "format_pairing_password",
    "check_setup_code",
    "derive_pairing_password",
    "derive_session_password",
    "sign_prefix",
]


def hex_to_bytes(hex_str: str) -> bytes:
    """Decode a hex string (any case) to raw bytes."""
    return bytes.fromhex(hex_str)


def bytes_to_hex_upper(data: bytes) -> str:
    """Encode bytes as an uppercase hex string, no separators."""
    return data.hex().upper()


def invert(data: bytes) -> bytes:
    """Reverse a byte array end-to-end (``Algorithms.invertArray``)."""
    return data[::-1]


def sha256(*parts: bytes) -> bytes:
    """``SHA256(part0 || part1 || ...)`` returned as raw 32 bytes."""
    h = hashlib.sha256()
    for part in parts:
        h.update(part)
    return h.digest()


def next_hex_int() -> str:
    """A fresh client challenge ``cc``: random 32-bit int as 8 uppercase hex chars.

    The app seeds a weak RNG (time + free memory); we use ``secrets`` instead —
    all the protocol needs is an unpredictable value.
    """
    return f"{secrets.randbelow(1 << 32):08X}"


def next_msg_id(counter: int, session_id: int | None = None) -> int:
    """Message id (``Algorithms.nextMsgId``).

    No session -> the raw incrementing ``counter``. With a session -> the low byte
    carries the session id, the high bytes the counter (``(sid & 0xFF) | (counter << 8)``).
    """
    if session_id is None:
        return counter
    return (session_id & 0xFF) | (counter << 8)


def format_pairing_password(digest: bytes) -> str:
    """``formatPairingPassword`` — uppercase hex of the digest, no separators."""
    return bytes_to_hex_upper(digest)


def check_setup_code(cc: str, setup_code: str) -> str:
    """PAIR ``check`` attribute (``Algorithms.checkSetupCode``).

    ``uppercase(%08X of (~CRC32( utf8(setupCode) || invert(hexToBytes(cc)) || "Nice4U" )))``
    """
    buf = setup_code.encode("utf-8") + invert(hex_to_bytes(cc)) + b"Nice4U"
    value = (~zlib.crc32(buf)) & 0xFFFFFFFF
    return f"{value:08X}"


def derive_pairing_password(setup_code: str, sc: str, cc: str) -> str:
    """Long-lived pairing password from a first PAIR exchange.

    ``formatPairingPassword( SHA256( utf8(setupCode) || invert(sc) || invert(cc) || "Nice" ) )``
    Returns a 64-char uppercase hex string.
    """
    digest = sha256(
        setup_code.encode("utf-8"),
        invert(hex_to_bytes(sc)),
        invert(hex_to_bytes(cc)),
        b"Nice",
    )
    return format_pairing_password(digest)


def derive_session_password(pairing_password: str, sc: str, cc: str) -> bytes:
    """Ephemeral per-connection session key derived at CONNECT.

    ``SHA256( hexToBytes(pairingPassword) || invert(sc) || invert(cc) )`` — 32 raw bytes.
    """
    return sha256(
        hex_to_bytes(pairing_password),
        invert(hex_to_bytes(sc)),
        invert(hex_to_bytes(cc)),
    )


def sign_prefix(prefix: bytes, session_password: bytes) -> str:
    """Per-message ``<Sign>`` value over the serialized bytes before ``<Sign>``.

    ``base64_nowrap( SHA256( SHA256(prefix) || sessionPassword ) )``
    """
    digest = sha256(sha256(prefix), session_password)
    return base64.b64encode(digest).decode("ascii")
