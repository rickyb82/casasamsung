"""Selections from concrete Samsung command enumerations."""
from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError

from .controls import SamsungControlEntity, controls
from .entity import setup_entities


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda coordinator, device_id, device:
        (SamsungSelect(coordinator, device_id, control) for control in controls(coordinator, device_id, device)
         if control.platform == "select"))


class SamsungSelect(SamsungControlEntity, SelectEntity):
    def __init__(self, coordinator, device_id, control):
        super().__init__(coordinator, device_id, control)
        self._attr_options = list(control.options)

    @property
    def current_option(self):
        return self.raw if self.raw in self.options else None

    async def async_select_option(self, option):
        if option not in self.options:
            raise HomeAssistantError("Scegli una delle opzioni dichiarate dal dispositivo.")
        await self.async_send_command(self.control.command_id, [option])
