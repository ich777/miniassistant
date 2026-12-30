"""
Agent Actions Logger – schreibt Prompt, Thinking, Tool-Calls und Ergebnisse
in $config_dir/logs/agent_actions.log (wenn server.log_agent_actions aktiviert).

Jeder Eintrag wird durch eine Trennlinie (---) abgegrenzt.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

_lock = threading.Lock()

# Rotation settings (mb, keep) — refreshed from config by _log_paths, used by _write_all.
# Module-global so _write_all keeps its config-free signature.
_rot_settings: tuple[int, int] = (20, 3)


def _rotate_if_needed(path: Path) -> None:
    """Size-based rotation: log → log.1 → … → log.<keep>, oldest dropped. 0 MB = off.
    Called under _lock, before each append — cost is one stat() per write."""
    mb, keep = _rot_settings
    if mb <= 0 or keep <= 0:
        return
    try:
        if path.stat().st_size < mb * 1024 * 1024:
            return
    except OSError:
        return
    try:
        for i in range(keep - 1, 0, -1):
            src = Path(f"{path}.{i}")
            if src.exists():
                src.replace(Path(f"{path}.{i + 1}"))
        path.replace(Path(f"{path}.1"))
    except OSError:
        pass


def _log_paths(config: dict[str, Any]) -> list[Path]:
    """Gibt alle Log-Pfade zurück (leer wenn deaktiviert).
    - Owner-Mode: nur `agent_actions.log`.
    - Group-Mode: BEIDE — main `agent_actions.log` UND `logs/agent_actions_groups/<subdir>.log`
      (forensische Per-Room-Datei plus zentraler Audit-Stream)."""
    global _rot_settings
    srv = config.get("server") or {}
    try:
        _rot_settings = (int(srv.get("log_rotate_mb", 20) or 0), int(srv.get("log_rotate_keep", 3) or 0))
    except (TypeError, ValueError):
        pass
    if not srv.get("log_agent_actions"):
        return []
    config_dir = config.get("_config_dir") or ""
    if not config_dir:
        from miniassistant.config import get_config_dir
        config_dir = get_config_dir()
    log_dir = Path(config_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    paths = [log_dir / "agent_actions.log"]
    chat_ctx = config.get("_chat_context") or {}
    if chat_ctx.get("group_mode"):
        sub = chat_ctx.get("workspace_subdir") or "default"
        groups_dir = log_dir / "agent_actions_groups"
        groups_dir.mkdir(parents=True, exist_ok=True)
        paths.append(groups_dir / f"{sub}.log")
    return paths


def _write_all(paths: list[Path], text: str) -> None:
    """Schreibt denselben Text in alle Pfade (Tee). Lock einmal halten für atomare Reihenfolge."""
    if not paths:
        return
    with _lock:
        for p in paths:
            try:
                _rotate_if_needed(p)
                with open(p, "a", encoding="utf-8") as f:
                    f.write(text)
            except Exception:
                pass


def _ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log_prompt(config: dict[str, Any], model: str, user_content: str, system_prompt_len: int, messages_count: int, tools_info: str = "") -> None:
    """Loggt den User-Prompt und Kontext-Info."""
    paths = _log_paths(config)
    if not paths:
        return
    lines = [
        f"\n---\n",
        f"[{_ts()}] PROMPT  model={model}  system_chars={system_prompt_len}  history={messages_count} msgs{tools_info}\n",
        f"User: {user_content}\n",
    ]
    _write_all(paths, "".join(lines))


def log_thinking(config: dict[str, Any], thinking: str) -> None:
    """Loggt das Thinking der KI (final, nach Stream-Ende)."""
    paths = _log_paths(config)
    if not paths or not thinking:
        return
    t = thinking if len(thinking) <= 2000 else thinking[:2000] + "…"
    _write_all(paths, f"[{_ts()}] THINKING\n{t}\n")


class StreamLogger:
    """Akkumuliert Thinking/Content-Deltas und schreibt sie erst bei finish() als
    zusammenhängende THINKING/RESPONSE-Blöcke ins Log — gleiche Lesbarkeit wie der
    non-stream Pfad. (Früher: periodischer Delta-Flush als STREAM_THINKING/STREAM_CONTENT
    Fragmente — live mitlesbar, aber im Nachhinein kaum lesbar.)"""

    def __init__(self, config: dict[str, Any], flush_interval: float = 2.0):
        self._paths = _log_paths(config)
        self._thinking_buf = ""
        self._content_buf = ""
        self._started = False
        self._model = ""
        self._role = ""

    def _label(self) -> str:
        parts = []
        if self._role:
            parts.append(self._role)
        if self._model:
            parts.append(self._model)
        return f"  {' '.join(parts)}" if parts else ""

    def start(self, model: str, role: str = "orchestrator") -> None:
        if not self._paths:
            return
        self._model = model
        self._role = role
        self._thinking_buf = ""
        self._content_buf = ""
        self._started = True

    def thinking_delta(self, delta: str) -> None:
        self._thinking_buf += delta

    def content_delta(self, delta: str) -> None:
        self._content_buf += delta

    def round_break(self) -> None:
        """Schreibt den bisherigen Puffer als Block und leert ihn — vor Tool-Ausführung
        gerufen, damit die Log-Reihenfolge THINKING → TOOL_START → TOOL_DONE stimmt."""
        if not self._paths or not self._started:
            return
        lbl = self._label()
        parts = []
        if self._thinking_buf:
            t = self._thinking_buf if len(self._thinking_buf) <= 2000 else self._thinking_buf[:2000] + "…"
            parts.append(f"[{_ts()}] THINKING{lbl}\n{t}\n")
        if self._content_buf:
            parts.append(f"[{_ts()}] CONTENT{lbl}\n{self._content_buf}\n")
        if parts:
            _write_all(self._paths, "".join(parts))
        self._thinking_buf = ""
        self._content_buf = ""

    def finish(self, tps: tuple[float, bool] | None = None) -> None:
        if not self._paths or not self._started:
            return
        lbl = self._label()
        parts = []
        if self._thinking_buf:
            t = self._thinking_buf if len(self._thinking_buf) <= 2000 else self._thinking_buf[:2000] + "…"
            parts.append(f"[{_ts()}] THINKING{lbl}\n{t}\n")
        if tps is not None:
            value, exact = tps
            tps_str = f"  ({value:.1f} t/s)" if exact else f"  (~{value:.1f} t/s)"
        else:
            tps_str = ""
        if self._content_buf:
            parts.append(f"[{_ts()}] RESPONSE{lbl}{tps_str}\n{self._content_buf}\n")
        if parts:
            _write_all(self._paths, "".join(parts))
        self._thinking_buf = ""
        self._content_buf = ""
        self._started = False


def extract_tps(response: dict[str, Any], elapsed_s: float, content: str = "", thinking: str = "") -> tuple[float, bool] | None:
    """Berechnet Tokens/Sekunde aus der API-Antwort.
    Gibt (tps, exact) zurück:
      exact=True  → Ollama: eval_count / (eval_duration / 1e9)
                  → llama.cpp: timings.predicted_per_second oder predicted_n / predicted_ms
      exact=False → Näherung: token_count / elapsed_s  oder  chars/4 / elapsed_s

    thinking: optionaler Thinking-Text — wird in die Schätzung einbezogen, da
    elapsed_s die gesamte Denkzeit enthält und ohne Thinking-Token die t/s-Zahl
    stark unterschätzt würde.
    """
    # Ollama lokal: eval_count (Tokens) und eval_duration (Nanosekunden) — exakt
    # eval_count enthält alle generierten Token inkl. Thinking → korrekte Hardwarerate
    eval_count = response.get("eval_count")
    eval_duration = response.get("eval_duration")
    if eval_count and eval_duration and eval_duration > 0:
        return (eval_count / (eval_duration / 1e9), True)
    # llama.cpp-Server: timings.predicted_per_second (exakt, kein elapsed_s nötig)
    timings = response.get("timings") or {}
    if timings.get("predicted_per_second") and timings["predicted_per_second"] > 0:
        return (timings["predicted_per_second"], True)
    if timings.get("predicted_n") and timings.get("predicted_ms") and timings["predicted_ms"] > 0:
        return (timings["predicted_n"] / (timings["predicted_ms"] / 1000.0), True)
    # Andere Provider: token count aus usage + Wall-Clock-Zeit — Näherung
    if elapsed_s and elapsed_s > 0:
        usage = response.get("usage") or {}
        tokens = (
            usage.get("completion_tokens")   # OpenAI, vLLM, DeepSeek
            or usage.get("output_tokens")    # Anthropic
            or usage.get("candidatesTokenCount")  # Google
        )
        if tokens and tokens > 0:
            return (tokens / elapsed_s, False)
        # Letzter Fallback: Content + Thinking-Länge schätzen (~4 chars/token)
        # Thinking-Token mitzählen, da elapsed_s auch die Denkzeit enthält
        total_chars = len(content) + len(thinking)
        if total_chars > 0:
            estimated = total_chars / 4
            return (estimated / elapsed_s, False)
    return None


def log_response(config: dict[str, Any], content: str, tps: tuple[float, bool] | None = None) -> None:
    """Loggt die Antwort der KI."""
    paths = _log_paths(config)
    if not paths or not content:
        return
    c = content if len(content) <= 3000 else content[:3000] + "…"
    if tps is not None:
        value, exact = tps
        tps_str = f"  ({value:.1f} t/s)" if exact else f"  (~{value:.1f} t/s)"
    else:
        tps_str = ""
    _write_all(paths, f"[{_ts()}] RESPONSE{tps_str}\n{c}\n")


def log_tool_call(config: dict[str, Any], tool_name: str, arguments: dict[str, Any], result: str, executed_on: str = "") -> None:
    """Loggt einen Tool-Call (exec, web_search, schedule, etc.) — Start + Result zusammen (Legacy)."""
    paths = _log_paths(config)
    if not paths:
        return
    import json
    args_str = json.dumps(arguments, ensure_ascii=False, indent=None)
    if len(args_str) > 1000:
        args_str = args_str[:1000] + "…"
    res_str = result if len(result) <= 1000 else result[:1000] + "…"
    suffix = f" [{executed_on}]" if executed_on else ""
    lines = [
        f"[{_ts()}] TOOL  {tool_name}{suffix}\n",
        f"  args: {args_str}\n",
        f"  result: {res_str}\n",
    ]
    _write_all(paths, "".join(lines))


def log_tool_start(config: dict[str, Any], tool_name: str, arguments: dict[str, Any]) -> None:
    """Loggt den START eines Tool-Calls sofort (vor Execution)."""
    paths = _log_paths(config)
    if not paths:
        return
    import json
    args_str = json.dumps(arguments, ensure_ascii=False, indent=None)
    if len(args_str) > 1000:
        args_str = args_str[:1000] + "…"
    _write_all(paths, f"[{_ts()}] TOOL_START  {tool_name}\n  args: {args_str}\n")


def log_tool_result(config: dict[str, Any], tool_name: str, result: str, elapsed_s: float = 0) -> None:
    """Loggt das ERGEBNIS eines Tool-Calls (nach Execution)."""
    paths = _log_paths(config)
    if not paths:
        return
    res_str = result if len(result) <= 1000 else result[:1000] + "…"
    elapsed_str = f"  ({elapsed_s:.1f}s)" if elapsed_s else ""
    _write_all(paths, f"[{_ts()}] TOOL_DONE  {tool_name}{elapsed_str}\n  result: {res_str}\n")


def log_image_received(config: dict[str, Any], num_images: int, mime_types: list[str], vision_model: str = "") -> None:
    """Loggt den Empfang von Bildern und ggf. den Vision-Modell-Wechsel."""
    paths = _log_paths(config)
    if not paths:
        return
    mimes = ", ".join(mime_types) if mime_types else "?"
    lines = [f"[{_ts()}] IMAGE_RECEIVED  count={num_images}  mime={mimes}\n"]
    if vision_model:
        lines.append(f"  vision_model: {vision_model}\n")
    _write_all(paths, "".join(lines))


def log_debate_start(config: dict[str, Any], topic: str, perspective_a: str, perspective_b: str, model_a: str, model_b: str, rounds: int) -> None:
    """Loggt den Start einer Debatte."""
    paths = _log_paths(config)
    if not paths:
        return
    _write_all(paths, (
        f"\n---\n[{_ts()}] DEBATE_START  topic={topic[:200]}\n"
        f"  A: {perspective_a[:100]} (model={model_a})\n"
        f"  B: {perspective_b[:100]} (model={model_b})\n"
        f"  rounds={rounds}\n"
    ))


def log_debate_round(config: dict[str, Any], round_num: int, side: str, model: str, argument: str) -> None:
    """Loggt eine einzelne Debattenrunde (Seite A oder B)."""
    paths = _log_paths(config)
    if not paths:
        return
    arg = argument if len(argument) <= 1500 else argument[:1500] + "…"
    _write_all(paths, f"[{_ts()}] DEBATE_ROUND {round_num} side={side} model={model}\n  {arg}\n")


def log_debate_end(config: dict[str, Any], topic: str, rounds_completed: int, file_path: str) -> None:
    """Loggt das Ende einer Debatte."""
    paths = _log_paths(config)
    if not paths:
        return
    _write_all(paths, f"[{_ts()}] DEBATE_END  topic={topic[:200]}  rounds={rounds_completed}  file={file_path}\n")


def log_voice_sent(config: dict[str, Any], chars: int, voice: str = "", bytes_sent: int = 0) -> None:
    """Loggt das Senden einer Sprachantwort via TTS."""
    paths = _log_paths(config)
    if not paths:
        return
    parts = [f"chars={chars}"]
    if voice:
        parts.append(f"voice={voice}")
    if bytes_sent:
        parts.append(f"bytes={bytes_sent}")
    _write_all(paths, f"[{_ts()}] VOICE_SENT  {'  '.join(parts)}\n")


def log_compact(config: dict[str, Any], old_count: int, summary_tokens: int, recent_count: int, budget: int) -> None:
    """Loggt eine Chat-History-Komprimierung."""
    paths = _log_paths(config)
    if not paths:
        return
    _write_all(paths, f"[{_ts()}] COMPACT  {old_count} msgs → summary ({summary_tokens} tokens) + {recent_count} recent  budget={budget}\n")


def log_subagent_start(config: dict[str, Any], model: str, message: str) -> None:
    """Loggt den Start eines Subagent-Aufrufs."""
    paths = _log_paths(config)
    if not paths:
        return
    msg = message if len(message) <= 1000 else message[:1000] + "…"
    _write_all(paths, f"[{_ts()}] SUBAGENT  model={model}\n  prompt: {msg}\n")


def log_subagent_result(config: dict[str, Any], model: str, result: str, thinking: str = "") -> None:
    """Loggt das Ergebnis eines Subagent-Aufrufs inkl. Thinking."""
    paths = _log_paths(config)
    if not paths:
        return
    lines = []
    if thinking:
        t = thinking if len(thinking) <= 2000 else thinking[:2000] + "…"
        lines.append(f"[{_ts()}] SUBAGENT_THINKING  model={model}\n{t}\n")
    res = result if len(result) <= 2000 else result[:2000] + "…"
    lines.append(f"[{_ts()}] SUBAGENT_RESULT  model={model}\n  result: {res}\n")
    _write_all(paths, "".join(lines))


# ---------------------------------------------------------------------------
#  Raw-Proxy-Raeume (Minecraft-Plugin): beobachtete, NICHT ausgefuehrte Aktionen.
#  Die mc_*-Werkzeuge laufen im Minecraft-Server; der Proxy sieht Requests und
#  Responses nur. Geloggt wird analog zum Group-Mode: zentraler Audit-Stream +
#  eigene Datei pro Raum. Gate wie im Agent-Modus: server.log_agent_actions.
# ---------------------------------------------------------------------------


def _raw_room_paths(config: dict[str, Any], room: str) -> list[Path]:
    srv = config.get("server") or {}
    global _rot_settings
    try:
        _rot_settings = (int(srv.get("log_rotate_mb", 20) or 0), int(srv.get("log_rotate_keep", 3) or 0))
    except (TypeError, ValueError):
        pass
    if not srv.get("log_agent_actions"):
        return []
    config_dir = config.get("_config_dir") or ""
    if not config_dir:
        from miniassistant.config import get_config_dir
        config_dir = get_config_dir()
    log_dir = Path(config_dir) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    paths = [log_dir / "agent_actions.log"]
    from miniassistant.group_rooms import sanitize_workspace_subdir
    mc_dir = log_dir / "agent_actions_minecraft"
    mc_dir.mkdir(parents=True, exist_ok=True)
    paths.append(mc_dir / f"{sanitize_workspace_subdir(room)}.log")
    return paths


def _trunc(text: str, limit: int = 500) -> str:
    t = (text or "").strip().replace("\n", " ")
    return (t[:limit] + "…") if len(t) > limit else t


def log_raw_request(config: dict[str, Any], room: str, user: str, model: str,
                    messages: list[dict[str, Any]]) -> None:
    """Request-Seite eines Raw-Raums: aktuelle Nutzertexte + Tool-Ergebnisse
    der Vorbereche (role:'tool'). System-Persona wird nicht mitgeloggt."""
    paths = _raw_room_paths(config, room)
    if not paths:
        return
    lines = [f"\n---\n", f"[{_ts()}] MC_ROOM room={room!r} user={user!r} model={model} msgs={len(messages)}\n"]
    for m in messages:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        content = m.get("content")
        if role == "user" and isinstance(content, str) and content.strip():
            lines.append(f"User: {_trunc(content)}\n")
        elif role == "tool" and isinstance(content, str):
            lines.append(f"Tool-Ergebnis ({m.get('tool_call_id', '?')}): {_trunc(content)}\n")
    _write_all(paths, "".join(lines))


def log_raw_response(config: dict[str, Any], room: str, user: str, model: str,
                     response_json: dict[str, Any]) -> None:
    """Response-Seite: tool_calls (ausgefuehrt vom Client, nicht vom Host) + finale Antwort."""
    paths = _raw_room_paths(config, room)
    if not paths:
        return
    lines: list[str] = []
    try:
        for ch in (response_json or {}).get("choices") or []:
            msg = ch.get("message") or {}
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function") or {}
                lines.append(f"[{_ts()}] MC_TOOL_CALL  {fn.get('name', '?')}  args: {_trunc(str(fn.get('arguments', '')))}\n")
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                lines.append(f"[{_ts()}] MC_ANSWER  {_trunc(content)}\n")
    except Exception:
        return
    if lines:
        _write_all(paths, "".join(lines))
