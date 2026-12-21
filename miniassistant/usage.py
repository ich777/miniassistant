"""Einfaches CSV-basiertes Usage-Tracking für LLM-Aufrufe."""

from __future__ import annotations

import csv
import logging
import os
from collections import defaultdict
from datetime import datetime, timedelta

from .config import get_config_dir

_log = logging.getLogger(__name__)

_HEADER = ["ts", "model", "type", "seconds", "scope", "key"]


def _usage_path() -> str:
    return os.path.join(get_config_dir(), "usage", "usage.csv")


def record(config: dict, model: str, call_type: str, duration_s: float) -> None:
    """Appended eine CSV-Zeile.  Noop wenn track_usage nicht aktiv.
    scope auto-detected aus config['_chat_context']: raw_mode → 'raw',
    group_mode → 'group', sonst 'owner'."""
    if not config.get("server", {}).get("track_usage"):
        return
    _cc = config.get("_chat_context") or {}
    if _cc.get("raw_mode"):
        scope = "raw"
    elif _cc.get("client_mode"):
        scope = "client"
    elif _cc.get("group_mode"):
        scope = "group"
    else:
        scope = "owner"
    # raw_proxy.keys: Key-Name als Zusatz (scope bleibt 'raw' — alle Sub-Keys
    # zahlen gleich, die Statistik zeigt nur das Breakdown).
    key = str(_cc.get("raw_key") or "") if scope == "raw" else ""
    # Modellname kanonisieren ('provider/realmodel') damit derselbe Backend
    # immer gleich erscheint — egal ob mit/ohne Prefix aufgerufen.
    try:
        from .ollama_client import canonical_model_name
        model = canonical_model_name(config, model)
    except Exception:
        _log.debug("canonical_model_name failed", exc_info=True)
    path = _usage_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_header = not os.path.exists(path) or os.path.getsize(path) == 0
    try:
        with open(path, "a", newline="") as f:
            w = csv.writer(f)
            if write_header:
                w.writerow(_HEADER)
            w.writerow([
                datetime.now().strftime("%Y-%m-%d %H:%M"),
                model,
                call_type,
                f"{duration_s:.2f}",
                scope,
                key,
            ])
    except OSError:
        _log.debug("usage record failed", exc_info=True)


def load(after: datetime | None = None, before: datetime | None = None) -> list[dict]:
    """Liest Usage-Einträge, optional gefiltert auf Zeitraum *after* .. *before*.

    Da die CSV chronologisch geschrieben wird, bricht die Funktion
    frühzeitig ab sobald Einträge *nach* ``before`` erscheinen.
    """
    path = _usage_path()
    if not os.path.exists(path):
        return []
    rows: list[dict] = []
    _past_end = 0
    try:
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    ts = datetime.strptime(row["ts"], "%Y-%m-%d %H:%M")
                except (KeyError, ValueError):
                    continue
                if after and ts < after:
                    continue
                if before and ts > before:
                    _past_end += 1
                    if _past_end >= 5:
                        break
                    continue
                _past_end = 0
                # Defensive parse: truncated rows yield None (DictReader restval) → skip
                try:
                    seconds = float(row.get("seconds") or 0)
                except (TypeError, ValueError):
                    continue
                # Alte 5-Spalten-CSVs: DictReader legt die ueberzaehlige
                # key-Spalte unter restkey None ab.
                key_val = row.get("key")
                if key_val is None:
                    _overflow = row.get(None)
                    key_val = _overflow[0] if isinstance(_overflow, list) and _overflow else ""
                rows.append({
                    "ts": ts,
                    "model": row.get("model") or "",
                    "type": row.get("type") or "chat",
                    "seconds": seconds,
                    "scope": row.get("scope") or "owner",
                    "key": str(key_val or ""),
                })
    except OSError:
        _log.debug("usage load failed", exc_info=True)
    return rows


def _fmt_seconds(s: float) -> str:
    """Formatiert Sekunden als menschenlesbare Dauer."""
    if s < 60:
        return f"{s:.1f}s"
    m = int(s) // 60
    sec = s - m * 60
    if m < 60:
        return f"{m}m {sec:.0f}s"
    h = m // 60
    m = m % 60
    return f"{h}h {m}m"


def aggregate(entries: list[dict], group_by: str = "day") -> dict:
    """Aggregiert Usage-Daten.

    group_by: "hour" | "day" | "week" | "month"
    """
    if not entries:
        return {
            "summary": {"total_seconds": 0, "total_requests": 0, "formatted": "0s",
                         "group_seconds": 0, "group_requests": 0, "group_formatted": "0s",
                         "raw_seconds": 0, "raw_requests": 0, "raw_formatted": "0s",
                         "client_seconds": 0, "client_requests": 0, "client_formatted": "0s"},
            "by_time": [],
            "by_model": [],
            "by_type": [],
            "raw_keys": [],
        }

    total_s = sum(e["seconds"] for e in entries)
    total_n = len(entries)

    # --- by_time (mit group/raw-split, raw zusätzlich pro Anwendung/Key) ---
    time_buckets: dict[str, dict] = defaultdict(lambda: {"seconds": 0.0, "requests": 0, "group_seconds": 0.0, "group_requests": 0, "raw_seconds": 0.0, "raw_requests": 0})
    raw_sec_by_time: dict[str, dict[str, float]] = defaultdict(dict)
    for e in entries:
        ts: datetime = e["ts"]
        if group_by == "hour":
            key = ts.strftime("%Y-%m-%d %H:00")
        elif group_by == "month":
            key = ts.strftime("%Y-%m")
        else:
            key = ts.strftime("%Y-%m-%d")

        tb = time_buckets[key]
        tb["seconds"] += e["seconds"]
        tb["requests"] += 1
        if e.get("scope") == "group":
            tb["group_seconds"] += e["seconds"]
            tb["group_requests"] += 1
        elif e.get("scope") == "raw":
            tb["raw_seconds"] += e["seconds"]
            tb["raw_requests"] += 1
            rk = e.get("key") or ""
            raw_sec_by_time[key][rk] = raw_sec_by_time[key].get(rk, 0.0) + e["seconds"]

    by_time = [
        {"label": k, **v, "raw_keys_sec": {kk: round(vv, 2) for kk, vv in raw_sec_by_time[k].items()}}
        for k, v in sorted(time_buckets.items())
    ]

    # --- by_model (mit group/raw-split) ---
    model_buckets: dict[str, dict] = defaultdict(lambda: {"seconds": 0.0, "requests": 0, "group_seconds": 0.0, "group_requests": 0, "raw_seconds": 0.0, "raw_requests": 0})
    for e in entries:
        m = model_buckets[e["model"]]
        m["seconds"] += e["seconds"]
        m["requests"] += 1
        if e.get("scope") == "group":
            m["group_seconds"] += e["seconds"]
            m["group_requests"] += 1
        elif e.get("scope") == "raw":
            m["raw_seconds"] += e["seconds"]
            m["raw_requests"] += 1
    by_model = sorted(
        [{"model": k, **v} for k, v in model_buckets.items()],
        key=lambda x: x["seconds"], reverse=True,
    )

    # --- by_type ---
    type_buckets: dict[str, dict] = defaultdict(lambda: {"seconds": 0.0, "requests": 0})
    for e in entries:
        type_buckets[e["type"]]["seconds"] += e["seconds"]
        type_buckets[e["type"]]["requests"] += 1
    by_type = sorted(
        [{"type": k, **v} for k, v in type_buckets.items()],
        key=lambda x: x["seconds"], reverse=True,
    )

    # --- Raw-Breakdown pro Anwendung (raw_proxy.keys; key='' nur in Alt-CSVs) ---
    # Zusaetzliche Aufloesung: der Raw-Gesamtwert (summary.raw_*) bleibt identisch,
    # die Einzelwerte dieser Liste addieren sich exakt auf den Raw-Total.
    raw_key_buckets: dict[str, dict] = defaultdict(lambda: {"seconds": 0.0, "requests": 0})
    for e in entries:
        if e.get("scope") != "raw":
            continue
        b = raw_key_buckets[e.get("key") or ""]
        b["seconds"] += e["seconds"]
        b["requests"] += 1
    raw_keys = [
        {"key": k, "requests": v["requests"], "seconds": round(v["seconds"], 2),
         "formatted": _fmt_seconds(v["seconds"])}
        for k, v in raw_key_buckets.items()
    ]
    raw_keys.sort(key=lambda x: x["requests"], reverse=True)

    # --- group/raw/client totals (für summary cards — nur sichtbar wenn >0) ---
    group_entries = [e for e in entries if e.get("scope") == "group"]
    group_s = sum(e["seconds"] for e in group_entries)
    group_n = len(group_entries)
    raw_entries = [e for e in entries if e.get("scope") == "raw"]
    raw_s = sum(e["seconds"] for e in raw_entries)
    raw_n = len(raw_entries)
    client_entries = [e for e in entries if e.get("scope") == "client"]
    client_s = sum(e["seconds"] for e in client_entries)
    client_n = len(client_entries)

    return {
        "summary": {
            "total_seconds": round(total_s, 2),
            "total_requests": total_n,
            "formatted": _fmt_seconds(total_s),
            "group_seconds": round(group_s, 2),
            "group_requests": group_n,
            "group_formatted": _fmt_seconds(group_s),
            "raw_seconds": round(raw_s, 2),
            "raw_requests": raw_n,
            "raw_formatted": _fmt_seconds(raw_s),
            "client_seconds": round(client_s, 2),
            "client_requests": client_n,
            "client_formatted": _fmt_seconds(client_s),
        },
        "by_time": by_time,
        "by_model": by_model,
        "by_type": by_type,
        "raw_keys": raw_keys,
    }


def _filter_scopes(entries: list[dict], scopes: set[str] | None) -> list[dict]:
    """Filtert Einträge auf die gewünschten Scopes (owner/group/raw). None = alle.
    Einträge ohne scope-Feld (alte CSV-Zeilen) zählen als 'owner'."""
    if not scopes:
        return entries
    return [e for e in entries if (e.get("scope") or "owner") in scopes]


def get_usage_for_period(period: str = "day", scopes: set[str] | None = None) -> dict:
    """Lädt und aggregiert Usage für einen Zeitraum.

    period: "hour" | "day" | "3days" | "week" | "month" | "year" | "all"
    scopes: optionale Scope-Auswahl (owner/group/raw), None = alle
    """
    now = datetime.now()
    if period == "hour":
        after = now - timedelta(hours=1)
        group = "hour"
    elif period == "day":
        after = now.replace(hour=0, minute=0, second=0, microsecond=0)
        group = "hour"
    elif period == "3days":
        after = now - timedelta(days=3)
        group = "hour"
    elif period == "week":
        after = now - timedelta(days=7)
        group = "day"
    elif period == "month":
        after = now - timedelta(days=30)
        group = "day"
    elif period == "year":
        after = now - timedelta(days=365)
        group = "month"
    else:  # all
        after = None
        group = "month"

    entries = _filter_scopes(load(after=after), scopes)
    return aggregate(entries, group_by=group)


def get_usage_for_range(from_dt: datetime, to_dt: datetime, scopes: set[str] | None = None) -> dict:
    """Lädt und aggregiert Usage für einen benutzerdefinierten Zeitraum."""
    delta = to_dt - from_dt
    if delta.days <= 1:
        group = "hour"
    elif delta.days <= 14:
        group = "day"
    else:
        group = "month"
    entries = _filter_scopes(load(after=from_dt, before=to_dt), scopes)
    return aggregate(entries, group_by=group)
