"""Step-by-step button for the MyNice Gate integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import MyNiceConfigEntry, MyNiceCoordinator
from .entity import MyNiceEntity
from .mynicelib.messages import T4Action


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MyNiceConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    async_add_entities([MyNiceStepButton(entry.runtime_data)])


class MyNiceStepButton(MyNiceEntity, ButtonEntity):
    """Step-by-step (``001``) — byte-identical to the MyNice app tile.

    The device's own state machine decides open vs close, exactly like pressing
    the physical remote once.
    """

    _attr_translation_key = "step"

    def __init__(self, coordinator: MyNiceCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.client.target}-step"

    async def async_press(self) -> None:
        await self.coordinator.async_send_action(T4Action.STEP_BY_STEP)
