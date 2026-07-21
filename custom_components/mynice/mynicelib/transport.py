"""NHK TLS transport: framing, connection, and synchronous request/response.

Source: ``docs/protocol/01-transport.md``. Every message on the wire is
``0x02 <utf-8 xml> 0x03``. TLS is trust-all (the device / relay presents a
self-signed cert, no validation, no pinning). The client is synchronous: write a
request, wait for the response echoing the same ``id``. Unsolicited ``<Event>``
frames arrive on the same socket and are dispatched to an optional callback.
"""

from __future__ import annotations

import logging
import queue
import socket
import ssl
import threading
from typing import Callable

from . import messages
from .messages import Envelope

STX = 0x02
ETX = 0x03

_LOG = logging.getLogger(__name__)

EventCallback = Callable[[Envelope], None]
DisconnectCallback = Callable[[], None]


class TransportError(Exception):
    """Connection or framing failure."""


class ResponseTimeout(TransportError):
    """No matching response arrived within the timeout."""


def _make_ssl_context() -> ssl.SSLContext:
    """A trust-all TLS context (``check_hostname=False``, ``CERT_NONE``).

    The IT4WIFI firmware may only speak old TLS, so we lower the minimum version.
    """
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        ctx.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, AttributeError):  # pragma: no cover - platform dependent
        pass
    # Allow the low-security ciphers old firmware may require.
    try:
        ctx.set_ciphers("DEFAULT:@SECLEVEL=0")
    except ssl.SSLError:  # pragma: no cover - platform dependent
        pass
    return ctx


class NHKTransport:
    """A single TLS connection to a device or the cloud relay.

    Thread model: one background reader thread pulls complete frames off the socket,
    routes ``<Response>`` frames to per-id queues and ``<Event>`` frames to the
    event callback. ``request()`` blocks the caller until its id is answered.
    """

    def __init__(self, host: str, port: int, *, timeout: float = 5.0,
                 event_callback: EventCallback | None = None,
                 disconnect_callback: DisconnectCallback | None = None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.event_callback = event_callback
        self.disconnect_callback = disconnect_callback
        self._sock: ssl.SSLSocket | None = None
        self._reader: threading.Thread | None = None
        self._closing = threading.Event()
        self._lock = threading.Lock()
        self._waiters: dict[int, queue.Queue[Envelope]] = {}
        self._waiters_lock = threading.Lock()

    # -- lifecycle --------------------------------------------------------------

    def connect(self) -> None:
        raw = socket.create_connection((self.host, self.port), timeout=self.timeout)
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        raw.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        try:
            self._sock = _make_ssl_context().wrap_socket(raw, server_hostname=None)
        except ssl.SSLError as exc:
            raw.close()
            raise TransportError(f"TLS handshake failed: {exc}") from exc
        self._sock.settimeout(None)  # blocking reads on the reader thread
        self._closing.clear()
        self._reader = threading.Thread(target=self._read_loop, name="nhk-reader", daemon=True)
        self._reader.start()

    def close(self) -> None:
        self._closing.set()
        with self._lock:
            sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        if self._reader is not None:
            self._reader.join(timeout=2.0)
            self._reader = None

    def __enter__(self) -> "NHKTransport":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def connected(self) -> bool:
        return self._sock is not None and not self._closing.is_set()

    # -- send / receive ---------------------------------------------------------

    def send(self, xml: str) -> None:
        """Frame and write one message (no response awaited)."""
        with self._lock:
            sock = self._sock
        if sock is None:
            raise TransportError("not connected")
        frame = bytes([STX]) + xml.encode("utf-8") + bytes([ETX])
        try:
            sock.sendall(frame)
        except OSError as exc:
            raise TransportError(f"send failed: {exc}") from exc

    def request(self, xml: str, msg_id: int, *, timeout: float | None = None) -> Envelope:
        """Send a request and block until a response with the same ``id`` arrives."""
        wait_q: queue.Queue[Envelope] = queue.Queue(maxsize=1)
        with self._waiters_lock:
            self._waiters[msg_id] = wait_q
        try:
            self.send(xml)
            try:
                return wait_q.get(timeout=self.timeout if timeout is None else timeout)
            except queue.Empty:
                raise ResponseTimeout(f"no response for id={msg_id} in {self.timeout}s")
        finally:
            with self._waiters_lock:
                self._waiters.pop(msg_id, None)

    # -- reader thread ----------------------------------------------------------

    def _read_loop(self) -> None:
        buf = bytearray()
        with self._lock:
            sock = self._sock
        if sock is None:
            return
        while not self._closing.is_set():
            try:
                chunk = sock.recv(4096)
            except (OSError, ssl.SSLError):
                break
            if not chunk:
                break
            for byte in chunk:
                if byte == STX:
                    buf.clear()
                elif byte == ETX:
                    self._dispatch(bytes(buf))
                    buf.clear()
                else:
                    buf.append(byte)
        if not self._closing.is_set():
            _LOG.debug("reader loop ended (socket closed by peer)")
            if self.disconnect_callback is not None:
                try:
                    self.disconnect_callback()
                except Exception:  # noqa: BLE001
                    _LOG.exception("disconnect callback raised")

    def _dispatch(self, raw: bytes) -> None:
        try:
            envelope = messages.parse_envelope(raw.decode("utf-8", errors="replace"))
        except Exception as exc:  # noqa: BLE001 - never let a bad frame kill the reader
            _LOG.warning("failed to parse frame: %s", exc)
            return
        if envelope.tag == "Event":
            if self.event_callback is not None:
                try:
                    self.event_callback(envelope)
                except Exception:  # noqa: BLE001
                    _LOG.exception("event callback raised")
            return
        # Response (or an echoed Request id): hand off to a waiter if one exists.
        if envelope.msg_id is not None:
            with self._waiters_lock:
                waiter = self._waiters.get(envelope.msg_id)
            if waiter is not None:
                try:
                    waiter.put_nowait(envelope)
                except queue.Full:
                    pass
                return
        _LOG.debug("unmatched frame tag=%s id=%s type=%s",
                   envelope.tag, envelope.msg_id, envelope.type)
