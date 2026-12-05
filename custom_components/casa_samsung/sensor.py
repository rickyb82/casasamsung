"""Expose published SmartThings attributes, including refrigerator components."""
import json

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import EntityCategory

from .entity import SamsungEntity, active_capability, find_attribute, metadata_attribute, raw_value, sensitive_attribute, setup_entities
from .mapping import binary_attribute, finite_number, native_unit

KNOWN_CLASSES = {
    ("temperatureMeasurement", "temperature"): SensorDeviceClass.TEMPERATURE,
    ("thermostatCoolingSetpoint", "coolingSetpoint"): SensorDeviceClass.TEMPERATURE,
    ("thermostatHeatingSetpoint", "heatingSetpoint"): SensorDeviceClass.TEMPERATURE,
    ("refrigerationSetpoint", "refrigerationSetpoint"): SensorDeviceClass.TEMPERATURE,
    ("relativeHumidityMeasurement", "humidity"): SensorDeviceClass.HUMIDITY,
    ("battery", "battery"): SensorDeviceClass.BATTERY,
    ("illuminanceMeasurement", "illuminance"): SensorDeviceClass.ILLUMINANCE,
    ("powerMeter", "power"): SensorDeviceClass.POWER,
    ("energyMeter", "energy"): SensorDeviceClass.ENERGY,
    ("voltageMeasurement", "voltage"): SensorDeviceClass.VOLTAGE,
    ("currentMeasurement", "current"): SensorDeviceClass.CURRENT,
    ("signalStrength", "rssi"): SensorDeviceClass.SIGNAL_STRENGTH,
    ("carbonDioxideMeasurement", "carbonDioxide"): SensorDeviceClass.CO2,
    ("carbonMonoxideMeasurement", "carbonMonoxideLevel"): SensorDeviceClass.CO,
    ("dustSensor", "dustLevel"): SensorDeviceClass.PM10,
    ("dustSensor", "fineDustLevel"): SensorDeviceClass.PM25,
    ("veryFineDustSensor", "veryFineDustLevel"): SensorDeviceClass.PM1,
}
UNIT_CLASSES = {"°C": SensorDeviceClass.TEMPERATURE, "°F": SensorDeviceClass.TEMPERATURE,
                "K": SensorDeviceClass.TEMPERATURE, "W": SensorDeviceClass.POWER,
                "kW": SensorDeviceClass.POWER, "Wh": SensorDeviceClass.ENERGY,
                "kWh": SensorDeviceClass.ENERGY, "A": SensorDeviceClass.CURRENT,
                "V": SensorDeviceClass.VOLTAGE, "lx": SensorDeviceClass.ILLUMINANCE}
FIXED_UNITS = {("battery", "battery"): "%", ("relativeHumidityMeasurement", "humidity"): "%",
               ("powerMeter", "power"): "W", ("energyMeter", "energy"): "kWh",
               ("illuminanceMeasurement", "illuminance"): "lx"}
REPORT_FIELDS = {"power", "energy", "deltaEnergy", "powerEnergy", "energySaved"}


def sensor_entities(coordinator, device_id, device):
    for row in device.get("attributes", []):
        if (binary_attribute(row) and not sensitive_attribute(row)) or not active_capability(device, row["part"], row["cap"]):
            continue
        yield SamsungSensor(coordinator, device_id, row)
        if row["cap"] == "powerConsumptionReport" and row["name"] == "powerConsumption":
            report = raw_value(row)
            if isinstance(report, dict):
                for field in sorted(REPORT_FIELDS.intersection(report)):
                    yield SamsungSensor(coordinator, device_id, row, field=field)


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, sensor_entities)


class SamsungSensor(SamsungEntity, SensorEntity):
    def __init__(self, coordinator, device_id, row, *, field=None):
        self.source_attribute = row["name"]
        self.field = field
        attribute = row["name"] + ("." + field if field else "")
        super().__init__(coordinator, device_id, row["part"], row["cap"], attribute,
                         name=None if field is None else {"power": "Potenza", "energy": "Energia",
                         "deltaEnergy": "Variazione energia", "powerEnergy": "Energia istantanea",
                         "energySaved": "Energia risparmiata"}[field])
        self._attr_entity_registry_enabled_default = bool(field) or not metadata_attribute(row)
        if not self._attr_entity_registry_enabled_default:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        device_class = KNOWN_CLASSES.get((row["cap"], row["name"]))
        if field:
            device_class = SensorDeviceClass.POWER if field == "power" else SensorDeviceClass.ENERGY
        if device_class is None and finite_number(raw_value(row)) is not None:
            device_class = UNIT_CLASSES.get(native_unit(row))
        self._attr_device_class = device_class
        if device_class and device_class != SensorDeviceClass.ENERGY:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif (row["cap"] == "energyMeter" and row["name"] == "energy") or field in ("energy", "energySaved"):
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif field:
            self._attr_state_class = SensorStateClass.TOTAL

    @property
    def row(self):
        return find_attribute(self.room, self.part, self.capability, self.source_attribute)

    @property
    def device_class(self):
        unit = native_unit(self.row) or FIXED_UNITS.get((self.capability, self.source_attribute))
        return self._attr_device_class if self.field or unit else None

    @property
    def state_class(self):
        return getattr(self, "_attr_state_class", None) if self.device_class else None

    @property
    def native_unit_of_measurement(self):
        if self.field:
            return "W" if self.field == "power" else "kWh"
        return (native_unit(self.row) or FIXED_UNITS.get((self.capability, self.source_attribute))) if self.device_class else None

    @property
    def native_value(self):
        if sensitive_attribute(self.row):
            return None
        value = self.raw
        if self.field:
            value = finite_number(value.get(self.field)) if isinstance(value, dict) else None
            if value is not None and self.field != "power":
                if value < 0 and self.field in ("energy", "energySaved"):
                    return None
                return value / 1000
            if self.field == "power" and value is not None and "EHS" in (self.room.get("presentation_id") or ""):
                return value * 1000
            return value
        if self.device_class:
            return finite_number(value)
        if isinstance(value, (dict, list)):
            text = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
            return text if len(text) <= 255 else "Dato strutturato"
        if isinstance(value, str):
            return value if len(value) <= 255 else value[:252] + "…"
        return value

    @property
    def extra_state_attributes(self):
        attributes = super().extra_state_attributes
        if sensitive_attribute(self.row):
            return {**attributes, "published_value_redacted": True}
        value = self.raw
        if isinstance(value, (dict, list)) and not self.field:
            serialized = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
            if len(serialized) <= 4096:
                attributes["published_value"] = value
            else:
                attributes["published_value_size"] = len(serialized)
        if self.row.get("unit") and not self.native_unit_of_measurement:
            attributes["reported_unit"] = self.row["unit"]
        return attributes
