"""High-level gate client: connect, status, open/close/stop, event listening.

Ties the pieces together: derive a session over ``CONNECT`` using a persisted
``pairingPassword``, then sign and exchange ``STATUS`` / ``CHANGE`` messages over the
transport. Cloud relay is the default transport (see ``docs/capture-findings.md`` §3);
pass a LAN ``host``/``port`` to talk to the device directly.
"""

from __future__ import annotations

import itertools
import logging
import threading
from dataclasses import dataclass
from typing import Callable

from . import crypto, messages
from .messages import DoorStatus, Envelope, T4Action
from .transport import NHKTransport, TransportError

_LOG = logging.getLogger(__name__)

RELAY_HOST = "integration.niceappdomain.com"
RELAY_PORT = 7890
LOCAL_PORT = 8080

StatusListener = Callable[[DoorStatus], None]
DisconnectListener = Callable[[], None]


class ProtocolError(Exception):
    """The device rejected a request or replied unexpectedly."""


@dataclass
class Session:
    id: int
    password: bytes  # raw 32-byte session key


class GateClient:
    """Control one IT4WIFI gate.

    Parameters mirror the captured credentials (``docs/capture-findings.md`` §4):
    ``username`` (e.g. ``user_00000``), ``source`` (app UDID, e.g. ``ios_app_XXXXXXX``),
    ``target`` (device MAC, colons kept), and the long-lived ``pairing_password``.
    """

    def __init__(
        self,
        *,
        username: str,
        source: str,
        target: str,
        pairing_password: str,
        host: str = RELAY_HOST,
        port: int = RELAY_PORT,
        gw: str = "",
        device_id: str = "1",
        timeout: float = 5.0,
    ):
        self.username = username
        self.source = source
        self.target = target
        self.pairing_password = pairing_password
        self.host = host
        self.port = port
        self.gw = gw
        self.device_id = device_id
        self.timeout = timeout

        self._transport: NHKTransport | None = None
        self._session: Session | None = None
        self._counter = itertools.count(1)
        self._counter_lock = threading.Lock()
        self._status_listeners: list[StatusListener] = []
        self._disconnect_listeners: list[DisconnectListener] = []

    # -- ids --------------------------------------------------------------------

    def _next_counter(self) -> int:
        with self._counter_lock:
            return next(self._counter)

    def _next_msg_id(self) -> int:
        sid = self._session.id if self._session is not None else None
        return crypto.next_msg_id(self._next_counter(), session_id=sid)

    # -- lifecycle --------------------------------------------------------------

    def connect(self) -> None:
        """Open the transport and derive a signing session via ``CONNECT``."""
        self._transport = NHKTransport(
            self.host,
            self.port,
            timeout=self.timeout,
            event_callback=self._on_event,
            disconnect_callback=self._on_disconnect,
        )
        self._transport.connect()
        try:
            self._session = self._do_connect()
        except Exception:
            self.close()
            raise

    def _do_connect(self) -> Session:
        assert self._transport is not None
        cc = crypto.next_hex_int()
        msg_id = crypto.next_msg_id(self._next_counter())  # no session yet
        xml = messages.build_connect_request(
            msg_id=msg_id,
            source=self.source,
            target=self.target,
            username=self.username,
            cc=cc,
            gw=self.gw,
        )
        resp = self._transport.request(xml, msg_id)
        if resp.has_error:
            raise ProtocolError("CONNECT rejected by device")
        auth = messages.parse_authentication(resp)
        sc = auth.get("sc")
        sid_raw = auth.get("id")
        if not sc or sid_raw is None:
            raise ProtocolError(f"CONNECT response missing sc/id: {auth!r}")
        session_password = crypto.derive_session_password(self.pairing_password, sc, cc)
        return Session(id=int(sid_raw), password=session_password)

    def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None
        self._session = None

    def __enter__(self) -> "GateClient":
        self.connect()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def connected(self) -> bool:
        return (
            self._transport is not None
            and self._transport.connected
            and self._session is not None
        )

    def _require_session(self) -> tuple[NHKTransport, Session]:
        if self._transport is None or self._session is None:
            raise ProtocolError("not connected — call connect() first")
        return self._transport, self._session

    # -- commands ---------------------------------------------------------------

    def status(self) -> DoorStatus:
        """Send a signed ``STATUS`` request and return the gate's door state."""
        transport, session = self._require_session()
        msg_id = self._next_msg_id()
        xml = messages.build_status_request(
            msg_id=msg_id,
            source=self.source,
            target=self.target,
            session_password=session.password,
            gw=self.gw,
        )
        resp = transport.request(xml, msg_id)
        if resp.has_error:
            raise ProtocolError("STATUS rejected by device")
        return messages.parse_door_status(resp, self.device_id)

    def change(self, action: T4Action) -> Envelope:
        """Send any signed ``CHANGE`` (``<T4Action>``) command; return the reply."""
        transport, session = self._require_session()
        msg_id = self._next_msg_id()
        xml = messages.build_change_request(
            msg_id=msg_id,
            source=self.source,
            target=self.target,
            session_password=session.password,
            action=action,
            device_id=self.device_id,
            gw=self.gw,
        )
        resp = transport.request(xml, msg_id)
        if resp.has_error:
            raise ProtocolError(f"CHANGE {action.name} ({action.value}) rejected by device")
        return resp

    def step(self) -> None:
        """Send step-by-step (``001``) — exactly what the app tile does.

        This is the only byte-verified command; for a step-by-step gate the device
        decides open vs close itself.
        """
        self.change(T4Action.STEP_BY_STEP)

    def open(self) -> None:
        """Command the gate to open ("open as remote", ``003``)."""
        self.change(T4Action.OPEN)

    def close_gate(self) -> None:
        """Command the gate to close ("close as remote", ``004``). Named to avoid ``close()``."""
        self.change(T4Action.CLOSE)

    def stop(self) -> None:
        """Command the gate to stop ("stop as remote", ``002``)."""
        self.change(T4Action.STOP)

    # -- events -----------------------------------------------------------------

    def add_status_listener(self, listener: StatusListener) -> None:
        """Register a callback invoked with a ``DoorStatus`` on each pushed event."""
        self._status_listeners.append(listener)

    def add_disconnect_listener(self, listener: DisconnectListener) -> None:
        """Register a callback invoked when the connection drops unexpectedly.

        Fires from the transport's reader thread when the peer closes the socket
        (never on an explicit :meth:`close`). Use it to schedule a reconnect —
        listeners survive reconnects, so registering once is enough.
        """
        self._disconnect_listeners.append(listener)

    def _on_disconnect(self) -> None:
        self._session = None
        for listener in list(self._disconnect_listeners):
            try:
                listener()
            except Exception:  # noqa: BLE001
                _LOG.exception("disconnect listener raised")

    def _on_event(self, envelope: Envelope) -> None:
        if envelope.type != "CHANGE":
            return
        status = messages.parse_door_status(envelope, self.device_id)
        for listener in list(self._status_listeners):
            try:
                listener(status)
            except Exception:  # noqa: BLE001
                _LOG.exception("status listener raised")


__all__ = [
    "GateClient",
    "Session",
    "ProtocolError",
    "TransportError",
    "DoorStatus",
    "T4Action",
    "RELAY_HOST",
    "RELAY_PORT",
    "LOCAL_PORT",
]
