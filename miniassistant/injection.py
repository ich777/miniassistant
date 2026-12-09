"""
Midtask-Injection (\"Steering\") nach OpenCode-Vorbild: Nachrichten, die eintreffen
waehrend der Agent beschaeftigt, werden verworfen.
Modus \"steer\": wird vor dem naechsten Modell-Call in die laufende Aufgabe eingereiht.
Modus \"queue\": wird nach Abschluss der aktuellen Aufgabe verarbeitet (eine nach der anderen).
In-Memory und threadsafe, keyed nach Chat-Key (analog cancellation.py).
"""
from __future__ import annotations

import threading
import time
from typing import Any

_lock = threading.Lock()
# key -> list von Einträgen {text, mode, sender, uid, images, ts}
_queues: dict[str, list[dict[str, Any]]] = {}

MAX_PER_KEY = 6  # Warteschlange pro Session gedeckelt


def key_for_chat(chat_ctx: dict[str, Any] | None) -> str | None:
    """Session-Key der Injection-Queue — muss den laufenden Task exakt treffen.
    Group-Mode/Kanal: gemeinsame Queue pro Raum; Owner-Mode: pro (Raum, User);
    Web/DM: user_id (Web setzt z.B. 'web:<session_id>')."""
    if not chat_ctx:
        return None
    uid = str(chat_ctx.get("user_id") or "")
    rid = chat_ctx.get("room_id")
    cid = chat_ctx.get("channel_id")
    if chat_ctx.get("group_mode"):
        if rid:
            return f"room:{rid}"
        if cid:
            return f"chan:{cid}"
    if rid:
        return f"room:{rid}|{uid}" if uid else f"room:{rid}"
    if cid:
        return f"chan:{cid}|{uid}" if uid else f"chan:{cid}"
    return uid or None


def enabled_for(config: dict[str, Any], chat_ctx: dict[str, Any] | None = None) -> bool:
    """Global config.mid_task_inject (Default an); Raum-Override ueber ctx-Feld."""
    ctx_val = (chat_ctx or {}).get("mid_task_inject")
    if ctx_val is not None:
        return bool(ctx_val)
    return bool(config.get("mid_task_inject", True))


def admit(
    chat_ctx: dict[str, Any] | None,
    text: str,
    *,
    mode: str = "steer",
    images: list[dict[str, Any]] | None = None,
    sender: str = "",
    uid: str = "",
) -> bool:
    """Nachricht in die Queue des laufenden Tasks einreihen. False wenn abgelehnt
    (kein Key, Slashes-Befehl, leer, Queue voll)."""
    key = key_for_chat(chat_ctx)
    clean = (text or "").strip()
    if not key or not clean:
        return False
    if clean[:1] in ("/", ":"):
        return False  # Slashes-Befehle nicht injizieren — die fuehrt der Bot aus
    with _lock:
        q = _queues.setdefault(key, [])
        if len(q) >= MAX_PER_KEY:
            return False
        q.append({
            "text": clean,
            "mode": mode if mode in ("steer", "queue") else "steer",
            "sender": sender,
            "uid": uid,
            "images": images or None,
            "ts": time.time(),
        })
    return True


def drain_for_chat(chat_ctx: dict[str, Any] | None, *, include_queue: bool) -> list[dict[str, Any]]:
    """Nachrichten fuer den laufenden Task holen.
    include_queue=False: nur steer (Werkzeug-Runden-Grenze, mitten in der Arbeit).
    include_queue=True: alle steer plus eine queue-Nachricht (Task-Grenze)."""
    key = key_for_chat(chat_ctx)
    if not key:
        return []
    with _lock:
        q = _queues.get(key)
        if not q:
            return []
        steers = [e for e in q if e["mode"] == "steer"]
        rest = [e for e in q if e["mode"] != "steer"]
        if not steers and not include_queue:
            return []
        take = steers + ([rest[0]] if include_queue and rest else [])
        leftover = rest[1:] if (include_queue and rest) else rest
        if leftover:
            _queues[key] = leftover
        else:
            _queues.pop(key, None)
        return take


def has_pending(chat_ctx: dict[str, Any] | None) -> bool:
    key = key_for_chat(chat_ctx)
    if not key:
        return False
    with _lock:
        return bool(_queues.get(key))


def clear_for_chat(chat_ctx: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Queue leeren und Eintraege zurueckgeben (z.B. bei /new)."""
    key = key_for_chat(chat_ctx)
    if not key:
        return []
    with _lock:
        return _queues.pop(key, [])


def format_entry(chat_ctx: dict[str, Any], entry: dict[str, Any]) -> str:
    """Modell-sichtbarer Text — im Group-Mode mit Absender, damit klar ist wer spricht."""
    text = entry["text"]
    sender = entry.get("sender") or ""
    if chat_ctx.get("group_mode") and sender:
        return f"[Nachricht von {sender}]: {text}"
    return text
