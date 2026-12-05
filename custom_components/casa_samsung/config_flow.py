"""Discover the add-on, authorize it in Ingress, sign in and choose a home."""
from __future__ import annotations

import asyncio
from time import monotonic

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_TOKEN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers import selector

from .api import ApiError, PairingPending, PairingRequired, SamsungApi, SamsungLoginRequired, normalize_url
from .const import (CONF_BASE_URL, CONF_BRIDGE_ID, CONF_LOCATION_ID, CONF_LOCATION_NAME,
                    CONF_LOGIN_PATH, DEFAULT_URL, DOMAIN)


class SamsungConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self.api = None
        self.info = None
        self.locations = []
        self.progress = None
        self.pairing = None
        self.reauth_entry = None

    def _existing(self):
        return {entry.data[CONF_BRIDGE_ID]: entry for entry in self._async_current_entries()
                if CONF_BRIDGE_ID in entry.data}

    async def async_step_user(self, user_input=None):
        existing = self._existing()
        if user_input and "bridge" in user_input:
            if user_input["bridge"] in existing:
                entry = existing[user_input["bridge"]]
                return await self.connect(entry.data[CONF_BASE_URL], entry.data[CONF_TOKEN])
            return await self.async_step_address()
        if existing:
            options = [{"value": key, "label": entry.data[CONF_BASE_URL]} for key, entry in existing.items()]
            options.append({"value": "new", "label": "Un altro add-on Casa Samsung"})
            return self.async_show_form(step_id="user", data_schema=vol.Schema({
                vol.Required("bridge", default=next(iter(existing))): selector.SelectSelector(
                    selector.SelectSelectorConfig(options=options))}))
        # Supervisor supplies the actual repository-prefixed hostname.
        try:
            from homeassistant.components.hassio import get_addons_info
            addons = get_addons_info(self.hass)
            matches = [(slug, info) for slug, info in addons.items()
                       if info and (slug.endswith("_casa_samsung") or slug == "casa_samsung")]
            running = [(slug, info) for slug, info in matches if info.get("state") in ("started", "running")]
            if len(running) == 1:
                matches = running
            if len(matches) == 1:
                slug, info = matches[0]
                host = info.get("hostname") or slug.replace("_", "-")
                return await self.connect("http://" + host + ":8099")
        except (ImportError, KeyError, RuntimeError, HomeAssistantError):
            pass
        return await self.async_step_addon()

    async def async_step_addon(self, user_input=None):
        if user_input is not None:
            if user_input.get("manual_address"):
                return await self.async_step_address()
            return await self.async_step_user()
        return self.async_show_form(step_id="addon", data_schema=vol.Schema({
            vol.Optional("manual_address", default=False): bool}))

    async def async_step_hassio(self, discovery_info):
        config = discovery_info.config
        host, port = config["host"], config.get("port", 8099)
        url = "http://" + host + ":" + str(port)
        return await self.connect(url)

    async def async_step_address(self, user_input=None):
        errors = {}
        if user_input:
            try:
                return await self.connect(normalize_url(user_input[CONF_BASE_URL]))
            except ValueError:
                errors["base"] = "invalid_address"
        return self.async_show_form(step_id="address", errors=errors,
            data_schema=vol.Schema({vol.Required(CONF_BASE_URL, default=DEFAULT_URL): str}))

    async def connect(self, base_url: str, token: str = ""):
        self.api = SamsungApi(async_get_clientsession(self.hass), base_url, token)
        try:
            self.info = await self.api.info()
        except ApiError:
            return self.async_show_form(step_id="addon", errors={"base": "cannot_connect"},
                data_schema=vol.Schema({vol.Optional("manual_address", default=False): bool}))
        if self.reauth_entry and self.info["id"] != self.reauth_entry.data[CONF_BRIDGE_ID]:
            return self.async_abort(reason="wrong_addon")
        if not token:
            entry = self._existing().get(self.info["id"])
            if entry:
                self.api.token = entry.data[CONF_TOKEN]
        try:
            await self.api.locations()
        except PairingRequired:
            return await self.async_step_pair()
        except SamsungLoginRequired:
            return await self.async_step_login()
        except ApiError:
            return self.async_abort(reason="cannot_connect")
        if self.reauth_entry:
            return await self.finish_reauth()
        return await self.async_step_location()

    def _login_url(self):
        return self.info.get("login_path", "/app/local_casa_samsung").replace("/hassio/ingress/", "/app/")

    async def async_step_pair(self, user_input=None):
        if self.progress is None:
            try:
                self.pairing = await self.api.request("POST", "/v1/pair/start", {"name": "Home Assistant"}, public=True)
            except ApiError:
                return self.async_abort(reason="pairing_failed")
            self.progress = self.hass.async_create_task(self.wait_pairing(), "Casa Samsung pairing")
        if not self.progress.done():
            return self.async_show_progress(step_id="pair", progress_action="pair",
                progress_task=self.progress, description_placeholders={
                    "code": self.pairing["code"], "login_url": self._login_url()})
        try:
            result = self.progress.result()
            self.api.token = result["token"]
        except (ApiError, TimeoutError, KeyError):
            return self.async_abort(reason="pairing_failed")
        self.progress = None
        return self.async_show_progress_done(next_step_id="login")

    async def wait_pairing(self):
        deadline = monotonic() + min(self.pairing.get("expires_in", 300), 300)
        while monotonic() < deadline:
            try:
                result = await self.api.request("GET", "/v1/pair/" + self.pairing["pairing_id"], public=True)
                if result["bridge_id"] != self.info["id"]:
                    raise ApiError("Identità dell’add-on diversa.")
                return result
            except PairingPending:
                await asyncio.sleep(2)
        raise TimeoutError

    async def async_step_login(self, user_input=None):
        if self.progress is None:
            self.progress = self.hass.async_create_task(self.wait_login(), "Casa Samsung login")
        if not self.progress.done():
            return self.async_show_progress(step_id="login", progress_action="login", progress_task=self.progress,
                description_placeholders={"login_url": self._login_url()})
        try:
            self.progress.result()
        except PairingRequired:
            self.progress = None
            return self.async_show_progress_done(next_step_id="pair")
        except (ApiError, TimeoutError):
            self.progress = None
            return self.async_show_progress_done(next_step_id="login_retry")
        self.progress = None
        if self.reauth_entry:
            await self.finish_reauth()
            return self.async_show_progress_done(next_step_id="reauth_done")
        return self.async_show_progress_done(next_step_id="location")

    async def wait_login(self):
        deadline = monotonic() + 900
        while monotonic() < deadline:
            try:
                async with asyncio.timeout(max(0, deadline - monotonic())):
                    data = await self.api.request("GET", "/v1/session")
                if data.get("authenticated") is True:
                    return
            except PairingRequired:
                raise
            except (ApiError, TimeoutError):
                pass
            await asyncio.sleep(min(3, max(0, deadline - monotonic())))
        raise TimeoutError

    async def async_step_login_retry(self, user_input=None):
        if user_input is not None:
            return await self.async_step_login()
        return self.async_show_form(step_id="login_retry", data_schema=vol.Schema({}),
                                   description_placeholders={"login_url": self._login_url()})

    async def async_step_location(self, user_input=None):
        try:
            self.locations = await self.api.locations()
        except PairingRequired:
            return await self.async_step_pair()
        except SamsungLoginRequired:
            return await self.async_step_login()
        except ApiError:
            return self.async_show_form(step_id="location_retry", data_schema=vol.Schema({}),
                                       errors={"base": "cannot_connect"})
        configured = {entry.data[CONF_LOCATION_ID] for entry in self._async_current_entries()
                      if entry.data.get(CONF_BRIDGE_ID) == self.info["id"]}
        choices = {row["id"]: row["name"] for row in self.locations if row["id"] not in configured}
        if not choices:
            return self.async_abort(reason="all_homes_configured")
        if user_input:
            location = user_input[CONF_LOCATION_ID]
            if location not in choices:
                return self.async_abort(reason="invalid_home")
            await self.async_set_unique_id(self.info["id"] + ":" + location)
            self._abort_if_unique_id_configured()
            return self.async_create_entry(title=choices[location], data={
                CONF_BASE_URL: self.api.base_url, CONF_TOKEN: self.api.token,
                CONF_BRIDGE_ID: self.info["id"], CONF_LOCATION_ID: location,
                CONF_LOCATION_NAME: choices[location], CONF_LOGIN_PATH: self._login_url()})
        return self.async_show_form(step_id="location", data_schema=vol.Schema({
            vol.Required(CONF_LOCATION_ID): selector.SelectSelector(selector.SelectSelectorConfig(
                options=[{"value": key, "label": name} for key, name in choices.items()]))}))

    async def async_step_location_retry(self, user_input=None):
        if user_input is not None:
            return await self.async_step_location()
        return self.async_show_form(step_id="location_retry", data_schema=vol.Schema({}))

    async def async_step_reauth(self, entry_data):
        self.reauth_entry = self._get_reauth_entry()
        return await self.connect(entry_data[CONF_BASE_URL], entry_data[CONF_TOKEN])

    async def finish_reauth(self):
        for entry in self._async_current_entries():
            if entry.data.get(CONF_BRIDGE_ID) == self.info["id"]:
                self.hass.config_entries.async_update_entry(entry, data={**entry.data,
                    CONF_BASE_URL: self.api.base_url, CONF_TOKEN: self.api.token, CONF_LOGIN_PATH: self._login_url()})
                await self.hass.config_entries.async_reload(entry.entry_id)
        return self.async_abort(reason="reauth_successful")

    async def async_step_reauth_done(self, user_input=None):
        return self.async_abort(reason="reauth_successful")
