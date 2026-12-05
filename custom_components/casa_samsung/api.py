"""HTTP client for the authenticated Samsung session add-on."""
from __future__ import annotations

import asyncio
from urllib.parse import quote

import aiohttp
from yarl import URL


class ApiError(Exception):
    """The add-on cannot complete an operation."""


class PairingRequired(ApiError):
    """The add-on rejected this integration's credential."""


class SamsungLoginRequired(ApiError):
    """Samsung requires interactive sign-in in the add-on."""


class PairingPending(ApiError):
    """The user has not approved the pairing request yet."""


class CommandUncertain(ApiError):
    """A command's result is unknown. Retrying could execute it twice."""


def normalize_url(value: str) -> str:
    url = URL(value.strip())
    if url.scheme not in ("http", "https") or not url.host or url.user or url.password or url.query or url.fragment:
        raise ValueError("Invalid add-on address")
    if url.path not in ("", "/"):
        raise ValueError("Use the add-on base address")
    return str(url.with_path("")).rstrip("/")


class SamsungApi:
    def __init__(self, session: aiohttp.ClientSession, base_url: str, token: str = "") -> None:
        self.session = session
        self.base_url = normalize_url(base_url)
        self.token = token
        self.definitions: dict[str, dict] = {}

    async def request(self, method: str, path: str, body: dict | None = None, *, public: bool = False) -> dict:
        headers = {} if public else {"Authorization": "Bearer " + self.token}
        try:
            async with asyncio.timeout(90):
                async with self.session.request(method, self.base_url + path, json=body,
                                                headers=headers, allow_redirects=False) as response:
                    if response.status == 202:
                        raise PairingPending("Approva la richiesta nell’add-on.")
                    if response.status == 401:
                        raise PairingRequired("L’integrazione deve essere associata di nuovo all’add-on.")
                    if response.status == 409 and not public:
                        raise SamsungLoginRequired("Completa l’accesso Samsung nell’add-on.")
                    if response.status == 504:
                        raise CommandUncertain("Esito sconosciuto. Aggiorna lo stato prima di ripetere il comando.")
                    if response.status != 200:
                        detail = None
                        try:
                            payload = await response.json()
                            if isinstance(payload, dict) and isinstance(payload.get("error"), str):
                                detail = payload["error"][:300]
                        except (ValueError, aiohttp.ContentTypeError):
                            pass
                        raise ApiError(detail or f"L’add-on ha risposto HTTP {response.status}.")
                    data = await response.json()
                    if not isinstance(data, dict):
                        raise ApiError("Risposta dell’add-on illeggibile.")
                    return data
        except (aiohttp.ClientError, TimeoutError) as error:
            if method == "POST" and path.endswith("/commands"):
                raise CommandUncertain("Esito sconosciuto. Aggiorna lo stato prima di ripetere il comando.") from error
            raise ApiError("L’add-on Casa Samsung non è raggiungibile.") from error

    async def info(self) -> dict:
        return await self.request("GET", "/v1/info", public=True)

    async def locations(self) -> list[dict]:
        data = await self.request("GET", "/v1/locations")
        if not isinstance(data.get("locations"), list):
            raise ApiError("Elenco delle case illeggibile.")
        return data["locations"]

    async def rooms(self, location: str) -> dict:
        return await self.request("GET", "/v1/locations/" + quote(location, safe="") + "/devices")

    async def commands(self, device: str) -> list[dict]:
        data = await self.request("GET", "/v1/devices/" + quote(device, safe="") + "/commands")
        if not isinstance(data.get("commands"), list):
            raise ApiError("Catalogo dei comandi illeggibile.")
        self.definitions[device] = data.get("definition", {})
        return data["commands"]

    async def send(self, device: str, command_id: str, arguments: list) -> dict:
        return await self.request("POST", "/v1/devices/" + quote(device, safe="") + "/commands",
                                  {"command_id": command_id, "arguments": arguments})
