"""Fetch one Samsung home and report genuine sign-in failures."""
from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import ApiError, PairingRequired, SamsungApi, SamsungLoginRequired
from .const import CONF_BRIDGE_ID, CONF_LOCATION_ID, CONF_LOGIN_PATH, DOMAIN, SCAN_INTERVAL

LOGGER = logging.getLogger(__name__)


class SamsungCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: SamsungApi) -> None:
        super().__init__(hass, LOGGER, name=entry.title, config_entry=entry,
                         update_interval=timedelta(seconds=SCAN_INTERVAL))
        self.entry = entry
        self.api = api
        self.commands: dict[str, list[dict]] = {}
        self.definitions = api.definitions
        self.fetched_at = None
        self._login_reported = False
        self.notification_id = DOMAIN + "_login_" + entry.data[CONF_BRIDGE_ID]

    def report_login(self) -> None:
        if self._login_reported:
            return
        self._login_reported = True
        path = self.entry.data.get(CONF_LOGIN_PATH, "/app/local_casa_samsung")
        path = path.replace("/hassio/ingress/", "/app/")
        persistent_notification.async_create(
            self.hass,
            "Samsung richiede un nuovo accesso. Apri [Accesso Samsung](" + path +
            "), completa il login e torna alla configurazione dell’integrazione. La sessione verrà salvata nell’add-on.",
            title="Casa Samsung · accesso richiesto", notification_id=self.notification_id)
        self.entry.async_start_reauth(self.hass)

    async def _async_update_data(self) -> dict:
        try:
            response = await self.api.rooms(self.entry.data[CONF_LOCATION_ID])
            if not isinstance(response.get("rooms"), list) or not response.get("fetched_at"):
                raise ApiError("La risposta non contiene una lettura aggiornata delle stanze.")
            rooms = {room["id"]: room for room in response["rooms"]}
            for room_id in rooms:
                definition = self.definitions.get(room_id, {})
                changed = definition.get("components") != rooms[room_id].get("components")
                if room_id not in self.commands or changed or definition.get("unresolved_capabilities"):
                    try:
                        self.commands[room_id] = await self.api.commands(room_id)
                    except (SamsungLoginRequired, PairingRequired):
                        raise
                    except ApiError:
                        self.commands.pop(room_id, None)
            self.fetched_at = response["fetched_at"]
            if self._login_reported:
                persistent_notification.async_dismiss(self.hass, self.notification_id)
                self._login_reported = False
            return rooms
        except SamsungLoginRequired as error:
            self.report_login()
            raise UpdateFailed(str(error)) from error
        except PairingRequired as error:
            raise ConfigEntryAuthFailed(str(error)) from error
        except (ApiError, KeyError, TypeError) as error:
            raise UpdateFailed(str(error)) from error
