"""Config flow for the MyNice Gate integration."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_USERNAME
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_PAIRING_PASSWORD, CONF_SOURCE_ID, CONF_TARGET_MAC, DOMAIN
from .mynicelib.client import RELAY_HOST, RELAY_PORT, GateClient, ProtocolError
from .mynicelib.messages import DoorStatus
from .mynicelib.transport import TransportError

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PAIRING_PASSWORD): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        ),
        vol.Required(CONF_SOURCE_ID): str,
        vol.Required(CONF_TARGET_MAC): str,
        vol.Required(CONF_HOST, default=RELAY_HOST): str,
        vol.Required(CONF_PORT, default=RELAY_PORT): int,
    }
)


def _validate_connection(data: dict[str, Any]) -> DoorStatus:
    """Connect, authenticate, and read one status (blocking; run in executor)."""
    client = GateClient(
        username=data[CONF_USERNAME],
        source=data[CONF_SOURCE_ID],
        target=data[CONF_TARGET_MAC],
        pairing_password=data[CONF_PAIRING_PASSWORD],
        host=data[CONF_HOST],
        port=data[CONF_PORT],
    )
    client.connect()
    try:
        return client.status()
    finally:
        client.close()


class MyNiceConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for an already-paired NHK identity and verify it against the gate."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_TARGET_MAC] = user_input[CONF_TARGET_MAC].strip().upper()
            try:
                await self.hass.async_add_executor_job(
                    _validate_connection, user_input
                )
            except ProtocolError:
                # CONNECT rejected — bad username / pairing password / source.
                errors["base"] = "invalid_auth"
            except (TransportError, OSError):
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error validating gate connection")
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(
                    format_mac(user_input[CONF_TARGET_MAC])
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Gate {user_input[CONF_TARGET_MAC]}", data=user_input
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                STEP_USER_SCHEMA, user_input
            ),
            errors=errors,
        )
