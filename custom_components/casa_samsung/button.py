"""Explicit Samsung commands without arguments."""
from homeassistant.components.button import ButtonEntity

from .controls import SamsungControlEntity, controls
from .entity import humanize, setup_entities


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda coordinator, device_id, device:
        (SamsungButton(coordinator, device_id, control) for control in controls(coordinator, device_id, device)
         if control.platform == "button"))


class SamsungButton(SamsungControlEntity, ButtonEntity):
    def __init__(self, coordinator, device_id, control):
        super().__init__(coordinator, device_id, control,
                         attribute="command." + control.attribute, name=humanize(control.attribute))

    async def async_press(self):
        await self.async_send_command(self.control.command_id, [])
