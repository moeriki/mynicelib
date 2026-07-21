"""mynicelib — a dependency-light client for Nice IT4WIFI / NHK gates.

Talk to a Nice IT4WIFI WiFi module (the MyNice / NHK protocol) to open, close,
stop and read the status of a gate, over the cloud relay or a local LAN socket.
See ``docs/`` for the reverse-engineered protocol spec.
"""

from __future__ import annotations

from .client import GateClient
from .messages import DoorStatus

__all__ = ["GateClient", "DoorStatus"]
__version__ = "0.2.0"
