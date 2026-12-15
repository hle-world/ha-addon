"""HLE add-on panel: an ingress-only web UI that supervises the agent.

The panel is the add-on's main process.  It sets up Home Assistant's
reverse-proxy settings, starts and supervises ``hle agent run``, and serves a
small single-page UI reached through Home Assistant's ingress proxy.  Endpoints
themselves are declared in the hle.world dashboard, not here.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from . import config
from . import ha_proxy
from . import hassio
from . import logs
from .agent import AgentSupervisor

# The Supervisor's ingress proxy.  Home Assistant's add-on guidance is that an
# ingress add-on accepts connections from this address only: the panel is
# reached through ingress, which has already checked the HA session.  Any other
# container on the hassio network is refused.  Loopback stays open for the
# add-on's own processes.  Proxy headers are ignored (uvicorn runs with
# --no-proxy-headers), so a forwarded-for header cannot impersonate this peer.
INGRESS_PROXY_IP = "172.30.32.2"
_ALLOWED_PEERS = frozenset({INGRESS_PROXY_IP, "127.0.0.1", "::1"})

HA_ENDPOINT = f"http://{ha_proxy.HA_HOST}:{ha_proxy.HA_PORT}"
STATIC_DIR = Path(__file__).resolve().parent / "static"

# A proxy address Home Assistant must reject until the new trusted_proxies is
# live: TEST-NET-3, never a real client.
PROBE_FORWARDED_FOR = "203.0.113.7"
PROBE_TIMEOUT = 3.0
PROBE_INTERVAL = 30.0
_probe_lock = threading.Lock()
_probe_at: float | None = None
_probe_result: bool | None = None

# Ports that are never a web UI, so the panel does not pretend they are.
NON_HTTP_PORTS = frozenset({22, 139, 445, 53, 1883, 8883, 3306, 5432, 6379})
LIVE_TIMEOUT = 1.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.supervisor = AgentSupervisor(log_path=config.AGENT_LOG)
    try:
        await asyncio.to_thread(configure_proxy_on_startup)
    except Exception:
        pass
    app.state.supervisor.set_token(config.effective_token())
    app.state.supervisor.start()
    try:
        yield
    finally:
        app.state.supervisor.stop()
        app.state.supervisor = None


app = FastAPI(
    title="HLE Add-on Panel", docs_url=None, redoc_url=None, lifespan=lifespan
)


@app.middleware("http")
async def ingress_only(request: Request, call_next):
    peer = request.client.host if request.client else ""
    if peer not in _ALLOWED_PEERS:
        return JSONResponse({"detail": "Forbidden"}, status_code=403)
    return await call_next(request)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _supervisor() -> AgentSupervisor | None:
    return getattr(app.state, "supervisor", None)


def configure_proxy_on_startup() -> dict:
    """Run the reverse-proxy check and apply it when the option is on."""
    config_path = ha_proxy.find_config()
    try:
        current = ha_proxy.detect_trusted_proxy() if config_path else None
    except Exception:
        current = None
    try:
        result = ha_proxy.configure_on_startup(
            config_path, current, config.configure_ha_proxy()
        )
    except ha_proxy.ConfigError:
        return {"status": "manual", "subnet": current, "changed": False}
    if result.get("changed"):
        try:
            hassio.create_notification(
                "HLE: restart Home Assistant to finish setup",
                "The HLE add-on updated configuration.yaml so Home Assistant "
                "accepts requests through the tunnel. Restart Home Assistant "
                "to apply the change.",
            )
        except hassio.HassioError:
            pass
        config.mark_restart_needed()
    return result


def _probe_trusted_proxy() -> bool | None:
    """Whether Home Assistant accepts the forwarded header yet.

    A 400 means it still treats the request as untrusted (the new
    ``trusted_proxies`` is not live); a 200 means the restart took effect.
    Anything else is unknown and leaves the sentinel alone.
    """
    request = urllib.request.Request(f"{HA_ENDPOINT}/manifest.json")
    request.add_header("X-Forwarded-For", PROBE_FORWARDED_FOR)
    try:
        with urllib.request.urlopen(request, timeout=PROBE_TIMEOUT) as response:
            return response.status == 200
    except urllib.error.HTTPError as exc:
        return False if exc.code == 400 else None
    except Exception:
        return None


def _proxy_live() -> bool:
    """``_probe_trusted_proxy`` cached for ``PROBE_INTERVAL`` seconds."""
    global _probe_at, _probe_result
    now = time.monotonic()
    with _probe_lock:
        if _probe_at is not None and now - _probe_at < PROBE_INTERVAL:
            return _probe_result is True
        _probe_result = _probe_trusted_proxy()
        _probe_at = now
        return _probe_result is True


def _proxy_state() -> dict:
    config_path = ha_proxy.find_config()
    current = ha_proxy.detect_trusted_proxy() if config_path else None
    if config_path is None:
        state = {"status": "no_file", "subnet": current}
    else:
        try:
            state = ha_proxy.status(config_path, current)
        except OSError:
            state = {"status": "no_file", "subnet": current}
    state.setdefault("snippet", ha_proxy.snippet(current))
    state["restart_pending"] = config.restart_pending()
    if state["restart_pending"] and state["status"] == "configured":
        if _proxy_live():
            config.clear_restart_needed()
            state["restart_pending"] = False
    return state


def _exposed_addresses() -> set[str]:
    supervisor = _supervisor()
    if supervisor is None:
        return set()
    status = supervisor.status()
    endpoints = status.get("endpoints")
    if not isinstance(endpoints, list):
        return set()
    exposed: set[str] = set()
    for endpoint in endpoints:
        if isinstance(endpoint, dict):
            url = (
                endpoint.get("service_url")
                or endpoint.get("target")
                or endpoint.get("address")
            )
        else:
            url = endpoint
        if url:
            exposed.add(str(url).rstrip("/"))
    return exposed


def _address_key(url: str) -> str:
    """``host:port`` of an address, so http:// and tcp:// compare equal."""
    return re.sub(r"^[a-z][a-z0-9+.-]*://", "", str(url).strip().rstrip("/"))


_WEBUI_PORT_RE = re.compile(r"\[PORT:(\d+)\]")
_WEBUI_LITERAL_PORT_RE = re.compile(r"^[a-z]+://[^/:]+:(\d+)", re.IGNORECASE)


def _web_port(info: dict) -> tuple[int | None, bool]:
    """Container-side port and whether it came from the ``network`` fallback.

    Chosen like hle-client's HomeAssistantProvider: the ``webui`` template's
    ``[PORT:n]`` first, then the first TCP key of ``network``, then
    ``ingress_port`` last: many add-ons accept their ingress port only from the
    Supervisor's ingress proxy.
    """
    webui = info.get("webui")
    if isinstance(webui, str) and webui:
        match = _WEBUI_PORT_RE.search(webui) or _WEBUI_LITERAL_PORT_RE.match(webui)
        if match:
            return int(match.group(1)), False
    network = info.get("network")
    if isinstance(network, dict):
        for key in network:
            port, _, proto = str(key).partition("/")
            if proto and proto.lower() != "tcp":
                continue
            if port.isdigit():
                return int(port), True
    ingress_port = info.get("ingress_port")
    if (
        info.get("ingress")
        and isinstance(ingress_port, int)
        and not isinstance(ingress_port, bool)
    ):
        return ingress_port, False
    return None, False


def _reachable_addons() -> list[dict]:
    exposed = _exposed_addresses()
    exposed_keys = {_address_key(url) for url in exposed}
    reachable: list[dict] = []
    self_slug = hassio.self_slug()
    for addon in hassio.list_addons():
        if addon.get("state") != "started":
            continue
        slug = str(addon.get("slug") or "")
        if not slug or slug == self_slug:
            continue
        try:
            info = hassio.addon_info(slug)
        except hassio.HassioError:
            # One add-on whose info fails must not hide the rest.
            continue
        port, from_network = _web_port(info)
        if port is None:
            continue
        host = str(info.get("hostname") or slug.replace("_", "-"))
        scheme = "tcp" if from_network and port in NON_HTTP_PORTS else "http"
        address = f"{scheme}://{host}:{port}"
        reachable.append(
            {
                "slug": slug,
                "name": addon.get("name") or slug,
                "address": address,
                "exposed": _address_key(address) in exposed_keys or slug in exposed,
            }
        )
    return reachable


def _index_html() -> str:
    try:
        return (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    except OSError:
        return "<!doctype html><title>HLE</title><p>Panel assets are missing.</p>"


async def _live_stats() -> dict:
    """Proxy one request to the agent's stats socket.

    ``{"available": false}`` when there is no socket (an older client, or the
    agent is not running); otherwise the agent's JSON plus ``available: true``.
    """
    try:
        transport = httpx.AsyncHTTPTransport(uds=str(config.STATS_SOCKET))
        async with httpx.AsyncClient(
            transport=transport, timeout=LIVE_TIMEOUT
        ) as client:
            response = await client.get("http://hle-agent/stats")
        if response.status_code != 200:
            return {"available": False}
        data = response.json()
    except Exception:
        return {"available": False}
    if not isinstance(data, dict):
        return {"available": False}
    data["available"] = True
    return data


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


@app.get("/api/state")
async def api_state():
    token = config.effective_token()
    supervisor = _supervisor()
    if supervisor is not None:
        agent = await asyncio.to_thread(supervisor.status)
    else:
        agent = {"status": "stopped", "running": False}
    proxy = await asyncio.to_thread(_proxy_state)
    return {
        "token_set": bool(token),
        "token_masked": config.mask_token(token),
        "option_token": bool(config.option_token()),
        "agent": agent,
        "proxy": proxy,
        "version": await asyncio.to_thread(config.addon_version),
        "ha_address": HA_ENDPOINT,
    }


@app.post("/api/token")
async def api_set_token(request: Request):
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON body")
    token = str(payload.get("token") or "").strip()
    if not token:
        raise HTTPException(status_code=422, detail="token is required")
    await asyncio.to_thread(config.save_token, token)
    supervisor = _supervisor()
    if supervisor is not None:
        supervisor.set_token(config.effective_token())
    return {
        "token_set": True,
        "token_masked": config.mask_token(config.effective_token()),
    }


@app.delete("/api/token")
async def api_delete_token():
    await asyncio.to_thread(config.clear_token)
    supervisor = _supervisor()
    if supervisor is not None:
        supervisor.set_token(config.effective_token())
    return {"token_set": bool(config.effective_token())}


@app.post("/api/agent/restart")
async def api_agent_restart():
    supervisor = _supervisor()
    if supervisor is None:
        raise HTTPException(status_code=503, detail="Agent supervisor is not running")
    await asyncio.to_thread(supervisor.restart)
    return await asyncio.to_thread(supervisor.status)


@app.get("/api/logs")
async def api_logs(lines: int = 200):
    count = max(0, min(int(lines), 2000))
    tail = await asyncio.to_thread(logs.tail, config.AGENT_LOG, count)
    return {"lines": tail}


@app.post("/api/ha/apply")
async def api_ha_apply():
    config_path = ha_proxy.find_config()
    if config_path is None:
        raise HTTPException(status_code=404, detail="configuration.yaml not found")
    current = await asyncio.to_thread(ha_proxy.detect_trusted_proxy)
    try:
        result = await asyncio.to_thread(ha_proxy.apply, config_path, current)
    except ha_proxy.ConfigError as exc:
        detail = str(exc)
        status_code = 503 if exc.code == "no_ip" else 409
        raise HTTPException(status_code=status_code, detail=detail)
    if result.get("changed"):
        await asyncio.to_thread(config.mark_restart_needed)
    result["restart_pending"] = config.restart_pending()
    return result


@app.post("/api/ha/restart")
async def api_ha_restart():
    try:
        await asyncio.to_thread(hassio.restart_core)
    except hassio.HassioError as exc:
        raise HTTPException(status_code=503, detail=f"Supervisor unreachable: {exc}")
    config.clear_restart_needed()
    return {"status": "restarting"}


@app.get("/api/addons")
async def api_addons():
    try:
        addons = await asyncio.to_thread(_reachable_addons)
    except hassio.HassioError as exc:
        raise HTTPException(status_code=503, detail=f"Supervisor unreachable: {exc}")
    return {"addons": addons}


@app.get("/api/live")
async def api_live():
    return await _live_stats()


# ---------------------------------------------------------------------------
# Panel page (must be last)
# ---------------------------------------------------------------------------


@app.get("/", response_class=HTMLResponse)
async def index():
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-store"})


@app.get("/index.html", response_class=HTMLResponse)
async def index_file():
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-store"})


@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)
