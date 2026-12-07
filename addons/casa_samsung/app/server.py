"""Ingress UI and authenticated local API for the add-on's Samsung browser."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import secrets
import time

from aiohttp import ClientSession, WSMsgType, web

from samsung import SamsungBrowser, SessionRequired, WebsiteError, CommandUncertain, atomic_json

LOGGER = logging.getLogger(__name__)
PUBLIC = {"/v1/info", "/v1/pair/start"}


class Server:
    def __init__(self, data_dir: Path, browser: SamsungBrowser) -> None:
        self.data_dir = data_dir
        self.browser = browser
        self.identity = data_dir / "bridge.json"
        if self.identity.exists():
            self.settings = json.loads(self.identity.read_text())
        else:
            self.settings = {"id": secrets.token_hex(16), "clients": []}
            atomic_json(self.identity, self.settings)
        self.csrf = secrets.token_urlsafe(32)
        self.pending = None
        self.pair_attempts = []
        self.login_path = "/app/local_casa_samsung"
        self.client = None
        self.addon_hostname = None
        self._discovery_task = None
        self.trusted_ingress = {"127.0.0.1", "::1", *os.getenv("CASA_INGRESS_PROXY", "172.30.32.2").split(",")}

    @web.middleware
    async def authorize(self, request: web.Request, handler):
        path = request.path
        if path.startswith("/v1/"):
            public = path in PUBLIC or path.startswith("/v1/pair/")
            if not public:
                supplied = request.headers.get("Authorization", "").removeprefix("Bearer ")
                digest = hashlib.sha256(supplied.encode()).hexdigest()
                if not any(hmac.compare_digest(digest, row["hash"]) for row in self.settings["clients"]):
                    return web.json_response({"error": "Accesso dell’integrazione da autorizzare."}, status=401)
        elif request.remote not in self.trusted_ingress:
            return web.Response(status=403, text="Apri questo add-on dall’interfaccia di Home Assistant.")
        if path.startswith("/ui/") and request.method == "POST":
            if not hmac.compare_digest(request.headers.get("X-Casa-CSRF", ""), self.csrf):
                return web.Response(status=403)
        try:
            return await handler(request)
        except SessionRequired as error:
            return web.json_response({"error": str(error), "code": "samsung_login_required"}, status=409)
        except CommandUncertain as error:
            return web.json_response({"error": str(error), "code": "command_uncertain"}, status=504)
        except WebsiteError as error:
            return web.json_response({"error": str(error)}, status=503)
        except (ValueError, KeyError, TypeError):
            return web.json_response({"error": "Richiesta o risposta non valida."}, status=400)

    async def info(self, request):
        return web.json_response({"id": self.settings["id"], "name": "Casa Samsung",
                                  "version": "1.0.6", "requires_internet": True,
                                  "transport": "smartthings_web", "login_path": self.login_path})

    async def pair_start(self, request):
        now = time.monotonic()
        self.pair_attempts = [stamp for stamp in self.pair_attempts if stamp > now - 300]
        if len(self.pair_attempts) >= 5:
            return web.json_response({"error": "Riprova l’associazione tra cinque minuti."}, status=429)
        if self.pending and self.pending["expires"] > now and not self.pending["token"]:
            return web.json_response({"error": "Un’associazione è già in attesa nell’add-on."}, status=409)
        data = await request.json()
        name = data.get("name", "Home Assistant")
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise ValueError("Invalid client name")
        self.pair_attempts.append(now)
        self.pending = {"id": secrets.token_urlsafe(32), "code": f"{secrets.randbelow(1000000):06d}",
                        "name": name, "expires": now + 300, "token": None}
        return web.json_response({"pairing_id": self.pending["id"], "code": self.pending["code"], "expires_in": 300})

    async def pair_poll(self, request):
        row = self.pending
        if not row or not hmac.compare_digest(request.match_info["pairing_id"], row["id"]):
            return web.json_response({"error": "Associazione assente."}, status=404)
        if row["expires"] <= time.monotonic():
            self.pending = None
            return web.json_response({"error": "Associazione scaduta."}, status=410)
        if not row["token"]:
            return web.json_response({"pending": True}, status=202)
        return web.json_response({"token": row["token"], "bridge_id": self.settings["id"]})

    async def approve(self, request):
        if not self.pending or self.pending["expires"] <= time.monotonic():
            return web.json_response({"error": "Nessuna richiesta in attesa."}, status=410)
        if not self.pending["token"]:
            token = secrets.token_urlsafe(32)
            settings = {**self.settings, "clients": [*self.settings["clients"],
                        {"name": self.pending["name"], "hash": hashlib.sha256(token.encode()).hexdigest()}]}
            atomic_json(self.identity, settings)
            self.settings = settings
            self.pending["token"] = token
        return web.json_response({"approved": True})

    async def ui_status(self, request):
        pending = self.pending
        row = None
        if pending and pending["expires"] > time.monotonic() and not pending["token"]:
            row = {"name": pending["name"], "code": pending["code"]}
        recovering = self.browser._recovery_task and not self.browser._recovery_task.done()
        authenticated = self.browser.authenticated if recovering else await self.browser.session()
        return web.json_response({"authenticated": authenticated, "pairing": row,
                                  "recovery": self.browser.recovery_state,
                                  "reason": self.browser.recovery_reason,
                                  "credentials": self.browser.credentials_status()},
                                 headers={"Cache-Control": "no-store"})

    async def credentials(self, request):
        data = await request.json()
        if not isinstance(data.get("email"), str) or not isinstance(data.get("password"), str):
            raise ValueError("Credenziali non valide")
        await self.browser.save_credentials(data["email"], data["password"])
        return web.json_response(self.browser.credentials_status(), headers={"Cache-Control": "no-store"})

    async def clear_credentials(self, request):
        await self.browser.clear_credentials()
        return web.json_response({"cleared": True})

    async def session(self, request):
        authenticated = await self.browser.session()
        status = self.browser.credentials_status()
        return web.json_response({"authenticated": authenticated, "login_path": self.login_path,
                                  "recovery": self.browser.recovery_state,
                                  "reason": self.browser.recovery_reason,
                                  "credentials": {key: status[key] for key in ("configured", "blocked", "enabled")}},
                                 headers={"Cache-Control": "no-store"})

    async def open_login(self, request):
        await self.browser.open_login()
        return web.json_response({"opened": True})

    async def locations(self, request):
        return web.json_response({"locations": await self.browser.locations()})

    async def devices(self, request):
        return web.json_response(await self.browser.rooms(request.match_info["location_id"]))

    async def commands(self, request):
        device_id = request.match_info["device_id"]
        commands = await self.browser.commands(device_id)
        return web.json_response({"commands": commands, "definition": self.browser.definitions.get(device_id, {})})

    async def send(self, request):
        data = await request.json()
        if not isinstance(data.get("command_id"), str) or not isinstance(data.get("arguments"), list):
            raise ValueError("Invalid command")
        return web.json_response(await self.browser.send(request.match_info["device_id"], data["command_id"], data["arguments"]))

    async def home(self, request):
        html = (Path(__file__).parent / "index.html").read_text().replace("__CSRF__", self.csrf)
        return web.Response(text=html, content_type="text/html", headers={"Cache-Control": "no-store"})

    async def websocket(self, request):
        if request.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            return web.Response(status=403, text="Apri il browser dalla pagina dell’add-on.")
        downstream = web.WebSocketResponse(protocols=("binary",))
        await downstream.prepare(request)
        async with self.client.ws_connect("http://127.0.0.1:6080/websockify", protocols=("binary",)) as upstream:
            async def relay(source, target):
                async for message in source:
                    if message.type == WSMsgType.BINARY:
                        await target.send_bytes(message.data)
                    elif message.type == WSMsgType.TEXT:
                        await target.send_str(message.data)
                    else:
                        break
            tasks = [asyncio.create_task(relay(downstream, upstream)), asyncio.create_task(relay(upstream, downstream))]
            try:
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        return downstream

    async def lifecycle(self, app):
        self.client = ClientSession()
        if token := os.getenv("SUPERVISOR_TOKEN"):
            try:
                async with self.client.get("http://supervisor/addons/self/info", headers={"Authorization": "Bearer " + token}) as response:
                    data = await response.json()
                    slug = data.get("data", {}).get("slug")
                    if slug:
                        self.login_path = "/app/" + slug
                        self.addon_hostname = data["data"].get("hostname") or slug.replace("_", "-")
            except Exception:
                LOGGER.warning("Identificativo Ingress dell’add-on non disponibile.")
        try:
            await self.browser.start()
            if self.addon_hostname:
                self._discovery_task = asyncio.create_task(self.announce())
            yield
        finally:
            if self._discovery_task:
                self._discovery_task.cancel()
                await asyncio.gather(self._discovery_task, return_exceptions=True)
            await self.browser.close()
            await self.client.close()

    async def announce(self):
        await asyncio.sleep(5)
        token = os.environ["SUPERVISOR_TOKEN"]
        try:
            async with self.client.post("http://supervisor/discovery",
                headers={"Authorization": "Bearer " + token},
                json={"service": "casa_samsung", "config": {"host": self.addon_hostname, "port": 8099,
                      "login_path": self.login_path}}, timeout=15) as response:
                if response.status not in (200, 201):
                    LOGGER.info("Discovery Supervisor non disponibile. L’integrazione cercherà l’add-on installato.")
        except Exception:
            LOGGER.info("Discovery Supervisor non disponibile. L’integrazione cercherà l’add-on installato.")

    def application(self) -> web.Application:
        app = web.Application(middlewares=[self.authorize], client_max_size=65536)
        app.cleanup_ctx.append(self.lifecycle)
        app.add_routes([
            web.get("/", self.home), web.get("/websockify", self.websocket),
            web.get("/ui/status", self.ui_status), web.post("/ui/approve", self.approve),
            web.post("/ui/open-login", self.open_login),
            web.post("/ui/credentials", self.credentials), web.post("/ui/credentials/clear", self.clear_credentials),
            web.get("/v1/info", self.info),
            web.post("/v1/pair/start", self.pair_start), web.get("/v1/pair/{pairing_id}", self.pair_poll),
            web.get("/v1/session", self.session), web.post("/v1/session/open", self.open_login),
            web.get("/v1/locations", self.locations),
            web.get("/v1/locations/{location_id}/devices", self.devices),
            web.get("/v1/devices/{device_id}/commands", self.commands),
            web.post("/v1/devices/{device_id}/commands", self.send),
        ])
        app.router.add_static("/novnc/", "/usr/share/novnc/")
        return app


if __name__ == "__main__":
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    data = Path(os.getenv("CASA_DATA", "/data"))
    browser = SamsungBrowser(data, "http://127.0.0.1:9222")
    service = Server(data, browser)
    web.run_app(service.application(), host="0.0.0.0", port=8099, access_log=None)
