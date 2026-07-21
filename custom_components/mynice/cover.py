"""Gate cover entity for the MyNice Gate integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.cover import (
    CoverDeviceClass,
    CoverEntity,
    CoverEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import MyNiceConfigEntry, MyNiceCoordinator
from .entity import MyNiceEntity
from .mynicelib.messages import DoorStatus, T4Action


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MyNiceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([MyNiceGateCover(entry.runtime_data)])


class MyNiceGateCover(MyNiceEntity, CoverEntity):
    """The gate as a cover, driven by the explicit "as remote" commands.

    Open/close use the deterministic ``003``/``004`` codes rather than the
    step-by-step ``001`` the app tile sends — bare step leaves open-vs-close to
    the device's state machine, which drifts (see docs/capture-findings.md §8).
    """

    _attr_device_class = CoverDeviceClass.GATE
    _attr_name = None
    _attr_supported_features = (
        CoverEntityFeature.OPEN | CoverEntityFeature.CLOSE | CoverEntityFeature.STOP
    )

    def __init__(self, coordinator: MyNiceCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.client.target}-gate"

    @property
    def is_closed(self) -> bool | None:
        if self.coordinator.data in (DoorStatus.UNKNOWN, None):
            return None
        return self.coordinator.data == DoorStatus.CLOSED

    @property
    def is_opening(self) -> bool:
        return self.coordinator.data == DoorStatus.OPENING

    @property
    def is_closing(self) -> bool:
        return self.coordinator.data == DoorStatus.CLOSING

    async def async_open_cover(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_action(T4Action.OPEN)

    async def async_close_cover(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_action(T4Action.CLOSE)

    async def async_stop_cover(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_action(T4Action.STOP)
