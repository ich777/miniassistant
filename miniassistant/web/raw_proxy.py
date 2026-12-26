"""
Raw OpenAI Proxy Endpunkt – Direkte Weiterleitung an Provider ohne Agent-Context.

Stellt /raw/v1/ bereit, der Requests unverändert an die konfigurierten Provider
(llama-swap, OpenAI, DeepSeek, etc.) weiterleitet. Kein Agent-Kontext, keine
Agent-Tools, kein exec – rein Proxy-Funktionalität.

Ausnahme Raum-Persona: nennt ein Client den Raum (Header X-MA-Room oder 'room' im
Body), wird der Persona-System-Prompt (AGENTS/SOUL/IDENTITY/USER, Memory, Sprache)
vor die Nachrichten gesetzt — Werkzeug-Loop und Tool-Ausführung bleiben beim Client.

Auth: ausschliesslich raw_proxy.keys — mehrere API-Keys ("Anwendungen"), je mit
eigener allowed_models-Liste und rate_limit. Ohne einen einzigen aktiven Key ist
der Proxy nicht nutzbar (503).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import threading
import time
from typing import Any
from urllib.parse import quote

import httpx
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import JSONResponse, StreamingResponse

from miniassistant.config import load_config
from miniassistant.ollama_client import (
    DEFAULT_NUM_CTX,
    context_length_from_payload,
    extract_model_payload,
    get_configured_or_cached_num_ctx_for_model,
)

_log = logging.getLogger("miniassistant.raw_proxy")

router = APIRouter(prefix="/raw/v1", tags=["Raw OpenAI Proxy"])


# ---------------------------------------------------------------------------
#  Raum-Persona (X-MA-Room): Persona vor die Messages, Rest bleibt Passthrough.
#  Der Agent-LOOP (Host-Tools, exec) wird weiterhin nie benutzt — nur der
#  Persona-Kontext kommt wie bei einem Matrix-Raum dazu.
# ---------------------------------------------------------------------------

_ROOM_NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_USER_MAX = 64


def _resolve_room(request: Request, body: dict[str, Any], raw_cfg: dict[str, Any]) -> str:
    """Raumname: Header X-MA-Room, sonst 'room' im Body, sonst konfigurierter
    Standardraum (raw_proxy.agent_context.room). Ungueltiger Name => kein Raum
    (Passthrough bleibt erhalten, Request wird nicht hart abgelehnt)."""
    room = (request.headers.get("X-MA-Room") or "").strip()
    if not room:
        body_room = body.get("room")
        if isinstance(body_room, str):
            room = body_room.strip()
    if not room:
        room = str((raw_cfg.get("agent_context") or {}).get("room") or "").strip()
    if not room:
        return ""
    if not _ROOM_NAME_RE.match(room):
        _log.warning("raw_proxy: ignoriere Raumname (ungueltig): %.80r", room)
        return ""
    return room


def _resolve_user(request: Request) -> str:
    """Spielername aus X-MA-User — nur fuer die Persona-Zeile 'Current User Session'."""
    user = (request.headers.get("X-MA-User") or "").strip()
    return re.sub(r"[^A-Za-z0-9._\- ]", "", user)[:_USER_MAX].strip()


def _build_room_persona(config: dict[str, Any], room: str, user: str, model: str) -> str:
    """Persona-System-Prompt fuer einen Minecraft-Raum (agent-Modus, ohne Host-Tools).
    Legt den Raum bei Bedarf automatisch in chat_clients.minecraft.room_settings an."""
    from miniassistant.agent_loader import build_system_prompt
    from miniassistant.group_rooms import get_room_settings, ensure_minecraft_room_entry
    ensure_minecraft_room_entry(config, room)
    rs = get_room_settings(config, "minecraft", room)
    ctx: dict[str, Any] = {"platform": "minecraft", "room_id": room, "raw_room": True}
    if user:
        ctx["user_id"] = user
    lang = str(rs.get("language") or "auto").strip().lower()
    if lang and lang != "auto":
        ctx["language_override"] = lang
    _cfg = {**config, "_chat_context": ctx}
    return build_system_prompt(_cfg, None, current_model=model)


def _inject_persona(body: dict[str, Any], persona: str) -> None:
    """Persona vor die Messages setzen. Strikte Chat-Templates (z.B. qwen3.x unter
    llama.cpp) verlangen genau EINE system-Nachricht an Index 0 — daher werden alle
    vorhandenen system-Nachrichten des Clients zu einer merged (Persona zuerst).
    Client-System-Content VOR den End-of-instructions-Marker der Persona einfügen,
    damit unter dem Marker ausschließlich Konversation steht."""
    from miniassistant.agent_loader import append_system_note
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        msgs = []
    system_parts: list[str] = [
        m["content"] for m in msgs
        if isinstance(m, dict) and m.get("role") == "system" and isinstance(m.get("content"), str)
    ]
    rest = [m for m in msgs
            if not (isinstance(m, dict) and m.get("role") == "system" and isinstance(m.get("content"), str))]
    merged = persona
    for part in system_parts:
        merged = append_system_note(merged, part)
    rest.insert(0, {"role": "system", "content": merged})
    body["messages"] = rest


def _record_usage(config: dict[str, Any], model: str, call_type: str, t0: float,
                  key_name: str = "") -> None:
    """Schreibt Usage-Eintrag mit scope 'raw' (noop wenn track_usage aus).
    key_name: Name des verwendeten raw_proxy.keys-Eintrags — Statistik bleibt
    insgesamt 'raw', zeigt aber das Breakdown pro Key."""
    try:
        from miniassistant.usage import record as _usage_record
        # Shallow-Copy: _chat_context setzen ohne geteilte config zu mutieren.
        _cfg = {**config, "_chat_context": {"raw_mode": True, "raw_key": key_name}}
        _usage_record(_cfg, model, call_type, time.monotonic() - t0)
    except Exception:
        _log.debug("raw usage record failed", exc_info=True)


# ---------------------------------------------------------------------------
#  Auth
# ---------------------------------------------------------------------------

def _extract_token(request: Request) -> str:
    auth = request.headers.get("Authorization")
    token = ""
    if auth and auth.startswith("Bearer "):
        token = auth[7:].strip()
    if not token:
        token = request.query_params.get("token") or ""
    return token.strip()


def _authenticate(request: Request) -> dict[str, Any]:
    """Authentifiziert gegen raw_proxy.keys. Rueckgabe: Match-Entry
    {name, allowed_models, rate_limit}.
    Sicherheit: alle Kandidaten werden verglichen (kein Early-Exit — sonst
    verraelaet die Antwortzeit die Position des treffenden Tokens),
    fehlender und falscher Token liefern identische 401 (keine Enumeration)."""
    import secrets as _secrets
    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}
    if not raw_cfg.get("enabled", False):
        return {}  # Raw-Proxy deaktiviert → Handlers liefern 404

    candidates: list[tuple[str, dict[str, Any]]] = []
    for k in raw_cfg.get("keys") or []:
        if not isinstance(k, dict) or not str(k.get("token") or ""):
            continue  # Leertoken nimmt nie an der Auth teil
        candidates.append((str(k["token"]), {
            "name": str(k.get("name") or ""),
            "enabled": bool(k.get("enabled", True)),
            "allowed_models": [str(m) for m in (k.get("allowed_models") or [])],
            "rate_limit": int(k.get("rate_limit") or 0),
        }))
    if not candidates:
        raise HTTPException(status_code=503, detail="No raw proxy keys configured — add one in the Web UI")

    token = _extract_token(request)
    match: dict[str, Any] | None = None
    if token:
        # Alle Kandidaten vergleichen, keiner uebersprungen — uniformes Timing
        # unabhaengig davon ob ein Token existiert/deaktiviert ist, und ein
        # Match auf einen deaktivierten Key wird lokal sichtbar statt unsichtbar.
        for cand, entry in candidates:
            if _secrets.compare_digest(token, cand):
                match = entry
    if match is None or not match.get("enabled", True):
        if match is not None:
            _log.warning("raw_proxy: Token des deaktivierten Keys %r verwendet — Zugang bleibt zu",
                         match.get("name"))
        raise HTTPException(status_code=401, detail="Invalid or missing token")
    return match


# Sliding-Window-Limit pro Key-Name: hinter einem Reverse-Proxy teilen sich alle
# Clients eine IP, das IP-basierte raw_proxy.rate_limit kann also von einem Key
# fuer alle blockiert werden. 0 = aus.
_key_buckets: dict[str, list[float]] = {}
_key_bucket_lock = threading.Lock()
_KEY_WINDOW = 60.0


def _check_key_rate(key_entry: dict[str, Any]) -> None:
    limit = int(key_entry.get("rate_limit") or 0)
    name = str(key_entry.get("name") or "")
    if limit <= 0 or not name:
        return
    now = time.time()
    with _key_bucket_lock:
        ts = [t for t in _key_buckets.get(name, []) if now - t < _KEY_WINDOW]
        if len(ts) >= limit:
            _key_buckets[name] = ts
            raise HTTPException(status_code=429, detail=f"Key rate limit exceeded ({limit}/min)")
        ts.append(now)
        _key_buckets[name] = ts


def _model_in_list(allowed: list[Any], model_id: str) -> bool:
    """Matching: 'qwen3-35b-a3b' trifft 'llama-swap/qwen3-35b-a3b' (Suffix-Match)."""
    model_lower = model_id.lower()
    model_suffix = model_id.split("/", 1)[-1].lower() if "/" in model_id else model_lower
    for entry in allowed:
        e = str(entry).lower()
        e_suffix = e.split("/", 1)[-1] if "/" in e else e
        if e == model_lower or e_suffix == model_suffix:
            return True
    return False


def _is_model_allowed(key_entry: dict[str, Any], model_id: str) -> bool:
    """Allowlist: nur die Key-eigene allowed_models-Liste entscheidet
    (fehlende/leere Liste = alle Modelle erlaubt)."""
    allowed = key_entry.get("allowed_models") or []
    return not allowed or _model_in_list(allowed, model_id)


def _get_provider_for_model(config: dict[str, Any], model_id: str) -> tuple[str | None, dict[str, Any] | None]:
    """Findet den Provider für ein Modell. Gibt (provider_name, provider_config) zurück."""
    providers = config.get("providers") or {}
    
    # Modell-ID kann Format haben: "modelname" oder "provider/modelname"
    if "/" in model_id:
        provider_name, _ = model_id.split("/", 1)
        if provider_name in providers:
            return provider_name, providers[provider_name]
    
    # Durch alle Provider suchen
    for prov_name, prov_cfg in providers.items():
        if not isinstance(prov_cfg, dict):
            continue
        
        prov_type = str(prov_cfg.get("type", "ollama")).lower()
        
        # Nur OpenAI-kompatible Provider für diesen Proxy
        if prov_type not in ("openai", "openai-compat", "deepseek"):
            continue
        
        # Prüfen ob Modell in diesem Provider konfiguriert ist
        prov_models = prov_cfg.get("models") or {}
        default_model = prov_models.get("default")
        aliases = prov_models.get("aliases") or {}
        model_list = prov_models.get("list") or []
        
        all_models = set()
        if default_model:
            all_models.add(default_model)
        all_models.update(aliases.values())
        all_models.update(model_list)
        
        # Alias auflösen
        resolved_model = aliases.get(model_id, model_id)
        
        if resolved_model in all_models or model_id in all_models:
            return prov_name, prov_cfg
    
    return None, None


def _get_provider_url_and_key(provider_cfg: dict[str, Any]) -> tuple[str, str | None]:
    """Extrahiert base_url und api_key aus Provider-Konfiguration."""
    # base_url kann /v1 enthalten oder nicht; Slash entfernen fuer saubere URL-Konstruktion
    base_url = str(provider_cfg.get("base_url", "https://api.openai.com")).rstrip("/")
    api_key = provider_cfg.get("api_key")
    return base_url, api_key


def _raw_models_url(base_url: str) -> str:
    base = str(base_url).rstrip("/")
    return f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"


def _raw_get_json(url: str, headers: dict[str, str]) -> Any | None:
    try:
        r = httpx.get(url, headers=headers, timeout=10.0)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        _log.debug("raw_proxy: GET %s failed: %s", url, exc)
        return None


def _raw_model_context(
    entry: dict[str, Any],
    config: dict[str, Any],
    requested_model: str,
    resolved_model: str,
) -> int | None:
    ctx = context_length_from_payload(entry, requested_model, resolved_model)
    if ctx:
        return ctx
    return get_configured_or_cached_num_ctx_for_model(config, requested_model)


# ---------------------------------------------------------------------------
#  GET /raw/v1/models
# ---------------------------------------------------------------------------

@router.get("/models")
async def list_models(request: Request):
    """Listet alle Modelle von allen konfigurierten OpenAI-kompatiblen Providern
    (gefiltert auf die dem verwendeten Token erlaubten Modelle)."""
    key_entry = _authenticate(request)
    _check_key_rate(key_entry)

    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}

    if not raw_cfg.get("enabled", False):
        raise HTTPException(status_code=404, detail="Raw proxy not enabled")

    def _fetch_all_models():
        all_models = []
        providers = config.get("providers") or {}

        for prov_name, prov_cfg in providers.items():
            if not isinstance(prov_cfg, dict):
                continue

            prov_type = str(prov_cfg.get("type", "ollama")).lower()
            if prov_type not in ("openai", "openai-compat", "deepseek"):
                continue

            base_url, api_key = _get_provider_url_and_key(prov_cfg)

            try:
                _b = base_url.rstrip("/")
                url = f"{_b}/models" if _b.endswith("/v1") else f"{_b}/v1/models"
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"

                r = httpx.get(url, headers=headers, timeout=10)
                r.raise_for_status()
                data = r.json()

                for m in data.get("data") or []:
                    model_id = m.get("id", "")
                    full_id = f"{prov_name}/{model_id}"
                    if model_id and _is_model_allowed(key_entry, full_id):
                        # Rohdaten möglichst durchreichen, aber Context normieren.
                        entry = dict(m)
                        entry["id"] = full_id
                        entry.setdefault("object", "model")
                        entry.setdefault("created", 0)
                        entry["owned_by"] = prov_name
                        ctx = _raw_model_context(entry, config, full_id, model_id)
                        if ctx:
                            entry["num_ctx"] = ctx
                            entry["context_length"] = ctx
                        all_models.append(entry)
            except Exception as e:
                _log.warning("Failed to fetch models from %s: %s", prov_name, e)
                continue
        return all_models

    from miniassistant.web.app import _chat_executor
    loop = asyncio.get_event_loop()
    all_models = await loop.run_in_executor(_chat_executor, _fetch_all_models)

    return JSONResponse({"object": "list", "data": all_models})


@router.get("/models/{model_id:path}")
async def get_model(request: Request, model_id: str):
    """Details zu einem Modell direkt vom ursprünglichen OpenAI-kompatiblen Provider."""
    key_entry = _authenticate(request)
    _check_key_rate(key_entry)

    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}
    if not raw_cfg.get("enabled", False):
        raise HTTPException(status_code=404, detail="Raw proxy not enabled")

    if not _is_model_allowed(key_entry, model_id):
        raise HTTPException(status_code=403, detail=f"Model not allowed via raw proxy: {model_id}")

    prov_name, prov_cfg = _get_provider_for_model(config, model_id)
    if not prov_cfg:
        raise HTTPException(status_code=404, detail=f"No provider found for model: {model_id}")

    prov_type = str(prov_cfg.get("type", "ollama")).lower()
    if prov_type not in ("openai", "openai-compat", "deepseek"):
        raise HTTPException(status_code=404, detail=f"Raw proxy supports only OpenAI-compatible providers: {model_id}")

    # Alias/Provider-Präfix auflösen, aber im Response die vom Client verwendete Raw-ID behalten.
    aliases = (prov_cfg.get("models") or {}).get("aliases") or {}
    lookup_model = model_id.split("/", 1)[1] if model_id.startswith(f"{prov_name}/") else model_id
    resolved_model = aliases.get(lookup_model, lookup_model)
    if resolved_model.startswith(f"{prov_name}/"):
        resolved_model = resolved_model[len(f"{prov_name}/"):]
    elif "/" in resolved_model:
        resolved_model = resolved_model.split("/", 1)[-1]

    base_url, api_key = _get_provider_url_and_key(prov_cfg)
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    def _fetch_model_detail():
        models_url = _raw_models_url(base_url)
        model_url = f"{models_url}/{quote(resolved_model, safe='/')}"
        entry = extract_model_payload(_raw_get_json(model_url, headers), model_id, resolved_model)
        if entry is None:
            listing = _raw_get_json(models_url, headers)
            entry = extract_model_payload(listing, model_id, resolved_model)
        if not isinstance(entry, dict):
            entry = {"id": model_id, "object": "model", "created": 0, "owned_by": prov_name}
        entry = dict(entry)
        entry["id"] = model_id
        entry.setdefault("object", "model")
        entry.setdefault("created", 0)
        entry["owned_by"] = prov_name
        ctx = _raw_model_context(entry, config, model_id, resolved_model) or DEFAULT_NUM_CTX
        entry["num_ctx"] = ctx
        entry["context_length"] = ctx
        return entry

    from miniassistant.web.app import _chat_executor
    loop = asyncio.get_event_loop()
    entry = await loop.run_in_executor(_chat_executor, _fetch_model_detail)
    return JSONResponse(entry)


# ---------------------------------------------------------------------------
#  POST /raw/v1/chat/completions
# ---------------------------------------------------------------------------

@router.post("/chat/completions")
async def chat_completions(request: Request):
    """Leitet Chat-Completion Request direkt an den Provider weiter."""
    key_entry = _authenticate(request)
    _check_key_rate(key_entry)
    
    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}
    
    if not raw_cfg.get("enabled", False):
        raise HTTPException(status_code=404, detail="Raw proxy not enabled")
    
    body = await request.json()
    model = body.get("model", "")
    
    if not model:
        raise HTTPException(status_code=400, detail="model parameter required")

    if not _is_model_allowed(key_entry, model):
        raise HTTPException(status_code=403, detail=f"Model not allowed via raw proxy: {model}")

    _key_name = str(key_entry.get("name") or "")

    # Provider für Modell finden
    prov_name, prov_cfg = _get_provider_for_model(config, model)
    if not prov_cfg:
        raise HTTPException(status_code=400, detail=f"No provider found for model: {model}")

    # Modell-Name auflösen (Alias → echter Modellname)
    prov_models = prov_cfg.get("models") or {}
    aliases = prov_models.get("aliases") or {}
    resolved_model = aliases.get(model, model)
    if "/" in resolved_model:
        resolved_model = resolved_model.split("/", 1)[-1]
    
    base_url, api_key = _get_provider_url_and_key(prov_cfg)
    
    # Body mit aufgelöstem Modellnamen kopieren
    body = {**body, "model": resolved_model}

    # --- Raum-Persona (SPEC: X-MA-Room => Persona wie Matrix-Raum, aber Passthrough) ---
    # Nur der Persona-System-Prompt kommt vor die Messages; tools/messages bleiben
    # unverändert, der Agent-Loop mit Host-Tools läuft weiterhin nie.
    room = _resolve_room(request, body, raw_cfg)
    body.pop("room", None)  # Client-Erweiterung, nie an den Provider weiterreichen
    _user = _resolve_user(request) if room else ""
    if room:
        # Beobachtendes Audit: mc_*-Werkzeuge laufen im Minecraft-Server, nie hier.
        # Gate: server.log_agent_actions. Response-Seitig siehe Non-Streaming-Pfad.
        try:
            from miniassistant.agent_actions_log import log_raw_request
            log_raw_request(config, room, _user, resolved_model, body.get("messages") or [])
        except Exception:
            _log.debug("raw_proxy: MC-Audit (Request) fehlgeschlagen", exc_info=True)
    if room and (raw_cfg.get("agent_context") or {}).get("persona", True):
        try:
            from miniassistant.web.app import _chat_executor as _persona_exec
            _loop = asyncio.get_event_loop()
            persona = await _loop.run_in_executor(
                _persona_exec,
                lambda: _build_room_persona(config, room, _user, resolved_model),
            )
            if persona:
                _inject_persona(body, persona)
                _log.info("raw_proxy: Persona-Kontext fuer Raum %r injiziert (%d Zeichen)", room, len(persona))
        except Exception as e:
            # Persona darf nie Raw-Verkehr blockieren: ohne Persona weiterleiten.
            _log.warning("raw_proxy: Persona fuer Raum %r fehlgeschlagen, Plain-Passthrough: %s", room, e)
    
    # Request an Provider weiterleiten
    _b = base_url.rstrip("/")
    url = f"{_b}/chat/completions" if _b.endswith("/v1") else f"{_b}/v1/chat/completions"
    headers = {
        "Content-Type": "application/json",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    
    stream = body.get("stream", False)
    
    # Timeout: kurze connect, lange read (Model-Laden bis 5 Min)
    _timeout = httpx.Timeout(connect=30.0, read=300.0, write=30.0, pool=300.0)

    from miniassistant.web.app import _chat_executor

    _t0 = time.monotonic()

    try:
        if stream:
            from miniassistant.chat_loop import _iter_with_keepalive
            _KEEPALIVE_SSE = 'data: {"choices":[{"delta":{},"index":0,"finish_reason":null}]}\n\n'

            def _upstream():
                """Sync-Generator: streamt vom Provider (Context bleibt offen).
                Fehler als SSE-Error-Chunk emittieren — die Response ist zu dem
                Zeitpunkt schon 200/gestartet, eine Exception ginge sonst unter."""
                try:
                    with httpx.Client(timeout=_timeout) as client:
                        with client.stream("POST", url, headers=headers, json=body) as r:
                            if r.status_code >= 400:
                                r.read()
                                _log.error("Raw proxy upstream error: %s %s", r.status_code, r.text[:200])
                                err = {"error": {"message": r.text[:500] or f"upstream status {r.status_code}",
                                                 "type": "upstream_error", "code": r.status_code}}
                                yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"
                                return
                            for chunk in r.iter_text():
                                yield chunk
                except Exception as e:
                    _log.error("Raw proxy stream error: %s", e)
                    err = {"error": {"message": str(e), "type": "server_error"}}
                    yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"

            def _stream_with_keepalive():
                for item in _iter_with_keepalive(_upstream):
                    if item is None:
                        yield _KEEPALIVE_SSE
                    else:
                        yield item

            async def _async_stream():
                """Sync-Generator im dedizierten Chat-Threadpool iterieren."""
                _loop = asyncio.get_event_loop()
                gen = _stream_with_keepalive()
                _sentinel = object()
                try:
                    while True:
                        chunk = await _loop.run_in_executor(_chat_executor, lambda: next(gen, _sentinel))
                        if chunk is _sentinel:
                            break
                        yield chunk
                finally:
                    _record_usage(config, resolved_model, "raw", _t0, _key_name)

            return StreamingResponse(
                _async_stream(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "X-Accel-Buffering": "no",
                },
            )
        else:
            # Non-Streaming Response — im Threadpool ausführen, damit Event-Loop frei bleibt
            loop = asyncio.get_event_loop()
            r = await loop.run_in_executor(
                _chat_executor,
                lambda: httpx.post(url, headers=headers, json=body, timeout=_timeout),
            )
            r.raise_for_status()
            _record_usage(config, resolved_model, "raw", _t0, _key_name)
            _resp = r.json()
            if room:
                try:
                    from miniassistant.agent_actions_log import log_raw_response
                    log_raw_response(config, room, _user, resolved_model, _resp)
                except Exception:
                    _log.debug("raw_proxy: MC-Audit (Response) fehlgeschlagen", exc_info=True)
            return JSONResponse(_resp)

    except httpx.HTTPStatusError as e:
        _log.error("Provider error: %s %s", e.response.status_code, e.response.text[:200])
        raise HTTPException(status_code=e.response.status_code, detail=e.response.text)
    except Exception as e:
        _log.error("Proxy error: %s", e)
        raise HTTPException(status_code=502, detail=str(e))


# ---------------------------------------------------------------------------
#  POST /raw/v1/completions (Text Completion, optional)
# ---------------------------------------------------------------------------

@router.post("/completions")
async def completions(request: Request):
    """Leidet Text-Completion Request direkt an den Provider weiter."""
    key_entry = _authenticate(request)
    _check_key_rate(key_entry)
    
    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}
    
    if not raw_cfg.get("enabled", False):
        raise HTTPException(status_code=404, detail="Raw proxy not enabled")
    
    body = await request.json()
    model = body.get("model", "")

    if not model:
        raise HTTPException(status_code=400, detail="model parameter required")

    if not _is_model_allowed(key_entry, model):
        raise HTTPException(status_code=403, detail=f"Model not allowed via raw proxy: {model}")

    prov_name, prov_cfg = _get_provider_for_model(config, model)
    if not prov_cfg:
        raise HTTPException(status_code=400, detail=f"No provider found for model: {model}")

    base_url, api_key = _get_provider_url_and_key(prov_cfg)
    _b = base_url.rstrip("/")
    url = f"{_b}/completions" if _b.endswith("/v1") else f"{_b}/v1/completions"

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    # Modell-Name auflösen (Alias → echt) und wie bei chat/completions in den Body schreiben
    aliases = (prov_cfg.get("models") or {}).get("aliases") or {}
    resolved_model = aliases.get(model, model)
    if "/" in resolved_model:
        resolved_model = resolved_model.split("/", 1)[-1]
    body = {**body, "model": resolved_model}

    from miniassistant.web.app import _chat_executor
    _t0 = time.monotonic()
    try:
        loop = asyncio.get_event_loop()
        r = await loop.run_in_executor(
            _chat_executor,
            lambda: httpx.post(url, headers=headers, json=body, timeout=120),
        )
        r.raise_for_status()
        _record_usage(config, resolved_model, "raw", _t0, str(key_entry.get("name") or ""))
        return JSONResponse(r.json())
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=e.response.text)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


# ---------------------------------------------------------------------------
#  POST /raw/v1/embeddings
# ---------------------------------------------------------------------------

@router.post("/embeddings")
async def embeddings(request: Request):
    """Leitet Embedding-Requests direkt an den Provider weiter (Paperless-RAG)."""
    key_entry = _authenticate(request)
    _check_key_rate(key_entry)

    config = load_config()
    raw_cfg = config.get("raw_proxy") or {}

    if not raw_cfg.get("enabled", False):
        raise HTTPException(status_code=404, detail="Raw proxy not enabled")

    body = await request.json()
    model = body.get("model", "")

    if not model:
        raise HTTPException(status_code=400, detail="model parameter required")

    if not _is_model_allowed(key_entry, model):
        raise HTTPException(status_code=403, detail=f"Model not allowed via raw proxy: {model}")

    prov_name, prov_cfg = _get_provider_for_model(config, model)
    if not prov_cfg:
        raise HTTPException(status_code=400, detail=f"No provider found for model: {model}")

    base_url, api_key = _get_provider_url_and_key(prov_cfg)
    _b = base_url.rstrip("/")
    url = f"{_b}/embeddings" if _b.endswith("/v1") else f"{_b}/v1/embeddings"

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    # Embeddings sind potenziell groß (Batch-Input), längeres Read-Timeout als bei completions
    _timeout = httpx.Timeout(connect=30.0, read=300.0, write=60.0, pool=60.0)

    aliases = (prov_cfg.get("models") or {}).get("aliases") or {}
    resolved_model = aliases.get(model, model)
    if "/" in resolved_model:
        resolved_model = resolved_model.split("/", 1)[-1]
    body = {**body, "model": resolved_model}

    from miniassistant.web.app import _chat_executor
    _t0 = time.monotonic()
    try:
        loop = asyncio.get_event_loop()
        r = await loop.run_in_executor(
            _chat_executor,
            lambda: httpx.post(url, headers=headers, json=body, timeout=_timeout),
        )
        r.raise_for_status()
        _record_usage(config, resolved_model, "raw", _t0, str(key_entry.get("name") or ""))
        return JSONResponse(r.json())
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=e.response.status_code, detail=e.response.text)
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))
