"""On/off controls derived from declared Samsung commands."""
from homeassistant.components.switch import SwitchEntity

from .controls import SamsungControlEntity, controls
from .entity import setup_entities


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda coordinator, device_id, device:
        (SamsungSwitch(coordinator, device_id, control) for control in controls(coordinator, device_id, device)
         if control.platform == "switch"))


class SamsungSwitch(SamsungControlEntity, SwitchEntity):
    def __init__(self, coordinator, device_id, control):
        super().__init__(coordinator, device_id, control)

    @property
    def is_on(self):
        if self.raw == self.control.on_value:
            return True
        if self.raw == self.control.off_value:
            return False
        return None

    async def async_turn_on(self, **kwargs):
        arguments = [] if self.control.off_command_id else [self.control.on_value]
        await self.async_send_command(self.control.command_id, arguments)

    async def async_turn_off(self, **kwargs):
        command = self.control.off_command_id or self.control.command_id
        arguments = [] if self.control.off_command_id else [self.control.off_value]
        await self.async_send_command(command, arguments)
