"""MCP-Client — MiniAssistant verbindet sich zu MCP-Servern (stdio lokal, Streamable HTTP remote).

Konfiguration: mcp_servers.<name> = {command, args, url, headers, bearer_token, enabled, expose_to_agent, timeout}
- stdio (lokal): command + args
- remote (Streamable HTTP): url, Auth optional über headers oder bearer_token (z. B. Home Assistant)
Verbindung wird pro Aufruf aufgebaut (connect → initialize → operate → disconnect).
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

_log = logging.getLogger("miniassistant.mcp_client")

# Bibliothek optional (install.sh: pip install -e '.[mcp]')
try:
    from mcp import ClientSession
    from mcp.client.stdio import stdio_client, StdioServerParameters
    from mcp.types import Tool
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False

# mcp-SDK v1 erwartet timedelta als read-Timeout, v2 float-Sekunden
_MCP_V1 = False
if MCP_AVAILABLE:
    from importlib.metadata import version as _pkg_version
    try:
        _MCP_V1 = _pkg_version("mcp").split(".")[0] == "1"
    except Exception:
        pass

# Status-Cache letzter Verbindungstests: name -> {"ok": bool, "tools": int, "error": str}
_connect_status: dict[str, dict[str, Any]] = {}

# Discovery-Cache: name -> (zeitstempel, cfg-signatur, tools). Verhindert pro Chat-Request
# einen vollen MCP-Handshake (connect+initialize+list_tools) gegen jeden Server.
_TOOLS_CACHE_TTL = 60.0
_tools_cache: dict[str, tuple[float, str, list]] = {}


def is_available() -> bool:
    """mcp-Bibliothek installiert?"""
    return MCP_AVAILABLE


def list_configured_servers(config: dict[str, Any]) -> list[str]:
    return list((config.get("mcp_servers") or {}).keys())


def list_enabled_servers(config: dict[str, Any]) -> list[str]:
    out = []
    for name, cfg in (config.get("mcp_servers") or {}).items():
        if cfg.get("enabled", True):
            out.append(name)
    return out


def _server_config(config: dict[str, Any], name: str) -> dict[str, Any] | None:
    return (config.get("mcp_servers") or {}).get(name)


def _checked_config(config: dict[str, Any], name: str) -> dict[str, Any]:
    cfg = _server_config(config, name)
    if not cfg:
        raise ValueError(f"MCP-Server '{name}' nicht konfiguriert")
    if not cfg.get("enabled", True):
        raise ValueError(f"MCP-Server '{name}' nicht aktiviert")
    return cfg


def _http_transport(url: str, cfg: dict[str, Any]) -> Any:
    """Streamable-HTTP-Transport; Auth optional über headers/bearer_token."""
    from mcp.client.streamable_http import streamable_http_client
    headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
    token = str(cfg.get("bearer_token") or "").strip()
    if token and not any(k.lower() == "authorization" for k in headers):
        headers["Authorization"] = f"Bearer {token}"
    if not headers:
        return streamable_http_client(url)
    try:
        # mcp-SDK v2: Header über eigenen HTTP-Client (Read-Timeout hoch, Server hält Antworten offen)
        import httpx2
        timeout = httpx2.Timeout(connect=30, read=300, write=30, pool=30)
        return streamable_http_client(url, http_client=httpx2.AsyncClient(headers=headers, timeout=timeout))
    except ImportError:
        # mcp-SDK v1 (ohne httpx2): headers-Parameter direkt
        return streamable_http_client(url, headers=headers)


@asynccontextmanager
async def _session(name: str, cfg: dict[str, Any]):
    """MCP-Session aufbauen (stdio oder HTTP), initialisieren, danach sauber schließen."""
    url = (cfg.get("url") or "").strip()
    if url:
        transport = _http_transport(url, cfg)
    else:
        command = cfg.get("command")
        if not command:
            raise ValueError(f"MCP-Server '{name}' hat weder 'command' noch 'url'")
        params = StdioServerParameters(
            command=command,
            args=cfg.get("args") or [],
            env=os.environ,
        )
        transport = stdio_client(params)

    timeout = float(cfg.get("timeout") or 60)
    async with transport as streams:
        read, write = streams
        session_cm = ClientSession(read, write, timedelta(seconds=timeout) if _MCP_V1 else timeout)
        async with session_cm as session:
            await session.initialize()
            yield session


async def get_tools(config: dict[str, Any], name: str) -> list[Tool]:
    """Tool-Discovery: tools/list (Ergebnisse kurzzeitig gecacht, s. TTL)."""
    cfg = _checked_config(config, name)
    sig = repr(sorted((str(k), str(v)) for k, v in cfg.items()))
    cached = _tools_cache.get(name)
    if cached and cached[1] == sig and time.time() - cached[0] < _TOOLS_CACHE_TTL:
        return cached[2]
    async with _session(name, cfg) as session:
        result = await session.list_tools()
    tools = list(result.tools)
    _tools_cache[name] = (time.time(), sig, tools)
    _connect_status[name] = {"ok": True, "tools": len(tools)}
    return tools


async def call_tool(config: dict[str, Any], server_name: str, tool_name: str, args: dict[str, Any]) -> Any:
    """Tool aufrufen."""
    cfg = _checked_config(config, server_name)
    async with _session(server_name, cfg) as session:
        return await session.call_tool(tool_name, args)


def call_tool_sync(config: dict[str, Any], server_name: str, tool_name: str, args: dict[str, Any]) -> Any:
    """Synchrones Tool-Aufruf-Interface (für chat_loop)."""
    import asyncio

    async def _run():
        return await call_tool(config, server_name, tool_name, args)

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_run())
    finally:
        loop.close()


def get_agent_tools(config: dict[str, Any]) -> list[dict[str, Any]]:
    """MCP-Tools für Agenten-Tool-Schema (synchron, Discovery pro konfiguriertem Server)."""
    if not MCP_AVAILABLE:
        if config.get("mcp_servers"):
            _log.warning("MCP-Server konfiguriert aber 'mcp'-Bibliothek fehlt – Installation: pip install -e '.[mcp]'")
        return []

    import asyncio
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    out = []
    try:
        async def fetch_all():
            results = []
            for name in list_configured_servers(config):
                cfg = _server_config(config, name)
                if not cfg or not cfg.get("enabled", True):
                    continue
                if not cfg.get("expose_to_agent", True):
                    continue
                try:
                    tools = await get_tools(config, name)
                    for tool in tools:
                        # mcp-SDK v1: inputSchema (camelCase), v2 (mcp_types): input_schema
                        schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None)
                        results.append({
                            "server": name,
                            "name": tool.name,
                            "description": tool.description or "",
                            "input_schema": schema or {"type": "object", "properties": {}},
                        })
                except Exception as e:
                    _log.warning("MCP-Server '%s' Tool-Discovery fehlgeschlagen: %s", name, e)
            return results

        out = loop.run_until_complete(fetch_all())
    finally:
        loop.close()

    return out


async def start_all_servers(config: dict[str, Any]) -> None:
    """Alle aktivierten MCP-Server testen (Verbindung + Tool-Discovery beim Start)."""
    if not MCP_AVAILABLE:
        return
    for name in list_enabled_servers(config):
        try:
            tools = await get_tools(config, name)
            _log.info("MCP-Server '%s' erreichbar, %d Tools geladen", name, len(tools))
        except Exception as e:
            _log.warning("MCP-Server '%s' konnte nicht verbunden werden: %s", name, e)
            _connect_status[name] = {"ok": False, "error": str(e)}


async def shutdown_all(config: dict[str, Any]) -> None:
    """Status-Cache leeren (Verbindungen bestehen nur pro Aufruf)."""
    _connect_status.clear()


def is_connected(config: dict[str, Any], name: str) -> bool:
    """Letzter Verbindungstest erfolgreich?"""
    return bool(_connect_status.get(name, {}).get("ok"))


def allows_in_groups(config: dict[str, Any], name: str) -> bool:
    """Owner-Gate: darf ein MCP-Server in Group-Räumen (Multi-User) genutzt werden?
    name = Server-Name oder tool-Name 'mcp_<server>_<tool>'. Default false — Geräte-Steuerung
    (Licht, Schloss) soll nicht automatisch jedem Raum-Mitglied offenstehen. Freischalten:
    mcp_servers.<name>.expose_to_groups: true, zusätzlich muss der Raum das Tool in tools_allow nennen."""
    n = str(name or "")
    server = n[4:].split("_", 1)[0] if n.startswith("mcp_") else n
    cfg = _server_config(config, server)
    if not cfg:
        return False
    return bool(cfg.get("expose_to_groups", False))


def status(config: dict[str, Any], name: str) -> dict[str, Any]:
    """Server-Status."""
    cfg = _server_config(config, name)
    if not cfg:
        return {"name": name, "configured": False}
    last = _connect_status.get(name, {})
    return {
        "name": name,
        "configured": True,
        "enabled": cfg.get("enabled", True),
        "connected": bool(last.get("ok")),
        "transport": "http" if (cfg.get("url") or "").strip() else "stdio",
        "tools": last.get("tools"),
        "last_error": last.get("error"),
    }


def all_status(config: dict[str, Any]) -> list[dict[str, Any]]:
    return [status(config, n) for n in list_configured_servers(config)]
