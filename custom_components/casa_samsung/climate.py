"""Climate entities and the complete Samsung command catalog."""
from __future__ import annotations

import json
import math
from typing import Any

from homeassistant.components.climate import ClimateEntity, ClimateEntityFeature, HVACMode
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.exceptions import HomeAssistantError

from .entity import SamsungEntity, command_available, is_climate, setup_entities

MODE_TO_HA = {"auto": HVACMode.AUTO, "cool": HVACMode.COOL, "heat": HVACMode.HEAT,
              "dry": HVACMode.DRY, "wind": HVACMode.FAN_ONLY, "fanonly": HVACMode.FAN_ONLY}
HA_TO_MODE = {HVACMode.AUTO: "auto", HVACMode.COOL: "cool", HVACMode.HEAT: "heat",
              HVACMode.DRY: "dry", HVACMode.FAN_ONLY: "wind"}


def number(value: Any) -> float | None:
    try:
        result = float(str(value).split()[0])
        return result if math.isfinite(result) else None
    except (ValueError, IndexError, TypeError):
        return None


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, lambda coordinator, device_id, device:
                   [SamsungClimate(coordinator, device_id)] if is_climate(device) else [])


class SamsungClimate(SamsungEntity, ClimateEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5

    def __init__(self, coordinator, room_id: str) -> None:
        super().__init__(coordinator, room_id, capability="climate", attribute="state", name="Climatizzazione")
        self._attr_name = None

    def choices(self, capability: str, attribute: str) -> list[str]:
        try:
            values = json.loads(self.value(capability, attribute) or "[]")
            return values if isinstance(values, list) and all(isinstance(v, str) for v in values) else []
        except (ValueError, TypeError):
            return []

    def command_id(self, capability: str, name: str) -> str | None:
        return next((row["id"] for row in self.catalog if row["part"] == "main"
                     and row["capability"] == capability and row["name"] == name
                     and command_available(self.room, row)), None)

    @property
    def supported_features(self) -> ClimateEntityFeature:
        features = ClimateEntityFeature(0)
        if self.command_id("switch", "on"):
            features |= ClimateEntityFeature.TURN_ON
        if self.command_id("switch", "off"):
            features |= ClimateEntityFeature.TURN_OFF
        if self.command_id("thermostatCoolingSetpoint", "setCoolingSetpoint"):
            features |= ClimateEntityFeature.TARGET_TEMPERATURE
        if self.fan_modes and self.command_id("airConditionerFanMode", "setFanMode"):
            features |= ClimateEntityFeature.FAN_MODE
        if self.swing_modes and self.command_id("fanOscillationMode", "setFanOscillationMode"):
            features |= ClimateEntityFeature.SWING_MODE
        return features

    @property
    def native_current_temperature(self) -> float | None:
        return number(self.value("temperatureMeasurement", "temperature"))

    @property
    def current_humidity(self) -> float | None:
        return number(self.value("relativeHumidityMeasurement", "humidity"))

    @property
    def native_target_temperature(self) -> float | None:
        return number(self.value("thermostatCoolingSetpoint", "coolingSetpoint"))

    @property
    def min_temp(self) -> float:
        value = number(self.value("custom.thermostatSetpointControl", "minimumSetpoint"))
        return value if value is not None else super().min_temp

    @property
    def max_temp(self) -> float:
        value = number(self.value("custom.thermostatSetpointControl", "maximumSetpoint"))
        return value if value is not None else super().max_temp

    @property
    def hvac_mode(self) -> HVACMode | None:
        if self.value("switch", "switch") == "off":
            return HVACMode.OFF
        mode = self.value("airConditionerMode", "airConditionerMode") or self.value("thermostatMode", "thermostatMode")
        return MODE_TO_HA.get(mode)

    @property
    def hvac_modes(self) -> list[HVACMode]:
        modes = self.choices("airConditionerMode", "supportedAcModes") or self.choices("thermostatMode", "supportedThermostatModes")
        result = [MODE_TO_HA[mode] for mode in modes if mode in MODE_TO_HA]
        if self.command_id("switch", "off"):
            result.insert(0, HVACMode.OFF)
        return list(dict.fromkeys(result))

    @property
    def fan_mode(self) -> str | None:
        return self.value("airConditionerFanMode", "fanMode")

    @property
    def fan_modes(self) -> list[str]:
        return self.choices("airConditionerFanMode", "supportedAcFanModes")

    @property
    def swing_mode(self) -> str | None:
        return self.value("fanOscillationMode", "fanOscillationMode") or None

    @property
    def swing_modes(self) -> list[str]:
        return self.choices("fanOscillationMode", "supportedFanOscillationModes")

    @property
    def extra_state_attributes(self) -> dict:
        return {"available_commands": [row["id"] for row in self.catalog if command_available(self.room, row)],
                "last_command_receipt": self.last_receipt,
                "last_fetched_at": self.coordinator.fetched_at,
                "transport": "smartthings_web", "requires_internet": True}

    async def _send(self, capability: str, command: str, arguments: list) -> None:
        command_id = self.command_id(capability, command)
        if command_id is None:
            raise HomeAssistantError("Questo comando non è dichiarato dal climatizzatore.")
        await self.async_send_command(command_id, arguments)

    async def async_turn_on(self) -> None:
        await self._send("switch", "on", [])

    async def async_turn_off(self) -> None:
        await self._send("switch", "off", [])

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        if hvac_mode == HVACMode.OFF:
            await self.async_turn_off()
            return
        if hvac_mode not in self.hvac_modes:
            raise HomeAssistantError("Modalità non supportata dal climatizzatore.")
        capability, command = ("airConditionerMode", "setAirConditionerMode")
        value = HA_TO_MODE[hvac_mode]
        if not self.command_id(capability, command):
            capability, command = ("thermostatMode", "setThermostatMode")
            if value == "wind":
                value = "fanonly"
        if self.value("switch", "switch") == "off":
            await self.async_turn_on()
        await self._send(capability, command, [value])

    async def async_set_temperature(self, **kwargs: Any) -> None:
        temperature = kwargs.get(ATTR_TEMPERATURE)
        if not isinstance(temperature, (int, float)) or not math.isfinite(temperature) or not self.min_temp <= temperature <= self.max_temp:
            raise HomeAssistantError("Temperatura fuori dall’intervallo dichiarato dal climatizzatore.")
        if mode := kwargs.get("hvac_mode"):
            await self.async_set_hvac_mode(mode)
        await self._send("thermostatCoolingSetpoint", "setCoolingSetpoint", [temperature])

    async def async_set_fan_mode(self, fan_mode: str) -> None:
        if fan_mode not in self.fan_modes:
            raise HomeAssistantError("Velocità della ventola non supportata.")
        await self._send("airConditionerFanMode", "setFanMode", [fan_mode])

    async def async_set_swing_mode(self, swing_mode: str) -> None:
        if swing_mode not in self.swing_modes:
            raise HomeAssistantError("Oscillazione non supportata.")
        await self._send("fanOscillationMode", "setFanOscillationMode", [swing_mode])
