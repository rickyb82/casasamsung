"""Samsung website session managed inside Home Assistant."""
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_TOKEN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import config_validation as cv, service
from homeassistant.core import SupportsResponse
import voluptuous as vol

from .api import SamsungApi
from .const import CONF_BASE_URL, DOMAIN
from .coordinator import SamsungCoordinator

PLATFORMS = [Platform.CLIMATE, Platform.SENSOR, Platform.BINARY_SENSOR,
             Platform.SWITCH, Platform.NUMBER, Platform.SELECT, Platform.BUTTON]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    api = SamsungApi(async_get_clientsession(hass), entry.data[CONF_BASE_URL], entry.data[CONF_TOKEN])
    coordinator = SamsungCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    entities = hass.data.setdefault(DOMAIN, {})
    if not hass.services.has_service(DOMAIN, "send_command"):
        service.async_register_entity_service(hass, DOMAIN, "send_command", entities=entities,
            func="async_send_command", job_type=None, required_features=None,
            schema={vol.Required("command_id"): cv.string, vol.Optional("arguments", default=[]): list})
        service.async_register_entity_service(hass, DOMAIN, "get_commands", entities=entities,
            func="async_get_commands", job_type=None, required_features=None, schema={},
            supports_response=SupportsResponse.ONLY)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
