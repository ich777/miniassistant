"""
Ollama-API: Modelle auflisten, Modell-Details/Caps, Chat mit num_ctx, think und Tools.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any
from urllib.parse import quote

import httpx

_log = logging.getLogger("miniassistant.ollama_client")

DEFAULT_NUM_CTX = 65536
_NUM_CTX_CACHE: dict[str, tuple[float, int | None]] = {}
_NUM_CTX_CACHE_LOCK = threading.Lock()
_NUM_CTX_POSITIVE_TTL = 6 * 60 * 60
_NUM_CTX_NEGATIVE_TTL = 5 * 60
_NUM_CTX_PROBE_TIMEOUT = 2.0
_DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
_DEFAULT_PROVIDER_BASE_URLS = {
    "google": "https://generativelanguage.googleapis.com",
    "openai": "https://api.openai.com",
    "deepseek": "https://api.deepseek.com",
    "openai-compat": "http://127.0.0.1:8000",
    "anthropic": "https://api.anthropic.com",
}


def _auth_headers(api_key: str | None) -> dict[str, str]:
    """Erzeugt Authorization-Header wenn api_key gesetzt."""
    if api_key:
        return {"Authorization": f"Bearer {api_key}"}
    return {}


def list_models(base_url: str, api_key: str | None = None) -> list[dict[str, Any]]:
    """GET /api/tags – Liste aller Modelle."""
    url = f"{base_url.rstrip('/')}/api/tags"
    with httpx.Client(timeout=30.0, headers=_auth_headers(api_key)) as client:
        r = client.get(url)
        r.raise_for_status()
        data = r.json()
    return data.get("models") or []


def show_model(base_url: str, name: str, api_key: str | None = None) -> dict[str, Any]:
    """POST /api/show – Modell-Details inkl. capabilities."""
    url = f"{base_url.rstrip('/')}/api/show"
    with httpx.Client(timeout=30.0, headers=_auth_headers(api_key)) as client:
        r = client.post(url, json={"name": name})
        r.raise_for_status()
        return r.json()


def model_supports_thinking(base_url: str, name: str) -> bool:
    """True wenn das Modell Reasoning/Thinking unterstützt (für Anzeige in der Modellliste)."""
    n = (name or "").lower()
    
    # OpenAI Reasoning-Modelle automatisch erkennen
    if "o1-" in n or n.startswith("o1"):
        return True
    if "o3-" in n or n.startswith("o3"):
        return True
    if "o4-" in n or n.startswith("o4"):
        return True
    
    # Heuristik: bekannte Reasoning-Modelle (funktioniert für Ollama, vLLM, llama.cpp, etc.)
    if "r1" in n or "reasoning" in n or "deepseek-r1" in n:
        return True
    if "qwen3" in n and ("80k" in n or "14b" in n):
        return True
    if "phi4-reasoning" in n:
        return True
    
    # Nur für Ollama: /api/show aufrufen
    try:
        info = show_model(base_url, name)
        caps = info.get("capabilities") or []
        if isinstance(caps, list) and ("thinking" in caps or "reasoning" in caps):
            return True
    except Exception:
        # show_model schlägt fehl (z.B. bei vLLM, OpenAI API) → Heuristik verwenden
        pass
    return False


def model_supports_tools(base_url: str, name: str) -> bool:
    """True wenn das Modell Tool/Function-Calling unterstützt. Sonst Tools nicht mitschicken (z. B. DeepSeek-R1 offiziell → 400).
    Default: True — die meisten modernen Modelle unterstützen Tools, melden es aber nicht in capabilities.
    Nur explizit bekannte Ausnahmen werden geblockt."""
    n = (name or "").lower()
    # Blocklist: Modelle die bei Tool-Calls 400/Fehler werfen
    _NO_TOOLS = ("deepseek-r1", "phi4-reasoning")
    for pattern in _NO_TOOLS:
        if pattern in n:
            # Ausnahme: Community-Varianten mit explizitem Tool-Support
            if "tool-calling" in n or "tool_calling" in n:
                return True
            return False
    try:
        info = show_model(base_url, name)
        caps = info.get("capabilities") or []
        if isinstance(caps, list) and ("tool_use" in caps or "tools" in caps):
            return True
    except Exception:
        pass
    # Default True — die meisten Modelle (qwen3, gemma3, llama3, mistral, etc.) können Tools
    return True


def model_supports_vision(base_url: str, name: str) -> bool:
    """True wenn das Modell Vision/Bildanalyse unterstützt (z.B. llava, gemma3, minicpm-v)."""
    try:
        info = show_model(base_url, name)
        caps = info.get("capabilities") or []
        if isinstance(caps, list) and ("vision" in caps or "image" in caps):
            return True
    except Exception:
        pass
    # Heuristik: bekannte Vision-Modelle
    n = (name or "").lower()
    _VISION_PATTERNS = ("llava", "gemma3", "minicpm-v", "llama3.2-vision", "bakllava", "moondream", "nanollava")
    return any(p in n for p in _VISION_PATTERNS)


def get_vision_models(config: dict[str, Any]) -> list[str]:
    """Gibt die Liste der Vision-Modelle zurück (kann leer sein)."""
    val = config.get("vision") or []
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        m = (val.get("model") or "").strip()
        return [m] if m else []
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def get_image_generation_models(config: dict[str, Any]) -> list[str]:
    """Gibt die Liste der Image-Generation-Modelle zurück (kann leer sein)."""
    val = config.get("image_generation") or []
    if isinstance(val, list):
        return val
    if isinstance(val, dict):
        m = (val.get("model") or "").strip()
        return [m] if m else []
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def _find_provider(providers: dict[str, Any], name: str) -> str | None:
    """Case-insensitive Provider-Lookup. Gibt den echten Key zurück oder None."""
    if not name:
        return None
    if name in providers:
        return name
    lower = name.lower()
    for key in providers:
        if key.lower() == lower:
            return key
    return None


def _split_provider_prefix(model: str) -> tuple[str | None, str]:
    """Extrahiert Provider-Präfix aus Modellname. 'ollama2/llama3:8b' → ('ollama2', 'llama3:8b'). 'qwen3:14b' → (None, 'qwen3:14b')."""
    if not model or "/" not in model:
        return None, model or ""
    prefix, _, name = model.partition("/")
    # Nur als Provider werten wenn kein Punkt/Doppelpunkt im Prefix (sonst ist es z.B. ein Registry-Pfad)
    if "." in prefix or ":" in prefix:
        return None, model
    return prefix, name


def get_provider_config(config: dict[str, Any], model: str | None = None) -> tuple[dict[str, Any], str | None]:
    """Gibt (provider_cfg, clean_model_name) zurück. Löst Provider-Präfix auf (case-insensitive).
    'ollama2/llama3:8b' → (providers['ollama2'], 'llama3:8b')
    'qwen3:14b' → (providers['ollama'], 'qwen3:14b')
    None → (providers['ollama'], None)"""
    providers = config.get("providers") or {}
    if not model:
        default_name = next(iter(providers), "ollama")
        return providers.get(default_name) or {}, None
    prefix, clean = _split_provider_prefix(model)
    if prefix:
        real_key = _find_provider(providers, prefix)
        if real_key:
            return providers[real_key], clean
    # Kein Prefix oder Prefix nicht gefunden → Default-Provider
    default_name = next(iter(providers), "ollama")
    return providers.get(default_name) or {}, model


def resolve_model(config: dict[str, Any], model: str | None, _depth: int = 0) -> str | None:
    """Ersetzt Alias durch echten Modellnamen. Provider-Präfix wird durchgereicht (z.B. 'ollama2/big' → 'ollama2/llama3.3:70b').
    Ohne Prefix: sucht Alias in ALLEN Providern. Bei Duplikat → Default-Provider gewinnt.
    _depth: recursion guard against circular aliases (max 10)."""
    if _depth > 10:
        _log.warning("resolve_model: max recursion depth reached for model=%s (circular alias?)", model)
        return model
    if not model:
        models_cfg = config.get("models") or {}
        default = models_cfg.get("default")
        if not default:
            return None
        # Default kann selbst ein Alias sein → auflösen
        return resolve_model(config, default, _depth + 1)
    prefix, clean = _split_provider_prefix(model)
    providers = config.get("providers") or {}
    if prefix:
        real_key = _find_provider(providers, prefix)
        if real_key:
            prov_models = providers[real_key].get("models") or {}
            aliases = prov_models.get("aliases") or {}
            # Alias-Ketten rekursiv auflösen (wie im prefixlosen Pfad), Zyklen-Guard via _depth
            resolved = clean
            while _depth < 10 and resolved in aliases and aliases[resolved] != resolved:
                resolved = aliases[resolved]
                _depth += 1
            return f"{real_key}/{resolved}"
    # Kein Prefix → Alias in allen Providern suchen
    default_name = next(iter(providers), "ollama")
    # Zuerst Default-Provider prüfen (hat Priorität bei Duplikaten)
    default_prov = providers.get(default_name) or {}
    default_aliases = (default_prov.get("models") or {}).get("aliases") or {}
    if model in default_aliases:
        resolved = default_aliases[model]
        # Guard against circular aliases (alias points back to itself or to another alias chain)
        if resolved != model:
            return resolve_model(config, resolved, _depth + 1)
        return resolved
    # Dann alle anderen Provider durchsuchen
    for prov_name, prov_cfg in providers.items():
        if prov_name == default_name:
            continue
        prov_aliases = (prov_cfg.get("models") or {}).get("aliases") or {}
        if model in prov_aliases:
            resolved = prov_aliases[model]
            return f"{prov_name}/{resolved}"
    # Kein Alias gefunden → Modellname direkt zurückgeben
    return model


def canonical_model_name(config: dict[str, Any], model: str | None) -> str:
    """Kanonische 'provider/realmodel'-Form für Usage-Tracking.

    Damit derselbe Backend-Modell immer GLEICH erscheint — egal ob mit Prefix
    (Subagent/Vision: 'llama-swap/x') oder ohne (Default-Provider-Alias: 'x')
    aufgerufen. Alias wird aufgelöst, dann Besitzer-Provider vorangestellt.
    Pseudo-Modelle die zu keinem Provider gehören (z.B. TTS 'wyoming') bleiben
    unverändert."""
    if not model:
        return model or ""
    resolved = resolve_model(config, model) or model
    providers = config.get("providers") or {}
    prefix, clean = _split_provider_prefix(resolved)
    if prefix:
        real = _find_provider(providers, prefix)
        return f"{real}/{clean}" if real else resolved

    def _owns(prov_cfg: dict[str, Any], name: str) -> bool:
        pm = prov_cfg.get("models") or {}
        names: set[str] = set()
        if pm.get("default"):
            names.add(pm["default"])
        al = pm.get("aliases") or {}
        names.update(al.keys())
        names.update(al.values())
        names.update(pm.get("list") or [])
        return name in names

    # Besitzer-Provider suchen (Default zuerst, da Insertion-Order)
    for pname, pcfg in providers.items():
        if isinstance(pcfg, dict) and _owns(pcfg, clean):
            return f"{pname}/{clean}"
    return resolved  # unbekannt (z.B. TTS-Stimme) → unverändert


def get_provider_type(config: dict[str, Any], model_name: str) -> str:
    """Provider-Typ für ein Modell: 'ollama' (default), 'claude-code', etc."""
    prov, _ = get_provider_config(config, model_name)
    return str(prov.get("type", "ollama")).lower().strip()


def get_options_for_model(config: dict[str, Any], model_name: str) -> dict[str, Any]:
    """Optionen für ein Modell: Provider-globale options + model_options[model]. Provider wird aus Präfix aufgelöst."""
    prov, clean = get_provider_config(config, model_name)
    base = dict(prov.get("options") or {})
    per_model = prov.get("model_options") or {}
    lookup_name = clean or model_name
    if isinstance(per_model, dict) and lookup_name:
        overlay = per_model.get(lookup_name)
        if isinstance(overlay, dict):
            base = {**base, **overlay}
    # 'think' ist kein Ollama-Option sondern Top-Level-Parameter → nicht in options mitschicken
    base.pop("think", None)
    # 'slot_cache' ist ein MA-internes Flag — nicht an Ollama/llama.cpp senden
    base.pop("slot_cache", None)
    # 'image_edit_strength' ist MA-intern (Image-Edit) — kein Chat-Option
    base.pop("image_edit_strength", None)
    # num_ctx=0 bedeutet "nicht setzen, Server-Default nutzen"
    if "num_ctx" in base and not base["num_ctx"]:
        base.pop("num_ctx")
    return base


def get_image_edit_strength_for_model(config: dict[str, Any], model_name: str) -> float:
    """Edit-Strength (img2img denoise) für ein Image-Edit-Modell.

    Präzedenz (spezifisch → allgemein):
      1. model_options[model].image_edit_strength  (pro Modell — empfohlen)
      2. provider.image_edit_strength              (pro Provider)
      3. top-level config.image_edit_strength      (global)
      4. 1.0                                        (Default: voller Denoise)

    Hintergrund: qwen-image-edit & andere Edit-Pipelines auf sd-server sind ~bimodal —
    <1.0 ankert am Input (kein Edit), 1.0 lässt die Instruktion greifen. Andere Backends
    (echte img2img) wollen evtl. 0.5-0.8. Darum pro Modell konfigurierbar."""
    prov, clean = get_provider_config(config, model_name)
    per_model = prov.get("model_options") or {}
    lookup = clean or model_name
    if isinstance(per_model, dict) and lookup:
        overlay = per_model.get(lookup)
        if isinstance(overlay, dict) and overlay.get("image_edit_strength") is not None:
            return float(overlay["image_edit_strength"])
    if prov.get("image_edit_strength") is not None:
        return float(prov["image_edit_strength"])
    if config.get("image_edit_strength") is not None:
        return float(config["image_edit_strength"])
    return 1.0


def get_base_url_for_model(config: dict[str, Any], model_name: str) -> str:
    """Base-URL des Providers für ein Modell. Provider wird aus Präfix aufgelöst."""
    prov, _ = get_provider_config(config, model_name)
    return prov.get("base_url", "http://127.0.0.1:11434")


def get_api_key_for_model(config: dict[str, Any], model_name: str) -> str | None:
    """API-Key des Providers für ein Modell. None wenn kein Key konfiguriert."""
    prov, _ = get_provider_config(config, model_name)
    return prov.get("api_key") or None


def _num_ctx_cache_get(key: str) -> tuple[bool, int | None]:
    """True wenn der Schlüssel gültig gecacht ist. None = erkannt 'nichts gefunden'."""
    with _NUM_CTX_CACHE_LOCK:
        entry = _NUM_CTX_CACHE.get(key)
        if entry is None:
            return False, None
        cached_at, value = entry
        ttl = _NUM_CTX_POSITIVE_TTL if value else _NUM_CTX_NEGATIVE_TTL
        if time.monotonic() - cached_at < ttl:
            return True, value
        _NUM_CTX_CACHE.pop(key, None)
        return False, None


def _num_ctx_cache_set(key: str, value: int | None) -> None:
    with _NUM_CTX_CACHE_LOCK:
        _NUM_CTX_CACHE[key] = (time.monotonic(), value)


def _http_json_get(url: str, headers: dict[str, str] | None = None) -> Any | None:
    try:
        r = httpx.get(url, headers=headers or {}, timeout=_NUM_CTX_PROBE_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        _log.debug("num_ctx probe GET %s failed: %s", url, exc)
        return None


def _http_json_post(url: str, payload: dict[str, Any], headers: dict[str, str] | None = None) -> Any | None:
    try:
        r = httpx.post(url, json=payload, headers=headers or {}, timeout=_NUM_CTX_PROBE_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as exc:
        _log.debug("num_ctx probe POST %s failed: %s", url, exc)
        return None


def _effective_provider_base_url(prov: dict[str, Any], prov_type: str) -> str:
    """Provider-Basis-URL; ersetzt den Config-Default, wenn für Nicht-Ollama-Provider keine URL gesetzt wurde."""
    base = str(prov.get("base_url") or "").strip().rstrip("/")
    fallback = _DEFAULT_PROVIDER_BASE_URLS.get(prov_type, _DEFAULT_OLLAMA_BASE_URL)
    if not base or (base == _DEFAULT_OLLAMA_BASE_URL and prov_type != "ollama"):
        return fallback
    return base


def _as_positive_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


def _is_context_field_name(name: Any) -> bool:
    k = str(name or "").lower().replace("-", "_").replace(" ", "_")
    if k in {
        "context", "n_ctx", "num_ctx", "context_length", "context_window",
        "context_window_size", "max_context_length", "max_position_embeddings",
        "input_token_limit", "max_input_tokens", "max_prompt_tokens", "prompt_capacity",
    }:
        return True
    if k.startswith("max_context"):
        return True
    return "context" in k and any(x in k for x in ("length", "window", "size", "token", "capacity"))


def _normalize_model_id(name: Any) -> str:
    n = str(name or "").strip().lower()
    if n.startswith("models/"):
        n = n[len("models/"):]
    return n


def _model_hints(*names: str) -> set[str]:
    hints: set[str] = set()
    for name in names:
        n = _normalize_model_id(name)
        if not n:
            continue
        hints.add(n)
        if "/" in n:
            hints.add(n.rsplit("/", 1)[-1])
    return {x for x in hints if x}


def _model_entry_matches(entry: Any, hints: set[str]) -> bool:
    if not isinstance(entry, dict):
        return False
    raw = entry.get("id") or entry.get("name") or entry.get("model") or ""
    n = _normalize_model_id(raw)
    if not n:
        return False
    variants = {n}
    if "/" in n:
        variants.add(n.rsplit("/", 1)[-1])
    return bool(variants & hints)


def _first_context_length(payload: Any, hints: set[str], depth: int = 0) -> int | None:
    """Tastet Provider-Antworten nach einem plausiblen Context-Window-Feld ab."""
    if payload is None or depth > 7:
        return None
    if isinstance(payload, dict):
        for key, value in payload.items():
            if _is_context_field_name(key):
                n = _as_positive_int(value)
                if n:
                    return n
        for value in payload.values():
            n = _first_context_length(value, hints, depth + 1)
            if n:
                return n
        return None
    if isinstance(payload, list):
        if hints:
            for item in payload:
                if _model_entry_matches(item, hints):
                    n = _first_context_length(item, hints, depth + 1)
                    if n:
                        return n
            return None
        for item in payload:
            n = _first_context_length(item, hints, depth + 1)
            if n:
                return n
    return None


def _num_ctx_cache_key(config: dict[str, Any], model_name: str | None) -> str:
    resolved = resolve_model(config, model_name) or model_name or ""
    prov, api_model = get_provider_config(config, resolved)
    prov_type = str(prov.get("type", "ollama")).lower().strip()
    return f"{prov_type}|{_effective_provider_base_url(prov, prov_type)}|{api_model or resolved}"


def _llama_swap_root_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.lower().endswith("/v1"):
        base = base[:-len("/v1")].rstrip("/")
    return base


def _model_is_unloaded_from_payload(payload: Any, *model_names: str) -> bool:
    """True nur wenn ein Modell-Eintrag explizit als nicht geladen gemeldet wird."""
    entry = extract_model_payload(payload, *model_names)
    if entry is None:
        return True
    if not isinstance(entry, dict):
        return False
    status = entry.get("status")
    value = status.get("value") if isinstance(status, dict) else status
    return str(value or "").lower() == "unloaded"


def _probe_num_ctx_for_model(config: dict[str, Any], model_name: str | None) -> tuple[int | None, bool]:
    """Liest Context-Feld providerseitig. Returns (value, should_cache)."""
    resolved = resolve_model(config, model_name) or model_name or ""
    if not resolved:
        return None, True
    prov, api_model = get_provider_config(config, resolved)
    model = (api_model or resolved or "").strip()
    if not model:
        return None, True
    prov_type = str(prov.get("type", "ollama")).lower().strip()
    base_url = _effective_provider_base_url(prov, prov_type)
    api_key = prov.get("api_key")
    hints = _model_hints(model, resolved, model_name or "")

    if prov_type == "ollama":
        data = _http_json_post(f"{base_url}/api/show", {"name": model}, headers=_auth_headers(api_key))
        return _first_context_length(data, hints), True

    if prov_type in ("openai", "openai-compat", "deepseek"):
        from miniassistant.openai_client import _api_headers as _oai_headers, _api_url as _oai_url

        headers = _oai_headers(api_key or "")
        model_path = quote(model, safe="/")
        models_url = _oai_url(base_url, "/models")
        list_data = None
        for url in (f"{models_url}/{model_path}", models_url):
            data = _http_json_get(url, headers)
            if url == models_url:
                list_data = data
            ctx = _first_context_length(data, hints)
            if ctx:
                return ctx, True

        # llama-swap: loaded models expose n_ctx upstream even if the main model list omits it.
        if prov_type == "openai-compat":
            swap_base = _llama_swap_root_url(base_url)
            model_path = quote(model, safe="/")
            for url in (f"{swap_base}/upstream/{model_path}/models", f"{swap_base}/upstream/{model_path}/slots"):
                ctx = _first_context_length(_http_json_get(url, headers), hints)
                if ctx:
                    return ctx, True

        # Model unloaded: no context reported yet. Don't persist the fallback for this provider.
        if prov_type == "openai-compat" and list_data is not None and _model_is_unloaded_from_payload(list_data, *hints):
            return None, False
        return None, True

    if prov_type == "google":
        if not api_key:
            return None, True
        from miniassistant.google_client import GOOGLE_API_VERSION, _api_headers as _google_headers

        headers = _google_headers(api_key)
        model_path = quote(model, safe="/")
        for url in (f"{base_url}/{GOOGLE_API_VERSION}/models/{model_path}", f"{base_url}/{GOOGLE_API_VERSION}/models"):
            ctx = _first_context_length(_http_json_get(url, headers), hints)
            if ctx:
                return ctx, True
        return None, True

    if prov_type == "anthropic":
        if not api_key:
            return None, True
        from miniassistant.claude_client import _api_headers as _anth_headers

        headers = _anth_headers(api_key)
        model_path = quote(model, safe="/")
        for url in (f"{base_url}/v1/models/{model_path}", f"{base_url}/v1/models"):
            ctx = _first_context_length(_http_json_get(url, headers), hints)
            if ctx:
                return ctx, True

    return None, True


def _configured_num_ctx_for_model(config: dict[str, Any], model_name: str | None) -> int | None:
    """Explizit konfigurierter num_ctx – auch wenn der Aufrufer einen Alias nutzt."""
    seen: set[str] = set()
    for name in (model_name or "", resolve_model(config, model_name) or ""):
        if not name or name in seen:
            continue
        seen.add(name)
        opts = get_options_for_model(config, name)
        num = _as_positive_int(opts.get("num_ctx"))
        if num:
            return num
        prov, _ = get_provider_config(config, name)
        num = _as_positive_int(prov.get("num_ctx"))
        if num:
            return num
    return None


def get_num_ctx_for_model(config: dict[str, Any], model_name: str) -> int:
    """Context-Größe: model_option, Provider-Option, dann Provider-API (gecacht), sonst DEFAULT_NUM_CTX.
    0 bedeutet 'nicht gesetzt / Server-Default' und wird ignoriert."""
    num = _configured_num_ctx_for_model(config, model_name)
    if num:
        return num

    cache_key = _num_ctx_cache_key(config, model_name)
    hit, value = _num_ctx_cache_get(cache_key)
    if hit:
        return value or DEFAULT_NUM_CTX

    value, should_cache = _probe_num_ctx_for_model(config, model_name)
    if should_cache:
        _num_ctx_cache_set(cache_key, value)
    return value or DEFAULT_NUM_CTX


def context_length_from_payload(payload: Any, *model_names: str) -> int | None:
    """Context-Feld aus einem Provider-Modellobjekt oder einer Modell-Liste extrahieren."""
    return _first_context_length(payload, _model_hints(*model_names))


def extract_model_payload(payload: Any, *model_names: str) -> Any | None:
    """Modellobjekt aus Detail- oder Listen-Antwort holen, ohne dabei Context zu interpretieren."""
    data = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
    hints = _model_hints(*model_names)
    if isinstance(data, list):
        for item in data:
            if _model_entry_matches(item, hints):
                return item
        return None
    return data


def get_configured_or_cached_num_ctx_for_model(config: dict[str, Any], model_name: str) -> int | None:
    """num_ctx ohne Provider-Call: nur wenn explizit gesetzt oder bereits beim letzten Chat ermittelt."""
    num = _configured_num_ctx_for_model(config, model_name)
    if num:
        return num
    hit, value = _num_ctx_cache_get(_num_ctx_cache_key(config, model_name))
    return value if hit else None


def get_think_for_model(config: dict[str, Any], model_name: str) -> bool | str | None:
    """Think-Modus für ein Modell: model_options[model].think überschreibt Provider.think. None = nicht gesetzt.
    think=True → Thinking an. String (z.B. "high") → zusätzlich reasoning_effort für OpenAI-kompatible Provider.
    Bei aktiviertem Thinking wird zusätzlich geprüft ob das Modell Thinking unterstützt."""
    # Erst aus model_options lesen (think dort wurde schon aus options entfernt, direkt aus model_options holen)
    prov, clean = get_provider_config(config, model_name)
    per_model = prov.get("model_options") or {}
    lookup = clean or model_name
    model_cfg = per_model.get(lookup) if isinstance(per_model, dict) and lookup else None
    val = None
    if isinstance(model_cfg, dict):
        val = model_cfg.get("think")
    if val is None:
        val = prov.get("think")
    if val is None:
        return None
    if val is False:
        # Explizit deaktiviert → immer senden (z.B. für deepseek-r1)
        return False
    # think=True/String: nur senden wenn Modell Thinking unterstützt
    base_url = prov.get("base_url", "http://127.0.0.1:11434")
    api_name = clean or model_name
    if not model_supports_thinking(base_url, api_name):
        return None
    if isinstance(val, str) and val.strip():
        return val.strip().lower()
    return True


def get_tools_schema(
    config: dict[str, Any],
    *,
    allow: set[str] | None = None,
    group_allow: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Tool-Schema für exec, optional web_search, optional schedule, optional invoke_model (Subagenten).
    allow: Lazy-Keyword-Gating (nur Built-ins). MCP-Tools (mcp_*) bleiben IMMER drin — ihre
    Namen sind config-dynamisch, und grammar-constrained Server (llama.cpp/vLLM) können nur
    Tool-Namen emittern die im Request standen; ohne Schema ist der Call dort schlicht illegal.
    group_allow: Raum-Whitelist (Group-Mode). MCP-Tools dürfen nur mit, wenn der Raum sie
    explizit nennt (exakter Tool-Name oder Server-Präfix 'mcp_<server>')."""
    any_subagents = bool(config.get("subagents")) or any(
        (p.get("models") or {}).get("subagents")
        for p in (config.get("providers") or {}).values()
        if isinstance(p, dict)
    )
    schema = _tools_schema(
        config,
        config.get("scheduler"),
        subagents=any_subagents,
    )

    def _nm(t: dict[str, Any]) -> str:
        return (t.get("function") or {}).get("name", "")

    if allow is not None:
        schema = [t for t in schema if _nm(t) in allow or _nm(t).startswith("mcp_")]
    if group_allow is not None:
        from miniassistant.group_rooms import group_tool_allowed
        from miniassistant import mcp_client

        def _group_ok(t: dict[str, Any]) -> bool:
            n = _nm(t)
            if not group_tool_allowed(n, group_allow):
                return False
            # Owner-Gate pro Server (mcp_servers.<name>.expose_to_groups, Default aus)
            return not n.startswith("mcp_") or mcp_client.allows_in_groups(config, n)

        schema = [t for t in schema if _group_ok(t)]
    return schema


def _tools_schema(
    config: dict[str, Any],
    scheduler_cfg: dict[str, Any] | None = None,
    *,
    subagents: bool = False,
) -> list[dict[str, Any]]:
    """Ollama-kompatibles Tool-Schema für exec, optional web_search, schedule, invoke_model (Subagenten)."""
    schema = [
        {
            "type": "function",
            "function": {
                "name": "exec",
                "description": "Execute a shell command. Use for file operations, package management, services, system queries. Do not use sudo when running as root.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "Shell command to run (e.g. ls -la, cat /etc/hostname)"},
                    },
                    "required": ["command"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "wait",
                "description": (
                    "Pause this session N seconds (max 600), then continue automatically. Use ONLY after starting a "
                    "background process via `exec` (build, download) — user sees a countdown, then you check progress. "
                    "NEVER after synchronous tools (invoke_model, web_search, read_url, check_url) — their results "
                    "arrive immediately. Unknown duration → `watch`; future/recurring → `schedule`."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "seconds": {"type": "integer", "description": "Seconds to wait (1–600)"},
                        "reason": {"type": "string", "description": "What you are waiting for (shown as status, e.g. 'Build fertig', 'Download abgeschlossen')"},
                    },
                    "required": ["seconds"],
                },
            },
        },
    ]
    search_engines = config.get("search_engines") or {}
    if search_engines:
        engine_ids = list(search_engines.keys())
        default_id = config.get("default_search_engine") or (engine_ids[0] if engine_ids else None)
        strategy = (config.get("search_engine_strategy") or "first").strip().lower()
        if strategy == "specific":
            desc = "Search the web via SearXNG. Use engine '" + (default_id or "") + "' only — do NOT use other engines."
        elif strategy == "random":
            desc = "Search the web via SearXNG. Available engines: " + ", ".join(engine_ids) + ". A random engine is selected automatically — omit the engine parameter unless the user explicitly requests one."
        else:  # first (default)
            desc = "Search the web via SearXNG. Available engines: " + ", ".join(engine_ids) + ". Default is '" + (default_id or "") + "'. Only specify engine if the user explicitly requests a different one."
        if any("vpn" in k.lower() for k in engine_ids):
            desc += (
                " **Routing:** if the user requests a specific connection/VPN, apply the matching engine to ALL "
                "subsequent web_search calls AND the matching proxy to ALL read_url calls until told otherwise."
            )
        schema.append({
            "type": "function",
            "function": {
                "name": "web_search",
                "description": desc,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "engine": {"type": "string", "description": "Optional. Engine id (e.g. main, vpn). Omit to use default."},
                        "categories": {"type": "string", "description": "Optional. SearXNG category: 'images', 'videos', 'news', 'music', 'files'. Use 'images' to find pictures — results include img_src (direct image URL) which you can download with exec (wget/curl) and send via send_image."},
                    },
                    "required": ["query"],
                },
            },
        })
    schema.append({
        "type": "function",
        "function": {
            "name": "check_url",
            "description": "Check if a URL is reachable (follows redirects). ONLY when the user explicitly asks to verify/check links — not for every mentioned link.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Full URL to check (e.g. https://example.org). Do not add www unless the user gave it."},
                },
                "required": ["url"],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "read_url",
            "description": (
                "Read a URL as clean text (HTML auto-converted). Try the FULL URL including query/number first; "
                "set js=true only if plain fetch returns empty (SPA). CANNOT fill forms or click — for that use "
                "exec+Playwright (docs/WEB_FETCHING.md). Never guess URLs from memory — web_search first. "
                "Large output: read the next chunk via offset (see truncation marker) instead of one giant call; "
                "read only as much as the task needs."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Full URL to read (e.g. https://en.wikipedia.org/wiki/Topic)"},
                    "proxy": {"type": "string", "description": "Proxy name to use (from configured proxies). Omit to use the default proxy or direct connection."},
                    "js": {"type": "boolean", "description": "Set true for JS-heavy pages (SPAs, React/Vue/Angular apps) that need browser rendering. Only use when plain fetch returns empty or minimal content. Requires Playwright to be installed."},
                    "max_chars": {"type": "integer", "description": "Max characters per call (default 8000). Capped to what fits the model's context window. For large documents read in successive chunks via offset, not one giant call."},
                    "offset": {"type": "integer", "description": "Character offset to start from (default 0). Use the value shown in the truncation marker to read the next part of a large document."},
                },
                "required": ["url"],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "download_file",
            "description": (
                "Download a binary file (image/PDF/archive) to disk — use INSTEAD of exec curl/wget: sends "
                "browser headers, auto-Referer for Wikimedia/Imgur/Reddit, TLS impersonation on 403/429. "
                "Wikimedia Commons: get the real upload URL from the MediaWiki API first "
                "(api.php?action=query&titles=File:NAME&prop=imageinfo&iiprop=url&format=json)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Direct URL to the file (must end in the file's real path, not a viewer/gallery page)."},
                    "path": {"type": "string", "description": "Save path. Relative paths land inside the workspace. Absolute paths must already be inside workspace. Include extension (.jpg/.pdf/etc)."},
                    "referer": {"type": "string", "description": "Optional Referer header. Auto-set for upload.wikimedia.org/imgur.com/redditmedia.com — only set manually if a CDN demands a specific source page."},
                    "max_bytes": {"type": "integer", "description": "Max bytes to accept (default 50 MB). Reject larger files."},
                    "timeout": {"type": "number", "description": "Timeout seconds (default 60)."},
                    "proxy": {"type": "string", "description": "Proxy name from configured proxies. Omit for default/direct."},
                },
                "required": ["url", "path"],
            },
        },
    })
    if scheduler_cfg in (None, False) or scheduler_cfg is True or (isinstance(scheduler_cfg, dict) and scheduler_cfg.get("enabled", True)):
        schema.append({
            "type": "function",
            "function": {
                "name": "schedule",
                "description": "Manage scheduled tasks (geplante Jobs, Benachrichtigungen, Erinnerungen). ALWAYS use this instead of cron/crontab! action='create'/'list'/'remove'. To edit: list → remove old → create new (never leave old job running).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["create", "list", "remove"], "description": "create (default), list, or remove"},
                        "prompt": {"type": "string", "description": "Plain language task — write WHAT to do, never shell commands, tool syntax, or pre-written answers."},
                        "command": {"type": "string", "description": "Shell command to run (optional). Output is included in prompt context if both set."},
                        "when": {"type": "string", "description": "Cron 5 fields in local system time (e.g. '30 7 * * *' = 7:30) or 'in 30 minutes' / 'in 1 hour'"},
                        "client": {"type": "string", "description": "Delivery target: 'matrix', 'discord', 'telegram', or 'none' (run but don't send anywhere). Omit to inherit current context (Matrix Room ID / Discord Channel ID / Telegram Chat ID shown in system prompt). If Platform is 'web' or 'api': ask the user which room/channel to deliver to, or use 'none' if they don't want a notification."},
                        "once": {"type": "boolean", "description": "true = run once then delete (use for reminders, one-time notifications, 'einmalig', 'remind me once'). false = recurring. 'in N minutes/hours' is always once."},
                        "model": {"type": "string", "description": "Model name or alias for the prompt (e.g. 'qwen3', 'ollama-online/kimi-k2.5'). Default: current default model. Use this to control cost and capability."},
                        "id": {"type": "string", "description": "Job ID (or prefix) for action='remove'."},
                    },
                    "required": [],
                },
            },
        })
    schema.append({
        "type": "function",
        "function": {
            "name": "search_chat_history",
            "description": (
                "Search the chat history of the CURRENT room for a keyword/phrase (regex: /pattern/). "
                "Only on explicit search requests ('such in chat nach X', 'was hat Alice über Z gesagt') — never proactively."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keyword or phrase to find. Wrap in /…/ for regex."},
                    "max_scan": {"type": "integer", "description": "How many past messages to scan (10–500, default 200). Higher = slower but catches older mentions."},
                },
                "required": ["query"],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "get_user_profile",
            "description": (
                "Fetch a user's display name and avatar by platform ID (GROUP-ROOMS only, matrix/discord). "
                "matrix → `@user:server.tld`, discord → numeric ID string. "
                "Returns display_name + avatar_path — pass that path to `invoke_model(image_path=…)` for editing."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "user_id": {"type": "string", "description": "Platform ID (matrix: @user:server, discord/telegram: numeric)"},
                },
                "required": ["user_id"],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "read_recent_messages",
            "description": (
                "Fetch the last N messages of the CURRENT chat room (Matrix/Discord), oldest→newest with sender. "
                "Use when the user references prior context you did not see ('was sagst du dazu', 'lies das oben')."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "How many messages to fetch (1–100, default 20)."},
                },
                "required": [],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "get_room_last_fire",
            "description": (
                "Load the last automated fire (webhook/schedule) of the CURRENT room including its full saved output. "
                "Use when the user references a prior automated message ('das von vorhin', 'die letzte Mail') — "
                "the system prompt only shows pointers, this tool loads the content."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["any", "webhook", "schedule"], "description": "'any' (default, picks most recent), 'webhook' only, or 'schedule' only"},
                },
                "required": [],
            },
        },
    })
    wh_cfg = config.get("webhooks")
    if isinstance(wh_cfg, dict) and wh_cfg.get("enabled"):
        schema.append({
            "type": "function",
            "function": {
                "name": "webhook",
                "description": (
                    "Manage HTTP-triggered autonomous tasks. Actions: 'create', 'list', 'remove', 'info', 'last_output'. "
                    "Default 'prompt' runs on each fire; callers can add 'prompt'/'extra_context' per POST; empty default = open webhook. "
                    "BEFORE creating, ASK the user for anything unclear: default prompt (or open), delivery target "
                    "(room/channel or silent), name. PROMPT WORDING: the bot's response is auto-delivered — describe WHAT "
                    "to produce, never 'send it'/'post it'. After create: show token + POST URL exactly once. Details: WEBHOOKS.md."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "enum": ["create", "list", "remove", "info", "last_output"], "description": "create (default), list, remove, info, last_output"},
                        "name": {"type": "string", "description": "Optional slug ^[a-z0-9][a-z0-9_-]{0,63}$ — used as directory and human handle"},
                        "prompt": {"type": "string", "description": "Optional default prompt executed on each fire. Empty = open webhook (caller must supply prompt per POST). Plain language WHAT to produce — never 'send it'/'post it'/'reply via X' since the response is auto-delivered."},
                        "client": {"type": "string", "description": "Default delivery target: 'matrix', 'discord', 'telegram', or 'none'. If omitted: inherits current chat context."},
                        "model": {"type": "string", "description": "Model name/alias for the webhook task. Default: server default."},
                        "silent": {"type": "boolean", "description": "true = no chat push, output only saved to file. false = push to chat."},
                        "save_output": {"type": "boolean", "description": "true = also save output to file (default true)"},
                        "id": {"type": "string", "description": "Webhook id (or name) for action='remove'/'info'/'last_output'"},
                    },
                    "required": [],
                },
            },
        })
    if scheduler_cfg in (None, False) or scheduler_cfg is True or (isinstance(scheduler_cfg, dict) and scheduler_cfg.get("enabled", True)):
        schema.append({
            "type": "function",
            "function": {
                "name": "watch",
                "description": (
                    "Monitor a background condition and notify the user when met — use instead of saying 'I'll notify you'. "
                    "Check types: 'file_exists:/path', 'file_size_stable:/path' (download done), 'pid_done:1234', "
                    "'exec:shell_cmd' (exit 0). Result is delivered automatically."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "check": {"type": "string", "description": "What to monitor. Examples: 'file_size_stable:/tmp/bigfile.iso', 'pid_done:4231', 'exec:test -f /tmp/done.flag'"},
                        "message": {"type": "string", "description": "Message to send the user when condition is met (e.g. 'Download fertig! Datei liegt in /tmp/bigfile.iso')"},
                        "context": {"type": "string", "description": "Short summary of what was happening (e.g. 'nohup wget https://... -O /tmp/bigfile.iso started at 14:32'). Helps the watch job understand its purpose."},
                        "interval_minutes": {"type": "integer", "description": "How often to check in minutes (default: 2). Choose based on expected duration — e.g. 1 for short tasks, 5-10 for long ones."},
                        "timeout_hours": {"type": "number", "description": "Give up after this many hours and notify user (default: 2). Set higher for very long tasks."},
                        "recurring": {"type": "boolean", "description": "If true, keep watching and notify every time the condition is met (default: false = one-shot, self-deletes after first trigger)."},
                    },
                    "required": ["check", "message"],
                },
            },
        })
    schema.append({
        "type": "function",
        "function": {
            "name": "save_config",
            "description": "Update the config — writing YAML in your response text does NOT save, you MUST call this. Deep-merged, validated, .bak backup; after saving tell the user to restart. Full structure: CONFIG_REFERENCE.md.",
            "parameters": {
                "type": "object",
                "properties": {
                    "yaml_content": {"type": "string", "description": "YAML with only the keys to add or change. Example for aliases: 'providers:\\n  ollama:\\n    models:\\n      aliases:\\n        fast: llama3.2\\n        coder: qwen2.5-coder:14b'"},
                },
                "required": ["yaml_content"],
            },
        },
    })
    # search_memory: nur wenn mempalace aktiviert
    mp_cfg = config.get("mempalace") or {}
    if mp_cfg.get("enabled", False):
        _mp_wing = mp_cfg.get("wing", "miniassistant")
        schema.append({
            "type": "function",
            "function": {
                "name": "search_memory",
                "description": (
                    "Semantic search over past conversations and stored knowledge. Call this BEFORE answering about "
                    "past conversations/topics ('erinnerst du dich...', 'was war das mit...') — never guess them. "
                    f"Default wing: '{_mp_wing}'. Omit wing/room for broad search."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Natural language search query (e.g. 'DGX Spark specs', 'VPN setup discussion')"},
                        "wing": {"type": "string", "description": f"Filter by wing/project (default: '{_mp_wing}'). Omit for default."},
                        "room": {"type": "string", "description": "Filter by room/topic (e.g. 'conversations', 'technical'). Omit for all rooms."},
                        "n_results": {"type": "integer", "description": "Number of results (default: 5, max: 10)"},
                    },
                    "required": ["query"],
                },
            },
        })
    # search_docs: nur wenn mempalace + docs_index aktiviert
    if mp_cfg.get("enabled", False) and mp_cfg.get("docs_index", True):
        schema.append({
            "type": "function",
            "function": {
                "name": "search_docs",
                "description": (
                    "Semantic search over your own reference docs (agent docs/) and direction files (directions/). "
                    "Use this to answer questions about your own features, configuration, or how-tos, and to find "
                    "the right direction file for a recurring task — instead of grep/cat over the docs directory. "
                    "Write the query in ENGLISH (the docs are English — translate the user's question first). "
                    "Results are chunks with their source file path; read the full file with exec/cat if needed."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Natural language query (e.g. 'how to configure image generation', 'sonarr weekly search direction')"},
                        "category": {"type": "string", "enum": ["docs", "directions", "prefs"], "description": "Optional filter: 'docs' = reference docs, 'directions' = task instructions, 'prefs' = user preference notes (full text — the prompt only carries a truncated excerpt). Omit for all."},
                        "n_results": {"type": "integer", "description": "Number of chunks (default: 5, max: 10)"},
                    },
                    "required": ["query"],
                },
            },
        })

    # Email tools: nur anzeigen wenn konfiguriert
    from miniassistant.tools import _get_email_account_names
    _email_accounts = _get_email_account_names(config)
    if _email_accounts:
        _accs_desc = ", ".join(_email_accounts)
        schema.append({
            "type": "function",
            "function": {
                "name": "send_email",
                "description": f"Send an email. Configured accounts: {_accs_desc}. Credentials are loaded automatically — NEVER ask the user for login data.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "to": {"type": "string", "description": "Recipient email address"},
                        "subject": {"type": "string", "description": "Email subject line"},
                        "body": {"type": "string", "description": "Email body text (plain text)"},
                        "account": {"type": "string", "description": f"Optional: account name ({_accs_desc}). Omit for default."},
                    },
                    "required": ["to", "subject", "body"],
                },
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "read_email",
                "description": f"Read emails from mailbox. Configured accounts: {_accs_desc}. Credentials loaded automatically. Default filter='UNSEEN'; fetched emails are marked read on the server unless mark_read=false.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "folder": {"type": "string", "description": "IMAP folder (default: INBOX)"},
                        "count": {"type": "integer", "description": "Number of emails to fetch (default: 5)"},
                        "filter": {"type": "string", "description": "IMAP search criteria: UNSEEN (default), ALL, SEEN, FROM \"address\", SUBJECT \"text\""},
                        "account": {"type": "string", "description": f"Optional: account name ({_accs_desc}). Omit for default."},
                        "mark_read": {"type": "boolean", "description": "Mark fetched emails as read on server (default: true). Set false to keep emails unread."},
                    },
                    "required": [],
                },
            },
        })
    schema.append({
        "type": "function",
        "function": {
            "name": "send_image",
            "description": "Send an image file to the current chat (Matrix/Discord/Telegram; Web-UI returns the path). Use after generating/downloading an image. When it succeeds the user ALREADY sees the image — do NOT add a text confirmation; only reply with text if it fails.",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_path": {"type": "string", "description": "Absolute path to the image file on disk"},
                    "caption": {"type": "string", "description": "Optional caption/description for the image"},
                },
                "required": ["image_path"],
            },
        },
    })
    # device_action: nur wenn die Anfrage von einem Geräte-Client kommt (z.B. Echo Show)
    if (config.get("_chat_context") or {}).get("device_id"):
        schema.append({
            "type": "function",
            "function": {
                "name": "device_action",
                "description": (
                    "Execute an action on the user's smart display device (the device this request came from). "
                    "The action runs on the device right after your reply is delivered — also give a short spoken confirmation. "
                    "Actions: "
                    "open_app (arg = Android package name or app name, e.g. 'org.schabi.newpipe' or 'NewPipe'); "
                    "media (arg = play|pause|playpause|next|prev|stop — controls whatever media app is currently playing); "
                    "volume (arg = 0-100, or 'up'/'down'); "
                    "play_url (arg = direct audio stream URL, e.g. internet radio — the device plays it natively); "
                    "stop_playback (stops a stream started via play_url; no arg)."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "action": {"type": "string", "description": "open_app | media | volume | play_url | stop_playback"},
                        "arg": {"type": "string", "description": "Argument for the action (see description)"},
                    },
                    "required": ["action"],
                },
            },
        })
    # send_audio: nur wenn TTS konfiguriert
    from miniassistant.config import get_voice_tts_url as _get_tts_url
    if _get_tts_url(config):
        schema.append({
            "type": "function",
            "function": {
                "name": "send_audio",
                "description": "Synthesize text to speech via Wyoming TTS and send as audio message to the current chat. Call this DIRECTLY — do NOT read config files or docs first, all configuration is handled automatically. IMPORTANT: When this tool succeeds, send NOTHING — no text, no confirmation, no technical note, no status message. Silence. The audio IS the complete response. Only reply with text if the tool explicitly fails.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string", "description": "The text to synthesize and send as audio"},
                    },
                    "required": ["text"],
                },
            },
        })
    # status_update: nur verfügbar wenn chat_clients konfiguriert sind
    cc = config.get("chat_clients") or {}
    has_clients = any(
        (cc.get(k) or config.get(k) or {}).get("enabled", True) and ((cc.get(k) or config.get(k) or {}).get("token") or (cc.get(k) or config.get(k) or {}).get("bot_token"))
        for k in ("matrix", "discord", "telegram")
    )
    if has_clients:
        schema.append({
            "type": "function",
            "function": {
                "name": "status_update",
                "description": "Send an intermediate status message to the user in the current chat. Use during multi-step tasks or plan execution to report progress, ask for input, or share interim findings. The message is sent immediately — do NOT wait until the end. Keep updates short.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "message": {"type": "string", "description": "Status message to send (Markdown supported)"},
                    },
                    "required": ["message"],
                },
            },
        })
    if subagents:
        schema.append({
            "type": "function",
            "function": {
                "name": "invoke_model",
                "description": "Delegate a task to another model (subagent) by name or alias. Use e.g. for compiling (qwen-coder), code review, or specialized tasks. Returns the other model's reply. For image generation models: pass the image prompt as message. For image EDITING (img2img): pass image_path with the source image and the edit prompt as message.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "description": "Model name or alias (e.g. qwen2.5-coder:14b or alias 'compiler')"},
                        "message": {"type": "string", "description": "Task or question to delegate (e.g. 'Review this code: ...'). Pass the task itself — NEVER a pre-written answer. For image generation/editing: the image prompt describing what to generate or how to edit."},
                        "image_path": {"type": "string", "description": "Path to source image for image EDITING (img2img). When set, the image generation model will edit/transform this image based on the prompt instead of generating from scratch. Use the path from the [Hochgeladenes Bild] info."},
                        "strength": {"type": "number", "description": "How much to change the source image (0.0 = keep original, 1.0 = ignore original). Default depends on backend. Only for image editing."},
                        "size": {"type": "string", "description": "Image size for image generation models (e.g. '512x512', '1024x1024'). Default: 1024x1024."},
                        "steps": {"type": "integer", "description": "Number of diffusion steps. Only pass when the user explicitly requests a specific step count."},
                        "cfg_scale": {"type": "number", "description": "CFG scale. Only pass when the user explicitly requests it."},
                        "guidance": {"type": "number", "description": "Distilled guidance scale (Flux models). Only pass when explicitly requested."},
                        "seed": {"type": "integer", "description": "RNG seed for reproducible results. Only pass when explicitly requested. -1 = random."},
                        "negative_prompt": {"type": "string", "description": "Negative prompt — what to avoid. Only pass when the user specifies what to avoid."},
                        "sampler": {"type": "string", "description": "Sampling method (euler, euler_a, dpm++2m, lcm, etc.). Only pass when explicitly requested."},
                        "scheduler": {"type": "string", "description": "Scheduler (discrete, karras, simple, etc.). Only pass when explicitly requested."},
                    },
                    "required": ["model", "message"],
                },
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "debate",
                "description": "Start a structured multi-round debate/discussion between two AI perspectives. "
                    "USE THIS when the user says: 'diskutiere mit subworker', 'halte eine Diskussion', 'debattiere', "
                    "'lass zwei Modelle diskutieren', 'hole zwei Meinungen ein', or similar. "
                    "Both sides are argued by subagent(s). Transcript saved to Markdown file. "
                    "Between rounds, arguments are summarized so small models keep context.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "topic": {"type": "string", "description": "The debate topic or question"},
                        "perspective_a": {"type": "string", "description": "Position/viewpoint of side A (e.g. 'Pro Kernenergie')"},
                        "perspective_b": {"type": "string", "description": "Position/viewpoint of side B (e.g. 'Contra Kernenergie')"},
                        "model": {"type": "string", "description": "Subagent model for side A (and B if model_b not set)"},
                        "model_b": {"type": "string", "description": "Optional: different subagent model for side B. Defaults to model."},
                        "rounds": {"type": "integer", "description": "Number of back-and-forth rounds (1-10, default 3)"},
                        "language": {"type": "string", "description": "Response language (default: Deutsch)"},
                    },
                    "required": ["topic", "perspective_a", "perspective_b", "model"],
                },
            },
        })
    # OpenCode coding-connector: orchestrator dispatches coding tasks to opencode
    # (own context/sessions/auth). Async jobs — never block the chat turn.
    if (config.get("opencode") or {}).get("enabled"):
        _presets = list(((config.get("opencode") or {}).get("presets") or {}).keys())
        _preset_hint = (" Named presets (model+agent bundles): " + ", ".join(_presets) + ".") if _presets else ""
        schema.append({
            "type": "function",
            "function": {
                "name": "code_task",
                "description": (
                    "Dispatch a CODING task to OpenCode (specialized coding agent with its own context, "
                    "runs in a git worktree). Use for: implementing features, editing code, refactoring, "
                    "writing tests, code review of a repo/diff. Returns a job_id IMMEDIATELY — the task runs "
                    "in the background (minutes). Do NOT wait; poll with code_task_status. OpenCode cannot ask "
                    "questions mid-run: if its result contains a question or uncertainty, YOU decide or ask the "
                    "user, then send the answer via code_task_followup (same session, context preserved)." + _preset_hint
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string", "description": "The coding task in plain language (what to do, not shell commands)."},
                        "repo": {"type": "string", "description": "Absolute path to the git repo. Omit to use opencode.default_repo from config."},
                        "model": {"type": "string", "description": "Optional provider/model override (e.g. 'ollama/qwen3-coder-next-80b'). Omit to use preset/opencode default."},
                        "preset": {"type": "string", "description": "Optional named preset selecting model+agent (e.g. 'coder', 'reviewer')."},
                    },
                    "required": ["prompt"],
                },
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "code_task_status",
                "description": "Check a coding job. Returns status (running|done|failed|timeout|crashed), git diff --stat, "
                    "elapsed time, session_id, and (when finished) opencode's result text. Poll this after code_task.",
                "parameters": {
                    "type": "object",
                    "properties": {"job_id": {"type": "string", "description": "The job_id from code_task."}},
                    "required": ["job_id"],
                },
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "code_task_followup",
                "description": "Send a follow-up message to a finished coding job in the SAME opencode session "
                    "(context preserved). Use to answer opencode's questions, request changes, or continue the work. "
                    "Returns a new job_id to poll.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "job_id": {"type": "string", "description": "The job_id whose session to continue."},
                        "prompt": {"type": "string", "description": "The follow-up message / answer / next instruction."},
                    },
                    "required": ["job_id", "prompt"],
                },
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "code_task_list",
                "description": "List all coding jobs with their status. Use to see what is running / finished.",
                "parameters": {"type": "object", "properties": {}},
            },
        })
        schema.append({
            "type": "function",
            "function": {
                "name": "code_task_cancel",
                "description": "Kill a running coding job.",
                "parameters": {
                    "type": "object",
                    "properties": {"job_id": {"type": "string", "description": "The job_id to cancel."}},
                    "required": ["job_id"],
                },
            },
        })

    # MCP-Tools (dynamisch aus config: mcp_servers.<name>)
    from miniassistant import mcp_client
    for tool in mcp_client.get_agent_tools(config):
        tool_name = f"mcp_{tool['server']}_{tool['name']}"
        params = tool.get("input_schema") or {"type": "object", "properties": {}}
        schema.append({
            "type": "function",
            "function": {
                "name": tool_name,
                "description": f"[MCP:{tool['server']}] {tool['description']}",
                "parameters": params,
            },
        })

    return schema


def get_subagent_tools_schema(config: dict[str, Any]) -> list[dict[str, Any]]:
    """Tool-Schema für Subagents: exec + web_search + check_url. Kein save_config, schedule, invoke_model."""
    schema = [
        {
            "type": "function",
            "function": {
                "name": "exec",
                "description": "Execute a shell command. Use for file operations, system queries. NEVER use rm -rf — move to trash instead. NEVER install system packages without explicit instruction.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "Shell command to run"},
                    },
                    "required": ["command"],
                },
            },
        },
    ]
    search_engines = config.get("search_engines") or {}
    if search_engines:
        engine_ids = list(search_engines.keys())
        default_id = config.get("default_search_engine") or (engine_ids[0] if engine_ids else None)
        strategy = (config.get("search_engine_strategy") or "first").strip().lower()
        if strategy == "specific":
            desc = "Search the web via SearXNG. Use engine '" + (default_id or "") + "' only — do NOT use other engines."
        elif strategy == "random":
            desc = "Search the web via SearXNG. Available engines: " + ", ".join(engine_ids) + ". A random engine is selected automatically — omit the engine parameter unless the user explicitly requests one."
        else:
            desc = "Search the web via SearXNG. Available engines: " + ", ".join(engine_ids) + ". Default is '" + (default_id or "") + "'. Only specify engine if the user explicitly requests a different one."
        schema.append({
            "type": "function",
            "function": {
                "name": "web_search",
                "description": desc,
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "Search query"},
                        "engine": {"type": "string", "description": "Optional engine id."},
                        "categories": {"type": "string", "description": "Optional. SearXNG category: 'images', 'videos', 'news', 'music', 'files'. Use 'images' to find pictures — results include img_src (direct image URL)."},
                    },
                    "required": ["query"],
                },
            },
        })
    schema.append({
        "type": "function",
        "function": {
            "name": "check_url",
            "description": "Check if a URL is reachable.",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Full URL to check"},
                },
                "required": ["url"],
            },
        },
    })
    schema.append({
        "type": "function",
        "function": {
            "name": "read_url",
            "description": (
                "Read the content of a URL as clean text. "
                "CANNOT fill forms or click buttons — use exec+Playwright for that. "
                "Never guess or construct URLs from memory — verify with web_search first if unsure. "
                "Output is capped at max_chars (default 8000) and bounded by the context window. "
                "If the truncation marker shows more remains, read the next part via offset — "
                "do not pull a whole large document at once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "Full URL to read"},
                    "proxy": {"type": "string", "description": "Proxy name to use (from configured proxies). Omit for default/direct."},
                    "max_chars": {"type": "integer", "description": "Max characters per call (default 8000). For large documents read in successive chunks via offset."},
                    "offset": {"type": "integer", "description": "Character offset to start from (default 0). Use the value from the truncation marker to continue reading."},
                },
                "required": ["url"],
            },
        },
    })
    return schema


def _normalize_images(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Konvertiert Bilder im internen Format {mime_type, data} zu reinen base64-Strings für Ollama."""
    out: list[dict[str, Any]] = []
    for msg in messages:
        images = msg.get("images")
        if not images:
            out.append(msg)
            continue
        converted: list[str] = []
        for img in images:
            if isinstance(img, dict):
                converted.append(img.get("data") or "")
            elif isinstance(img, str):
                converted.append(img)
        if converted:
            msg = dict(msg)
            msg["images"] = converted
        out.append(msg)
    return out


def _chat_body(
    model: str,
    messages: list[dict[str, Any]],
    *,
    system: str | None = None,
    num_ctx: int | None = None,
    think: bool | None = None,
    tools: list[dict[str, Any]] | None = None,
    options: dict[str, Any] | None = None,
    stream: bool = False,
) -> dict[str, Any]:
    """Baut den Request-Body für /api/chat. System-Prompt als system-role Message (Ollama /api/chat Standard)."""
    msgs = _normalize_images(list(messages))
    if system:
        msgs = [{"role": "system", "content": system}] + msgs
    body: dict[str, Any] = {"model": model, "messages": msgs, "stream": stream}
    opts: dict[str, Any] = dict(options) if options else {}
    if num_ctx is not None:
        opts["num_ctx"] = num_ctx
    if opts:
        body["options"] = opts
    if think is not None:
        body["think"] = bool(think)  # Ollama akzeptiert nur bool — String-Effort (OpenAI-only) hier normalisieren
    # Tools nur mitschicken wenn nicht leer – Modelle ohne Tool-Support (z. B. DeepSeek-R1) liefern sonst 400
    if tools:
        body["tools"] = tools
    return body


def chat(
    base_url: str,
    messages: list[dict[str, Any]],
    *,
    model: str,
    system: str | None = None,
    num_ctx: int | None = None,
    think: bool | None = None,
    tools: list[dict[str, Any]] | None = None,
    options: dict[str, Any] | None = None,
    api_key: str | None = None,
    timeout: float = 600.0,
) -> dict[str, Any]:
    """
    POST /api/chat (non-streaming). Gibt die komplette JSON-Antwort zurück.
    """
    import json as _json
    url = f"{base_url.rstrip('/')}/api/chat"
    body = _chat_body(model=model, messages=messages, system=system, num_ctx=num_ctx, think=think, tools=tools, options=options, stream=False)
    # pool=600: langsame Modell-Pulls bei Ollama dürfen bis 10min warten
    _timeout = httpx.Timeout(connect=30.0, read=timeout, write=60.0, pool=600.0)
    with httpx.Client(timeout=_timeout, headers=_auth_headers(api_key)) as client:
        r = client.post(url, json=body)
        r.raise_for_status()
        return r.json()


def chat_stream(
    base_url: str,
    messages: list[dict[str, Any]],
    *,
    model: str,
    system: str | None = None,
    num_ctx: int | None = None,
    think: bool | None = None,
    tools: list[dict[str, Any]] | None = None,
    options: dict[str, Any] | None = None,
    api_key: str | None = None,
    timeout: float = 300.0,
):
    """POST /api/chat mit stream=True. Generiert Chunk-Dicts (NDJSON)."""
    import json as _json
    url = f"{base_url.rstrip('/')}/api/chat"
    body = _chat_body(model=model, messages=messages, system=system, num_ctx=num_ctx, think=think, tools=tools, options=options, stream=True)
    # connect: Verbindung zu Ollama; read: max. Pause zwischen Tokens; pool=600: Modell-Pulls bis 10min
    _timeout = httpx.Timeout(connect=30.0, read=timeout, write=60.0, pool=600.0)
    with httpx.Client(timeout=_timeout, headers=_auth_headers(api_key)) as client:
        with client.stream("POST", url, json=body) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line:
                    continue
                yield _json.loads(line)
