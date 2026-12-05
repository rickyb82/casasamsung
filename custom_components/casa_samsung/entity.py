"""Shared device identity, attribute lookup and command execution."""
from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlsplit

from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import ApiError, SamsungLoginRequired
from .const import CONF_LOCATION_ID, DOMAIN
from .coordinator import SamsungCoordinator

COMPONENT_NAMES = {"cooler": "Frigorifero", "freezer": "Congelatore", "cvroom": "Vano convertibile", "onedoor": "Vano"}
ATTRIBUTE_NAMES = {"temperature": "Temperatura", "coolingSetpoint": "Temperatura impostata",
                   "refrigerationSetpoint": "Temperatura impostata", "contact": "Porta",
                   "power": "Potenza", "energy": "Energia", "humidity": "Umidità",
                   "switch": "Alimentazione", "battery": "Batteria"}


def humanize(value: str) -> str:
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", value.replace("_", " ")).capitalize()


def is_climate(device: dict) -> bool:
    caps = {cap["id"] for part in device.get("components") or [] for cap in part.get("capabilities") or []
            if active_capability(device, part["id"], cap["id"])}
    caps.update(row["cap"] for row in device.get("attributes", []) if active_capability(device, row["part"], row["cap"]))
    return bool(caps.intersection({"airConditionerMode", "thermostatMode"}))


def raw_value(row: dict):
    if "raw_value" in row:
        return row["raw_value"]
    value = row.get("value")
    if not value:
        return None
    try:
        return json.loads(value)
    except (ValueError, TypeError):
        return value


def find_attribute(device: dict, part: str, capability: str, attribute: str) -> dict:
    return next((row for row in device.get("attributes", []) if row["part"] == part
                 and row["cap"] == capability and row["name"] == attribute), {})


def active_capability(device, part, capability):
    disabled_parts = raw_value(find_attribute(device, "main", "custom.disabledComponents", "disabledComponents"))
    if isinstance(disabled_parts, list) and part in disabled_parts:
        return False
    disabled_caps = raw_value(find_attribute(device, part, "custom.disabledCapabilities", "disabledCapabilities"))
    return not isinstance(disabled_caps, list) or capability not in disabled_caps


def command_available(device, command):
    if not active_capability(device, command["part"], command["capability"]):
        return False
    unavailable = raw_value(find_attribute(device, command["part"], "samsungce.unavailableCapabilities", "unavailableCommands"))
    if isinstance(unavailable, list):
        for item in unavailable:
            if isinstance(item, str) and item in (command["id"], command["name"], command["capability"] + "." + command["name"]):
                return False
            if isinstance(item, dict) and item.get("capability") == command["capability"]:
                if item.get("command") == command["name"] or command["name"] in (item.get("commands") or []):
                    return False
    return True


def metadata_attribute(row: dict) -> bool:
    name = row["name"].lower()
    return (sensitive_attribute(row) or raw_value(row) is None or name.startswith(("supported", "available", "minimum", "maximum"))
            or name.endswith(("range", "version", "id")) or "private" in row["cap"].lower()
            or row["cap"] == "ocf" or "identification" in row["cap"].lower()
            or "driverversion" in row["cap"].lower() or "softwareversion" in row["cap"].lower()
            or isinstance(raw_value(row), (dict, list)))


def sensitive_attribute(row):
    capability = row.get("cap", "").lower()
    if any(word in capability for word in ("private", "wificonnection", "viewinside", "foodlist")) or capability == "execute":
        return True
    sensitive_keys = ("token", "password", "secret", "privatekey", "credential", "authorization")
    if any(word in row.get("name", "").lower() for word in sensitive_keys):
        return True

    def contains_secret(value):
        if isinstance(value, dict):
            return any(any(word in str(key).lower() for word in sensitive_keys) or contains_secret(item)
                       for key, item in value.items())
        if isinstance(value, list):
            return any(contains_secret(item) for item in value)
        if isinstance(value, str) and value.startswith(("http://", "https://")):
            try:
                url = urlsplit(value)
            except ValueError:
                return True
            return bool(url.username or url.password or any(
                any(word in key.lower() for word in (*sensitive_keys, "signature", "x-amz-"))
                for key in parse_qs(url.query)))
        return False
    return contains_secret(raw_value(row))


@callback
def setup_entities(entry, async_add_entities, factory):
    coordinator = entry.runtime_data
    known = set()

    @callback
    def discover():
        entities = []
        for device_id, device in (coordinator.data or {}).items():
            for entity in factory(coordinator, device_id, device):
                if entity.unique_id not in known:
                    known.add(entity.unique_id)
                    entities.append(entity)
        if entities:
            async_add_entities(entities)

    discover()
    entry.async_on_unload(coordinator.async_add_listener(discover))


class SamsungEntity(CoordinatorEntity[SamsungCoordinator]):
    _attr_has_entity_name = True

    def __init__(self, coordinator, device_id, part="main", capability="device", attribute="state", *, name=None):
        super().__init__(coordinator)
        self.room_id = device_id
        self.part = part
        self.capability = capability
        self.attribute = attribute
        location = coordinator.entry.data[CONF_LOCATION_ID]
        self._attr_unique_id = ":".join([location, device_id, part, capability, attribute])
        device = coordinator.data[device_id]
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, device_id)},
            name=device["name"], manufacturer=device.get("manufacturer"), model=device.get("model"),
            suggested_area=device.get("room_name") or None)
        if name is None:
            name = ATTRIBUTE_NAMES.get(attribute, humanize(attribute))
        component = COMPONENT_NAMES.get(part, humanize(part))
        self._attr_name = name if part == "main" else component + " · " + name
        self.last_receipt = None

    @property
    def room(self) -> dict:
        return (self.coordinator.data or {}).get(self.room_id, {})

    @property
    def row(self) -> dict:
        return find_attribute(self.room, self.part, self.capability, self.attribute)

    @property
    def raw(self):
        return raw_value(self.row)

    def value(self, capability, attribute, part="main"):
        return find_attribute(self.room, part, capability, attribute).get("value")

    @property
    def available(self):
        return (super().available and self.room.get("available") is True
                and active_capability(self.room, self.part, self.capability))

    @property
    def catalog(self):
        return self.coordinator.commands.get(self.room_id, [])

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self.hass.data.setdefault(DOMAIN, {})[self.entity_id] = self

    async def async_will_remove_from_hass(self):
        self.hass.data.get(DOMAIN, {}).pop(self.entity_id, None)
        await super().async_will_remove_from_hass()

    async def async_get_commands(self):
        return {"commands": [{**row, "available": command_available(self.room, row)} for row in self.catalog]}

    async def async_send_command(self, command_id, arguments):
        command = next((row for row in self.catalog if row["id"] == command_id), None)
        if command is None:
            raise HomeAssistantError("Usa l’azione Casa Samsung: Leggi il catalogo dei comandi per scegliere il comando.")
        if not command_available(self.room, command):
            raise HomeAssistantError("Samsung segnala questo comando come non disponibile sul dispositivo.")
        try:
            receipt = await self.coordinator.api.send(self.room_id, command_id, arguments)
            self.last_receipt = receipt.get("receipt")
        except SamsungLoginRequired as error:
            self.coordinator.report_login()
            raise HomeAssistantError(str(error)) from error
        except ApiError as error:
            raise HomeAssistantError(str(error)) from error
        finally:
            await self.coordinator.async_request_refresh()

    @property
    def extra_state_attributes(self):
        return {"component": self.part, "capability": self.capability, "attribute": self.attribute,
                "measured_at": self.row.get("time"),
                "last_command_receipt": self.last_receipt,
                "transport": "smartthings_web", "requires_internet": True}
