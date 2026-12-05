"""Door, power and other binary states reported by Samsung devices."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.const import EntityCategory

from .entity import SamsungEntity, active_capability, metadata_attribute, sensitive_attribute, setup_entities
from .mapping import BINARY, binary_attribute


def binary_entities(coordinator, device_id, device):
    for row in device.get("attributes", []):
        if binary_attribute(row) and not sensitive_attribute(row) and active_capability(device, row["part"], row["cap"]):
            yield SamsungBinarySensor(coordinator, device_id, row)


async def async_setup_entry(hass, entry, async_add_entities):
    setup_entities(entry, async_add_entities, binary_entities)


class SamsungBinarySensor(SamsungEntity, BinarySensorEntity):
    def __init__(self, coordinator, device_id, row):
        super().__init__(coordinator, device_id, row["part"], row["cap"], row["name"])
        mapping = BINARY.get((row["cap"], row["name"]))
        self._attr_device_class = mapping[0] if mapping else None
        self._attr_entity_registry_enabled_default = not metadata_attribute(row)
        if not self._attr_entity_registry_enabled_default:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def is_on(self):
        value = self.raw
        if isinstance(value, bool):
            return value
        mapping = BINARY.get((self.capability, self.attribute))
        if mapping and isinstance(value, (str, int, float)):
            if value in mapping[1]:
                return True
            if value in mapping[2]:
                return False
        return None
