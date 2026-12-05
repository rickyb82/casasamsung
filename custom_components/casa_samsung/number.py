"""Numeric controls with declared ranges, including freezer setpoints."""
import math

from homeassistant.components.number import NumberEntity, NumberDeviceClass, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .controls import SamsungControlEntity, controls, numeric_range
from .entity import setup_entities
from .mapping import finite_number, native_unit


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda coordinator, device_id, device:
        (SamsungNumber(coordinator, device_id, control) for control in controls(coordinator, device_id, device)
         if control.platform == "number"))


class SamsungNumber(SamsungControlEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, device_id, control):
        super().__init__(coordinator, device_id, control)
        self._attr_native_unit_of_measurement = native_unit(self.row)
        if self._attr_native_unit_of_measurement in ("°C", "°F", "K"):
            self._attr_device_class = NumberDeviceClass.TEMPERATURE

    @property
    def limits(self):
        return numeric_range(self.room, self.row, self.control.schema or {}) or (
            self.control.minimum, self.control.maximum, self.control.step)

    @property
    def native_min_value(self):
        return self.limits[0]

    @property
    def native_max_value(self):
        return self.limits[1]

    @property
    def native_step(self):
        return 1 if self.control.integer else self.limits[2]

    @property
    def native_value(self):
        return finite_number(self.raw)

    async def async_set_native_value(self, value):
        if not math.isfinite(value) or not self.native_min_value <= value <= self.native_max_value:
            raise HomeAssistantError("Valore fuori dall’intervallo dichiarato dal dispositivo.")
        if self.control.integer and not float(value).is_integer():
            raise HomeAssistantError("Il comando richiede un valore intero.")
        step = self.native_step
        if step and not math.isclose((value - self.native_min_value) / step,
                                      round((value - self.native_min_value) / step), abs_tol=1e-7):
            raise HomeAssistantError("Il valore non rispetta il passo dichiarato dal dispositivo.")
        await self.async_send_command(self.control.command_id, [int(value) if self.control.integer else value])
