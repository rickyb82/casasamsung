"""Use the Samsung website in this add-on's own interactive browser."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urljoin, urlsplit

from playwright.async_api import async_playwright

LOGGER = logging.getLogger(__name__)
ORIGIN = "https://my.smartthings.com"
ROOT = "/advanced/cupcake-api/api/"


class SessionRequired(Exception):
    """The Samsung website requires an interactive sign-in."""


class WebsiteError(Exception):
    """The website or browser could not complete a request."""


class CommandUncertain(WebsiteError):
    """A command may have reached Samsung and must not be repeated."""


def atomic_json(path: Path, value: object) -> None:
    """Create a private file and atomically replace the previous snapshot."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".casa-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(value, handle, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def samsung_cookie(cookie: dict) -> bool:
    domain = cookie.get("domain", "").lstrip(".").lower()
    return any(domain == site or domain.endswith("." + site)
               for site in ("samsung.com", "smartthings.com"))


class SamsungBrowser:
    def __init__(self, data_dir: Path, endpoint: str) -> None:
        self.data_dir = data_dir
        self.endpoint = endpoint
        self.lock = asyncio.Lock()
        self.context = None
        self.page = None
        self.playwright = None
        self.authenticated = False
        self.capabilities: dict[str, dict] = {}
        self.command_cache: dict[str, list[dict]] = {}
        self.definitions: dict[str, dict] = {}
        self._session_file = data_dir / "session.json"
        self._cookie_task = None

    async def start(self) -> None:
        self.playwright = await async_playwright().start()
        browser = None
        for _ in range(60):
            try:
                browser = await self.playwright.chromium.connect_over_cdp(self.endpoint)
                break
            except Exception:
                await asyncio.sleep(0.5)
        if browser is None:
            raise WebsiteError("Il browser Samsung non è disponibile.")
        self.context = browser.contexts[0]
        if self._session_file.exists():
            try:
                saved = json.loads(self._session_file.read_text())
                existing = {(c["domain"], c["path"], c["name"])
                            for c in await self.context.cookies()}
                cookies = [c for c in saved if samsung_cookie(c)
                           and (c.get("expires", -1) <= 0 or c["expires"] > time.time())
                           and (c["domain"], c["path"], c["name"]) not in existing]
                if cookies:
                    await self.context.add_cookies(cookies)
            except (ValueError, KeyError, TypeError):
                LOGGER.warning("Archivio della sessione illeggibile. Occorre un nuovo accesso.")
        self.page = self.context.pages[0] if self.context.pages else await self.context.new_page()
        try:
            await self.page.goto(ORIGIN + "/advanced", wait_until="domcontentloaded", timeout=45000)
        except Exception:
            LOGGER.warning("Pagina Samsung non ancora raggiungibile.")
        self._cookie_task = asyncio.create_task(self._save_loop())

    async def close(self) -> None:
        if self._cookie_task:
            self._cookie_task.cancel()
            await asyncio.gather(self._cookie_task, return_exceptions=True)
        if self.context:
            try:
                await self.persist()
            except Exception:
                LOGGER.warning("Salvataggio della sessione alla chiusura non riuscito.")
        if self.playwright:
            await self.playwright.stop()

    async def persist(self) -> None:
        cookies = [c for c in await self.context.cookies() if samsung_cookie(c)]
        atomic_json(self._session_file, cookies)

    async def _save_loop(self) -> None:
        while True:
            await asyncio.sleep(5)
            try:
                await self.persist()
            except Exception:
                LOGGER.warning("Salvataggio locale della sessione non riuscito.")

    async def open_login(self) -> None:
        async with self.lock:
            try:
                await self.page.goto(ORIGIN + "/advanced", wait_until="domcontentloaded", timeout=45000)
            except Exception as error:
                raise WebsiteError("Apertura del sito Samsung non riuscita.") from error

    def _check_origin(self) -> None:
        if not self.page or urlsplit(self.page.url).netloc != "my.smartthings.com":
            self.authenticated = False
            raise SessionRequired("Apri Accesso Samsung nell’add-on e completa l’accesso.")

    async def _request(self, path: str, body: dict | None = None) -> dict:
        self._check_origin()
        try:
            result = await self.page.evaluate(
                """async ({path,body}) => {
                  const headers = {'Accept':'application/vnd.smartthings+json;v=1'};
                  if (body !== null) {
                    const home = await fetch('/advanced',{credentials:'same-origin',cache:'no-store',redirect:'manual',signal:AbortSignal.timeout(25000)});
                    if (home.status === 401 || home.type === 'opaqueredirect') return {login:true};
                    const html = await home.text();
                    const token = html.match(/(?:"csrfToken"|'csrfToken'|csrfToken)\\s*:\\s*["']([^"']+)["']/);
                    if (!home.ok || !token) return {error:'Parametro CSRF del sito assente.'};
                    headers['Content-Type']='application/json';
                    headers['CSRF-Token']=token[1];
                  }
                  const response = await fetch(path,{
                    method:body === null ? 'GET' : 'POST', credentials:'same-origin',cache:'no-store',
                    headers, body:body === null ? undefined : JSON.stringify(body),
                    redirect:'manual',signal:AbortSignal.timeout(25000)
                  });
                  if (response.status === 401 || response.type === 'opaqueredirect') return {login:true};
                  if (!response.ok) return {error:'Samsung HTTP '+response.status};
                  if (!(response.headers.get('content-type')||'').includes('json')) return {error:'Formato della risposta Samsung inatteso.'};
                  return {data:await response.json()};
                }""", {"path": path, "body": body})
        except Exception as error:
            if body is not None:
                raise CommandUncertain("Esito sconosciuto. Rileggi lo stato prima di ripetere il comando.") from error
            raise WebsiteError("Il sito Samsung non ha completato la lettura.") from error
        if result.get("login"):
            self.authenticated = False
            raise SessionRequired("Samsung richiede un nuovo accesso nell’add-on.")
        if result.get("error"):
            raise WebsiteError(result["error"])
        self.authenticated = True
        return result["data"]

    async def _items(self, path: str) -> list[dict]:
        items = []
        visited = set()
        while path:
            if path in visited:
                raise WebsiteError("Paginazione circolare del sito Samsung.")
            visited.add(path)
            response = await self._request(path)
            if not isinstance(response, dict) or not isinstance(response.get("items"), list):
                raise WebsiteError("Elenco Samsung illeggibile.")
            items.extend(response["items"])
            links = response.get("_links") or {}
            next_page = links.get("next") if isinstance(links, dict) else None
            if next_page is not None and not isinstance(next_page, dict):
                raise WebsiteError("Paginazione Samsung illeggibile.")
            link = (next_page or {}).get("href")
            current_path = path
            path = None
            if link:
                if not isinstance(link, str):
                    raise WebsiteError("Indirizzo di paginazione inatteso.")
                url = urlsplit(urljoin(ORIGIN + current_path, link))
                if url.netloc and url.netloc not in ("my.smartthings.com", "api.smartthings.com"):
                    raise WebsiteError("Indirizzo di paginazione inatteso.")
                suffix = url.path.removeprefix("/advanced/cupcake-api/api/").removeprefix("/v1/").lstrip("/")
                path = ROOT + suffix + ("?" + url.query if url.query else "")
        return items

    async def session(self) -> bool:
        async with self.lock:
            try:
                await self._request(ROOT + "locations")
                await self.persist()
            except SessionRequired:
                return False
            return True

    async def locations(self) -> list[dict]:
        async with self.lock:
            locations = await self._items(ROOT + "locations")
            await self.persist()
            return [{"id": row["locationId"], "name": row.get("name", row["locationId"])}
                    for row in locations]

    async def rooms(self, location: str) -> dict:
        async with self.lock:
            devices = await self._items(ROOT + "devices?locationId=" + quote(location, safe=""))
            room_rows = await self._items(ROOT + "locations/" + quote(location, safe="") + "/rooms")
            room_names = {row["roomId"]: row.get("name", "") for row in room_rows}
            result = []
            for device in devices:
                if device.get("locationId") != location:
                    continue
                device_id = device["deviceId"]
                if self.definitions.get(device_id, {}).get("components") != device.get("components"):
                    self.command_cache.pop(device_id, None)
                row = {"id": device_id, "name": device.get("label") or device.get("name") or device_id,
                       "room_name": room_names.get(device.get("roomId"), ""),
                       "components": device.get("components", []),
                       "model": device.get("modelNumber") or (device.get("ocf") or {}).get("modelNumber"),
                       "manufacturer": device.get("manufacturerName") or (device.get("ocf") or {}).get("manufacturerName"),
                       "presentation_id": device.get("presentationId"),
                       "available": False, "attributes": []}
                try:
                    status = await self._request(ROOT + "devices/" + quote(device_id, safe="") + "/status")
                    row["attributes"] = attributes(status)
                    health = await self._request(ROOT + "devices/" + quote(device_id, safe="") + "/health")
                    row["available"] = health.get("state") == "ONLINE" and bool(row["attributes"])
                except SessionRequired:
                    raise
                except WebsiteError:
                    pass
                result.append(row)
            await self.persist()
            return {"fetched_at": datetime.now(timezone.utc).isoformat(), "rooms": result}

    async def _commands(self, device_id: str) -> list[dict]:
        if device_id in self.command_cache:
            return self.command_cache[device_id]
        device = await self._request(ROOT + "devices/" + quote(device_id, safe=""))
        commands = []
        schemas = {}
        unresolved = []
        for part in device.get("components") or []:
            for cap in part.get("capabilities") or []:
                key = cap["id"] + "/" + str(cap["version"])
                if key not in self.capabilities:
                    try:
                        self.capabilities[key] = await self._request(ROOT + "capabilities/" + quote(cap["id"], safe="") + "/" + str(cap["version"]))
                    except SessionRequired:
                        raise
                    except WebsiteError:
                        unresolved.append(key)
                        continue
                schemas[key] = self.capabilities[key]
                for command_key, command in self.capabilities[key].get("commands", {}).items():
                    commands.append({"id": "/".join([part["id"], cap["id"], command_key]),
                                     "part": part["id"], "capability": cap["id"],
                                     "name": command.get("name", command_key),
                                     "arguments": command.get("arguments", [])})
        if not unresolved:
            self.command_cache[device_id] = commands
        self.definitions[device_id] = {"components": device.get("components", []), "capabilities": schemas,
                                       "unresolved_capabilities": unresolved}
        return commands

    async def commands(self, device_id: str) -> list[dict]:
        async with self.lock:
            return await self._commands(device_id)

    async def send(self, device_id: str, command_id: str, arguments: list) -> dict:
        async with self.lock:
            commands = await self._commands(device_id)
            command = next((row for row in commands if row["id"] == command_id), None)
            if command is None:
                raise WebsiteError("Comando assente dal catalogo del dispositivo.")
            body = {"commands": [{"component": command["part"], "capability": command["capability"],
                                  "command": command["name"], "arguments": arguments}]}
            result = await self._request(ROOT + "devices/" + quote(device_id, safe="") + "/commands", body)
            rows = result.get("results")
            if not isinstance(rows, list) or not rows:
                raise CommandUncertain("Samsung ha risposto senza un esito. Verifica lo stato prima di riprovare.")
            statuses = [str(row.get("status", "UNKNOWN")).upper() for row in rows]
            if any(status in ("FAILED", "REJECTED", "ERROR") for status in statuses):
                raise WebsiteError("Samsung ha rifiutato il comando. Verifica lo stato prima di riprovare.")
            if any(status not in ("COMPLETED", "ACCEPTED", "PENDING") for status in statuses):
                raise CommandUncertain("Esito del comando sconosciuto. Verifica lo stato prima di riprovare.")
            receipt = ", ".join(statuses)
            try:
                await self.persist()
            except OSError:
                LOGGER.warning("Comando ricevuto da Samsung, salvataggio della sessione non riuscito.")
            return {"receipt": receipt, "results": rows}


def attributes(status: dict) -> list[dict]:
    rows = []
    for part, caps in status.get("components", {}).items():
        for capability, entries in caps.items():
            for name, attr in entries.items():
                if not isinstance(attr, dict) or "value" not in attr:
                    continue
                value = attr["value"]
                text = "" if value is None else (json.dumps(value, separators=(",", ":"))
                       if isinstance(value, (dict, list, bool)) else str(value))
                if text and attr.get("unit"):
                    text += " " + attr["unit"]
                rows.append({"part": part, "cap": capability, "name": name,
                             "value": text, "raw_value": value, "unit": attr.get("unit"),
                             "time": attr.get("timestamp", "")})
    return rows
