"""Coordinator owning the (synchronous) GateClient.

The library client is thread-based: a background reader thread delivers pushed
``DoorStatus`` events and disconnect notifications. All blocking calls
(connect/status/change) run in the executor; thread callbacks hop onto the event
loop with ``call_soon_threadsafe``. Polling every minute doubles as a connection
health check — on a dropped connection the poll reconnects.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import (
    CONF_PAIRING_PASSWORD,
    CONF_SOURCE_ID,
    CONF_TARGET_MAC,
    DEFAULT_SCAN_INTERVAL_SECONDS,
    DOMAIN,
)
from .mynicelib.client import GateClient, ProtocolError
from .mynicelib.messages import DoorStatus, T4Action
from .mynicelib.transport import TransportError

_LOGGER = logging.getLogger(__name__)

type MyNiceConfigEntry = ConfigEntry[MyNiceCoordinator]


class MyNiceCoordinator(DataUpdateCoordinator[DoorStatus]):
    """Keep one connected GateClient and the latest DoorStatus."""

    config_entry: MyNiceConfigEntry

    def __init__(self, hass: HomeAssistant, entry: MyNiceConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL_SECONDS),
        )
        self.client = GateClient(
            username=entry.data[CONF_USERNAME],
            source=entry.data[CONF_SOURCE_ID],
            target=entry.data[CONF_TARGET_MAC],
            pairing_password=entry.data[CONF_PAIRING_PASSWORD],
            host=entry.data[CONF_HOST],
            port=entry.data[CONF_PORT],
        )
        self.client.add_status_listener(self._handle_pushed_status)
        self.client.add_disconnect_listener(self._handle_disconnect)

    # -- thread-side callbacks (reader thread → event loop) ---------------------

    def _handle_pushed_status(self, status: DoorStatus) -> None:
        self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, status)

    def _handle_disconnect(self) -> None:
        _LOGGER.warning("Connection to gate lost; scheduling reconnect")
        self.hass.loop.call_soon_threadsafe(self._async_schedule_reconnect)

    def _async_schedule_reconnect(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self.async_request_refresh(), name=f"{DOMAIN} reconnect"
        )

    # -- blocking helpers (run in executor) --------------------------------------

    def _ensure_connected(self) -> None:
        if not self.client.connected:
            self.client.close()
            self.client.connect()

    def _fetch_status(self) -> DoorStatus:
        self._ensure_connected()
        return self.client.status()

    def _send_action(self, action: T4Action) -> None:
        self._ensure_connected()
        self.client.change(action)

    # -- public API ---------------------------------------------------------------

    async def _async_update_data(self) -> DoorStatus:
        try:
            return await self.hass.async_add_executor_job(self._fetch_status)
        except (TransportError, ProtocolError, OSError) as err:
            raise UpdateFailed(f"Cannot reach gate: {err}") from err

    async def async_send_action(self, action: T4Action) -> None:
        """Send a gate command, surfacing failures as HomeAssistantError."""
        try:
            await self.hass.async_add_executor_job(self._send_action, action)
        except (TransportError, ProtocolError, OSError) as err:
            raise HomeAssistantError(
                f"Gate command {action.name} failed: {err}"
            ) from err

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self.hass.async_add_executor_job(self.client.close)
