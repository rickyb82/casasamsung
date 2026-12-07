"""Use the Samsung website in this add-on's own interactive browser."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
import time
import re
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
        self.recovery_state = "idle"
        self.recovery_reason = None
        self._recovery_task = None
        self._last_recovery = float("-inf")
        self._recovery_temporary = False
        self._manual_until = 0.0
        self._manual_required = False
        self._credentials_file = data_dir / "credentials.json"
        self._credentials = {}
        if self._credentials_file.exists():
            try:
                saved = json.loads(self._credentials_file.read_text())
                if isinstance(saved, dict) and isinstance(saved.get("email"), str) and isinstance(saved.get("password"), str):
                    self._credentials = saved
                    # Older releases persisted navigation/timeouts as permanent blocks.
                    # Only an actual challenge or rejected password requires the user.
                    if saved.get("blocked") == "interaction_required":
                        saved.pop("blocked")
                        atomic_json(self._credentials_file, saved)
            except (OSError, ValueError):
                LOGGER.warning("Configurazione dell’accesso automatico illeggibile.")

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
        await self.select_valid_page()
        try:
            await self.page.goto(ORIGIN + "/advanced", wait_until="domcontentloaded", timeout=45000)
        except Exception:
            LOGGER.warning("Pagina Samsung non ancora raggiungibile.")
        self._cookie_task = asyncio.create_task(self._save_loop())

    async def close(self) -> None:
        if self._recovery_task:
            self._recovery_task.cancel()
            await asyncio.gather(self._recovery_task, return_exceptions=True)
        if self._cookie_task:
            self._cookie_task.cancel()
            await asyncio.gather(self._cookie_task, return_exceptions=True)
        if self.playwright:
            await self.playwright.stop()

    async def persist(self) -> None:
        if not self.authenticated:
            return
        cookies = [c for c in await self.context.cookies() if samsung_cookie(c)]
        if cookies:
            atomic_json(self._session_file, cookies)

    async def _save_loop(self) -> None:
        while True:
            await asyncio.sleep(30)
            try:
                await self.session()
            except Exception:
                LOGGER.info("Verifica periodica della sessione rinviata.")

    async def select_valid_page(self):
        pages = [page for page in self.context.pages if not page.is_closed()]
        own = [page for page in pages if urlsplit(page.url).scheme == "https" and urlsplit(page.url).hostname == "my.smartthings.com"]
        login = [page for page in pages if urlsplit(page.url).scheme == "https" and urlsplit(page.url).hostname in ("account.samsung.com", "account.smartthings.com")]
        if own:
            self.page = own[-1]
        elif login:
            self.page = self.page if self.page in login else login[-1]
        elif self.page not in pages:
            self.page = pages[-1] if pages else await self.context.new_page()
        return self.page

    def credentials_status(self) -> dict:
        email = self._credentials.get("email", "")
        local, _, domain = email.partition("@")
        return {"configured": bool(email and self._credentials.get("password")),
                "email": (local[:1] + "***@" + domain) if domain else "",
                "blocked": self._credentials.get("blocked"),
                "enabled": bool(self._credentials.get("enabled", True))}

    async def save_credentials(self, email: str, password: str) -> None:
        email = email.strip()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) or len(email) > 320:
            raise ValueError("Indirizzo email non valido.")
        if not password or len(password) > 1024:
            raise ValueError("Password non valida.")
        async with self.lock:
            saved = {"email": email, "password": password, "enabled": True}
            atomic_json(self._credentials_file, saved)
            self._credentials = saved
            self._manual_required = False
            self._manual_until = 0
            self._last_recovery = float("-inf")
            self.recovery_state = "idle"
            self.recovery_reason = None

    async def clear_credentials(self) -> None:
        async with self.lock:
            self._credentials_file.unlink(missing_ok=True)
            self._credentials = {}

    def _block_credentials(self, reason: str) -> None:
        self.recovery_state = "waiting_for_user"
        self.recovery_reason = reason
        self._manual_required = True
        if self._credentials:
            self._credentials["blocked"] = reason
            atomic_json(self._credentials_file, self._credentials)
        LOGGER.info("Accesso automatico sospeso: %s", reason)

    def _defer_recovery(self, reason: str) -> None:
        self.recovery_state = "retry_pending"
        self.recovery_reason = reason
        self._manual_required = False
        LOGGER.info("Recupero accesso rinviato: %s", reason)

    def _begin_login_attempt(self) -> bool:
        now = time.time()
        attempts = [stamp for stamp in self._credentials.get("attempts", [])
                    if isinstance(stamp, (int, float)) and now - 3600 < stamp <= now]
        if now - self._credentials.get("last_attempt", 0) < 300 or len(attempts) >= 3:
            self._defer_recovery("login_cooldown")
            return False
        # Persist before the first form interaction, including across restarts.
        self._credentials["attempts"] = [*attempts, now]
        self._credentials["last_attempt"] = now
        atomic_json(self._credentials_file, self._credentials)
        LOGGER.info("Avviato un tentativo di accesso automatico Samsung.")
        return True

    async def _recover_session(self) -> bool:
        # Public operations hold self.lock; the task must never acquire it again.
        if self._recovery_task and not self._recovery_task.done():
            return await asyncio.shield(self._recovery_task)
        if self._manual_required or time.monotonic() < self._manual_until:
            self.recovery_state = "waiting_for_user"
            return False
        if time.monotonic() - self._last_recovery < 300:
            if self._recovery_temporary:
                raise WebsiteError("Ripristino della sessione rinviato: sito Samsung non raggiungibile.")
            return False
        self._last_recovery = time.monotonic()
        self._recovery_temporary = False
        self._recovery_task = asyncio.create_task(self._run_recovery())
        try:
            return await asyncio.shield(self._recovery_task)
        except WebsiteError:
            self._recovery_temporary = True
            self.recovery_state = "temporarily_unavailable"
            raise

    async def _login_observation(self, page) -> str:
        # Inspect visible UI only. Never return page text or form values.
        return await page.evaluate("""() => {
          const visible=e=>!!e && getComputedStyle(e).visibility!=='hidden' && getComputedStyle(e).display!=='none' && !!(e.offsetWidth||e.offsetHeight||e.getClientRects().length);
          const inView=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&r.bottom>0&&r.right>0&&r.top<innerHeight&&r.left<innerWidth;};
          const text=(document.body?.innerText||'').toLowerCase();
          if (location.pathname.startsWith('/api/auths/') && /the key is invalid/.test(text)) return 'expired_flow';
          if ([...document.querySelectorAll('iframe')].some(e=>visible(e)&&inView(e)&&/recaptcha.*(?:bframe|challenge)|hcaptcha.*challenge/i.test(e.src))) return 'captcha';
          if ([...document.querySelectorAll('input[autocomplete="one-time-code"],input[name*="otp" i],input[id*="verificationCode" i]')].some(visible) || /two-step verification|two-factor authentication|verifica in due passaggi|verifica in due fasi|codice di verifica|verification code|approv[ae].*(?:telefono|phone)/.test(text)) return 'verification';
          if (/incorrect password|password is incorrect|password non corretta|password errata|id or password.*incorrect|email.*password.*(?:invalid|not match)/.test(text)) return 'incorrect_password';
          if ([...document.querySelectorAll('input[type="password"]')].some(visible)) return 'password';
          if ([...document.querySelectorAll('input[type="email"],input[autocomplete="username"],input[name="loginId"],input[id="iptLgnPlnID"],input[id="account"]')].some(visible)) return 'email';
          return 'unknown';
        }""")

    async def _fill_credentials(self, page) -> bool:
        saved = self._credentials
        if not saved.get("email") or not saved.get("password") or not saved.get("enabled", True):
            return False
        if saved.get("blocked"):
            self._block_credentials(saved["blocked"])
            return False
        email_sent = password_sent = False
        attempt_started = False
        for _ in range(25):
            if self._manual_required or time.monotonic() < self._manual_until:
                return False
            if page.is_closed():
                return False
            host = urlsplit(page.url).hostname
            if urlsplit(page.url).scheme == "https" and host == "my.smartthings.com":
                return True
            if urlsplit(page.url).scheme != "https" or host != "account.samsung.com":
                await asyncio.sleep(1)
                continue
            observed = await self._login_observation(page)
            if observed in ("captcha", "verification", "incorrect_password"):
                self._block_credentials(observed)
                return False
            if observed == "expired_flow":
                self._defer_recovery("expired_login_flow")
                return False
            if observed in ("email", "password") and not attempt_started:
                if not self._begin_login_attempt():
                    return False
                attempt_started = True
            if observed == "email" and not email_sent:
                field = page.locator('input[type="email"]:visible,input[autocomplete="username"]:visible,input[name="loginId"]:visible,input[id="iptLgnPlnID"]:visible,input[id="account"]:visible').first
                await field.fill(saved["email"], timeout=5000)
                email_sent = True
                # Samsung can display email and password on the same form.
                if await page.locator('input[type="password"]:visible').count():
                    continue
                button = page.get_by_role("button", name=re.compile(r"^(next|avanti|successivo|continua|continue)$", re.I)).first
                await button.click(timeout=5000)
            elif observed == "password" and not password_sent:
                email_field = page.locator('input[type="email"]:visible,input[autocomplete="username"]:visible,input[name="loginId"]:visible,input[id="iptLgnPlnID"]:visible,input[id="account"]:visible')
                if await email_field.count() and not email_sent:
                    await email_field.first.fill(saved["email"], timeout=5000)
                    email_sent = True
                await page.locator('input[type="password"]:visible').first.fill(saved["password"], timeout=5000)
                password_sent = True
                button = page.get_by_role("button", name=re.compile(r"^(sign in|log in|login|accedi|accedere)$", re.I)).first
                await button.click(timeout=5000)
            await asyncio.sleep(1)
        if password_sent:
            self._defer_recovery("login_not_completed")
        return False

    async def _run_recovery(self) -> bool:
        self.recovery_state = "recovering"
        self.recovery_reason = None
        try:
            # A Samsung /api/auths/.../url key can expire while the browser is idle.
            # Start a new website flow once; never replay a submitted form here.
            for flow_attempt in range(2):
                await self.select_valid_page()
                await self.page.goto(ORIGIN + "/advanced", wait_until="domcontentloaded", timeout=30000)
                # Give Samsung SSO its redirects before considering credentials.
                for _ in range(12):
                    await self.select_valid_page()
                    if urlsplit(self.page.url).hostname == "my.smartthings.com":
                        try:
                            await self._request_once(ROOT + "locations")
                            await self.persist()
                            return True
                        except SessionRequired:
                            pass
                    if urlsplit(self.page.url).hostname == "account.samsung.com":
                        break
                    await asyncio.sleep(1)
                login_pages = [p for p in self.context.pages if not p.is_closed()
                               and urlsplit(p.url).hostname == "account.samsung.com"]
                if login_pages:
                    self.page = login_pages[-1]
                    try:
                        await self._fill_credentials(self.page)
                    except Exception:
                        self._defer_recovery("login_page_unavailable")
                        raise WebsiteError("Pagina Samsung temporaneamente non disponibile; il recupero sarà riprovato.") from None
                    await self.select_valid_page()
                    try:
                        await self._request_once(ROOT + "locations")
                        await self.persist()
                        return True
                    except SessionRequired:
                        pass
                if self.recovery_reason == "expired_login_flow" and flow_attempt == 0:
                    continue
                break
            if self._credentials.get("blocked"):
                self._block_credentials(self._credentials["blocked"])
            elif self._credentials.get("email") and self._credentials.get("password"):
                self._defer_recovery(self.recovery_reason or "login_not_completed")
            else:
                self.recovery_state = "waiting_for_user"
                self.recovery_reason = "login_required"
                self._manual_required = True
            return False
        except WebsiteError:
            raise
        except Exception as error:
            raise WebsiteError("Ripristino automatico temporaneamente non disponibile.") from error

    async def open_login(self) -> None:
        self._manual_until = time.monotonic() + 900
        async with self.lock:
            try:
                await self.select_valid_page()
                if urlsplit(self.page.url).hostname == "my.smartthings.com":
                    try:
                        await self._request_once(ROOT + "locations")
                        await self.persist()
                        await self.page.bring_to_front()
                        return
                    except SessionRequired:
                        pass
                if urlsplit(self.page.url).hostname == "account.samsung.com":
                    self.recovery_state = "waiting_for_user"
                    await self.page.bring_to_front()
                    return
                await self.page.goto(ORIGIN + "/advanced", wait_until="domcontentloaded", timeout=45000)
            except Exception as error:
                raise WebsiteError("Apertura del sito Samsung non riuscita.") from error

    def _check_origin(self) -> None:
        if not self.page or urlsplit(self.page.url).scheme != "https" or urlsplit(self.page.url).netloc != "my.smartthings.com":
            self.authenticated = False
            raise SessionRequired("Apri Accesso Samsung nell’add-on e completa l’accesso.")

    async def _request(self, path: str, body: dict | None = None) -> dict:
        try:
            return await self._request_once(path, body)
        except SessionRequired:
            recovered = await self._recover_session()
            if recovered:
                if body is not None:
                    raise WebsiteError("Sessione ripristinata. Verifica lo stato prima di un nuovo invio del comando.")
                return await self._request_once(path)
            raise

    async def _request_once(self, path: str, body: dict | None = None) -> dict:
        await self.select_valid_page()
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
        if self._credentials.get("blocked") in ("verification", "captcha", "interaction_required"):
            self._credentials.pop("blocked", None)
            atomic_json(self._credentials_file, self._credentials)
        self.recovery_state = "authenticated"
        self.recovery_reason = None
        self._manual_required = False
        self._manual_until = 0.0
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
