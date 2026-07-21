"""Base entity for the MyNice Gate integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MyNiceCoordinator


class MyNiceEntity(CoordinatorEntity[MyNiceCoordinator]):
    """Entity tied to the one IT4WIFI device of a config entry."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MyNiceCoordinator) -> None:
        super().__init__(coordinator)
        mac = coordinator.client.target
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, mac)},
            connections={(CONNECTION_NETWORK_MAC, mac)},
            manufacturer="Nice",
            model="IT4WIFI",
            name="Gate",
        )
