# Konfiguration – MiniAssistant

Alle Einstellungen sind **optional**. Was nicht gesetzt ist, nutzt sinnvolle Defaults oder wird von Ollama/System übernommen. Eine leere oder fehlende Config-Datei ist gültig.

**Hinweis:** Diese Doku wird mit dem Code mitgepflegt – neue Optionen und Verhalten werden hier ergänzt.

---

## 1. Wo liegt die Config?

| Situation | Datei |
|-----------|--------|
| Projektordner | `./miniassistant.yaml` (im Projektverzeichnis) |
| Nutzer-Config | `~/.config/miniassistant/config.yaml` |

**Reihenfolge:** Wird MiniAssistant mit `-C /pfad/zum/projekt` (bzw. Projektverzeichnis) gestartet und existiert dort `miniassistant.yaml`, wird diese genutzt. Sonst die Datei unter `~/.config/miniassistant/`.

**Umgebungsvariable:** `MINIASSISTANT_CONFIG_DIR` überschreibt das Verzeichnis für die Nutzer-Config (nicht den Dateinamen).

**macOS:** identische Pfade wie auf Linux — `~/.config/miniassistant/`, **nicht** `~/Library/Application Support/`. Logs liegen unter `~/.config/miniassistant/logs/miniassistant.log`, weil launchd stdout nicht von selbst schreibt (der Pfad steht in `launchd/com.miniassistant.plist`).

---

## 2. Übersicht der Bereiche

- **providers** – Anbieter-Konfiguration. Typen: `ollama` (lokal/remote), `google` (Google Gemini API), `openai` (OpenAI / kompatible APIs), `deepseek` (DeepSeek API), `anthropic` (Anthropic Messages API), `claude-code` (Claude Code CLI). Jeder Provider hat einen Namen, ein `type`-Feld und eigene Modelle/Optionen.
- **fallbacks** – (optional) Globale Fallback-Modelle bei Fehler (Timeout, HTTP-Fehler).
- **subagents** – (optional) Liste von Worker-Modellen, die der Hauptagent delegieren kann.
- **server** – Web-UI/API (Host, **Port**, Token)
- **agent_dir** – Verzeichnis mit SOUL.md, IDENTITY.md, TOOLS.md, USER.md
- **workspace** – (optional) Arbeitsverzeichnis; dem Modell bekannt für Merkdateien/Notizen
- **search_engines** – (optional) Suchmaschinen (SearXNG); pro Eintrag eine URL. Z. B. `main` und `vpn` (VPN nur bei Aufforderung nutzen).
- **default_search_engine** – (optional) Welche Engine standardmäßig genutzt wird; fehlt sie, gilt die erste.
- **max_chars_per_file** – Zeichenlimit pro Agent-Datei im System-Prompt
- **scheduler** – (optional) Geplante Jobs (Cron/„in N Minuten“) via Tool `schedule`
- **chat_clients** – (optional) Chat-Clients: Matrix, Discord und Telegram
- **email** – (optional) E-Mail-Konten (IMAP/SMTP). Mehrere Konten möglich; der Assistent kann Mails lesen, schreiben und senden über die eingebauten `send_email` und `read_email` Tools.
- **onboarding_complete** – (intern) Wird **nur** auf `true` gesetzt, wenn in der Web-UI beim Onboarding/Setup auf **„Speichern”** geklickt wurde. Das CLI-`config` legt nur Config und Agent-Dateien an und setzt dieses Flag **nicht** – so bleibt der Onboarding-Button sichtbar, bis der Nutzer das Setup in der Web-UI abschließt und speichert. Default: `false`.
- **memory** – (optional) Einstellungen für den Memory-Auszug im System-Prompt (z. B. `max_chars_per_line`).
- **mempalace** – (optional) Semantischer Memory (ChromaDB). Ersetzt den Markdown-Auszug durch L0+L1 (~500–900 Tokens) + `search_memory` Tool. Inkl. `language` für Entity-Detection (z. B. `de`).
- **chat** – (optional) Smart Compacting: `context_quota` (Anteil von `num_ctx` der genutzt wird, Default 0.85). Bei Überschreitung wird der Chatverlauf automatisch komprimiert.
- **vision** – (optional) Vision-Modell für Bildanalyse. Kann Modellname (String) oder Objekt mit `model` und `num_ctx` sein.
- **image_generation** – (optional) Modell für Bildgenerierung. Gleiches Format wie `vision`.
- **avatar** – (optional) Bot-Profilbild. Dateipfad (PNG empfohlen) oder URL. Wird beim Onboarding abgefragt.

---

## 3. providers

Jeder Anbieter wird unter `providers.<name>` konfiguriert. Das Feld `type` bestimmt das Protokoll. Der **erste** Provider ist der Default.

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `type` | string | nein | `ollama` | Protokoll/API-Typ: `ollama` (lokal/remote), `google` (Google Gemini API), `openai` (OpenAI / kompatible APIs), `deepseek` (DeepSeek API), `anthropic` (Anthropic Messages API), `claude-code` (Claude Code CLI). |
| `api_key` | string | nein | (keins) | API-Key für authentifizierte Endpoints (Ollama Online, Google Gemini, OpenAI, DeepSeek, Anthropic API). Wird in der WebUI maskiert. |
| `base_url` | string | nein | `http://127.0.0.1:11434` | API-Endpoint (Host + Port). Bei `google`: Default `https://generativelanguage.googleapis.com`. Bei `openai`: Default `https://api.openai.com`. Bei `deepseek`: Default `https://api.deepseek.com`. Bei `anthropic`: Default `https://api.anthropic.com`. Bei `claude-code`: nicht nötig. |
| `num_ctx` | integer | nein | `65536` | Kontextlänge in Tokens (global). Wenn leer: versucht MiniAssistant die Context-Größe providerseitig auszulesen (Ollama/OpenAI-kompatibel/llama-swap/Google/Anthropic); bei llama-swap zusätzlich `/upstream/{model}/models` und `/upstream/{model}/slots`; gibt die API nichts zurück, wird `65536` angenommen. Pro Modell siehe `model_options`. |
| `think` | boolean/string | nein | (nicht gesetzt) | **Reasoning/Thinking:** `true` aktiviert, **`false` deaktiviert** (von Ollama unterstützt). String (`"low"`/`"medium"`/`"high"`, bei offenen Modellen z. B. Qwen auch `"off"`/`"xhigh"`) setzt `reasoning_effort` explizit für OpenAI-kompatible Provider – bei `true` wird kein `reasoning_effort` gesendet (Backend-Default). Ohne Angabe entscheidet das Modell. |
| `options` | Objekt | nein | `{}` | Globale [Ollama ModelOptions](https://docs.ollama.com/api/chat#modeloptions); werden mit `model_options[Modell]` überschrieben. |
| `model_options` | Objekt | nein | `{}` | **Optionen pro Modell** (Modellname → Optionen). Überschreibt die globalen `options` bzw. `num_ctx` für dieses Modell. Z. B. `qwen3:14b: { num_ctx: 32768 }`. |

### options (alle optional)

Alles unter `providers.<name>.options` wird 1:1 an die API übergeben. Fehlt etwas, nutzt der Provider seine Defaults – es muss nichts gesetzt werden.

| Option | Typ | Kurzbeschreibung |
|--------|-----|------------------|
| `temperature` | float | Zufälligkeit (niedriger = deterministischer, höher = kreativer). |
| `top_p` | float | Nucleus Sampling. |
| `top_k` | integer | Nur die K wahrscheinlichsten nächsten Tokens. |
| `num_ctx` | integer | Kontextlänge (alternativ als Top-Level-Key im Provider). |
| `num_predict` | integer | Maximale Anzahl zu generierender Tokens. |
| `seed` | integer | Fester Seed für reproduzierbare Ausgaben. |
| `min_p` | float | Mindest-Wahrscheinlichkeit für Token. |
| `repeat_penalty` | float | Wiederholungsstrafe (>1.0 = weniger Wiederholungen, z. B. 1.1). Alias: `repetition_penalty`. |
| `repeat_last_n` | integer | Anzahl Tokens die für repeat_penalty berücksichtigt werden. |
| `stop` | string/array | Stop-Sequenzen. |

**Beispiel (inkl. Optionen pro Modell):**

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://192.168.1.10:11434
    num_ctx: 8192
    think: true              # Global: Thinking/Reasoning an (für alle Modelle)
    options:
      temperature: 0.7       # Globale Optionen (gelten als Default)
      top_p: 0.9
      top_k: 40
    model_options:            # Pro Modell: überschreibt globale options + think
      "qwen3:14b":
        num_ctx: 32768
        temperature: 0.4      # Qwen3 soll deterministischer antworten
        think: true            # Thinking explizit an (überschreibt global)
      "llama3.2:1b":
        num_ctx: 4096
        temperature: 0.9      # Llama soll kreativer sein
        think: false           # Kein Thinking für kleines Modell
      "deepseek-r1:14b":
        num_ctx: 65536
        # think wird von global geerbt (true)
        # temperature wird von global geerbt (0.7)
```

> **Wichtig:** Einträge in `model_options` **überschreiben** die globalen `options` pro Modell – nicht andersherum. Nicht gesetzte Werte werden von `options` geerbt. Das gilt für **alle** Optionen: `temperature`, `top_p`, `top_k`, `num_ctx`, `think`, `num_predict`, `seed`, `min_p`, `stop` usw.

### Mehrere Provider (Multi-Ollama)

Du kannst **mehrere Ollama-Instanzen** auf verschiedenen Servern/Ports nutzen. Jeder zusätzliche Provider bekommt einen eigenen Namen unter `providers` und eine eigene `base_url`. Modelle werden mit **Provider-Präfix** angesprochen (z. B. `ollama2/llama3.3:70b`).

```yaml
providers:
  ollama:                              # Default-Provider (kein Präfix nötig)
    type: ollama
    base_url: http://127.0.0.1:11434
    think: true
    models:
      default: qwen3:14b
      aliases:
        quick: llama3.2:1b
  ollama2:                             # Zweiter Provider (z.B. GPU-Server)
    type: ollama
    base_url: http://192.168.1.20:11434
    think: false
    options:
      temperature: 0.5
    model_options:
      "llama3.3:70b":
        num_ctx: 65536
    models:
      aliases:
        big: llama3.3:70b
```

**Nutzung:**
- `qwen3:14b` → Default-Provider (`ollama`, `http://127.0.0.1:11434`)
- `ollama2/llama3.3:70b` → Zweiter Provider (`http://192.168.1.20:11434`)
- `ollama2/big` → Alias → `ollama2/llama3.3:70b`
- `/model ollama2/big` → Wechselt zum zweiten Provider
- `/models ollama2` → Listet alle Modelle auf dem zweiten Provider

Jeder Provider hat eigene `options`, `model_options`, `think`, `num_ctx` und `models.aliases`. Ohne Präfix wird immer der Default-Provider (`ollama`) verwendet.

---

## 4. server

Web-UI und API (Bind-Adresse, **Port**, Token). Port und Host sind einstellbar (Config oder `miniassistant serve --port 8080 --host 0.0.0.0`).

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `host` | string | nein | `127.0.0.1` | Bind-Adresse (`0.0.0.0` = alle Interfaces). |
| `port` | integer | nein | `8765` | Port für HTTP. |
| `token` | string | nein | (wird bei erstem `serve` erzeugt) | API/Web-Zugriff nur mit diesem Token (Header `Authorization: Bearer …` oder `?token=…`). |
| `debug` | boolean | nein | `false` | Wenn `true`: API-Antworten enthalten `_debug` (Request/Response-JSON); zusätzlich wird ins Verzeichnis **debug/** geschrieben: **chat.log** (jeder Ollama-Request und -Response im Rohformat, inkl. erster Prompts) und **serve.log** (Serve-Start, jeder eingehende Request). Beide Dateien liegen unter dem Config-Verzeichnis (z. B. `~/.config/miniassistant/debug/`). |
| `show_estimated_tokens` | boolean | nein | `false` | Wenn `true`: Vor jedem Ollama-Call wird die geschätzte Token-Anzahl (System-Prompt, Messages, Tools, Gesamt) ins Server-Log geschrieben. Format: `INFO:     Estimated tokens – system: X, messages: Y, tools: Z, total: N`. Nützlich zur Kontrolle des Kontextverbrauchs bei lokalen LLMs. |
| `log_agent_actions` | boolean | nein | `false` | Wenn `true`: Jeder Prompt, Thinking, Antwort und Tool-Call wird in `$config_dir/logs/agent_actions.log` protokolliert. Einträge werden durch `---` getrennt. Kann in der Web-UI unter **Logs** live eingesehen werden. |
| `show_context` | boolean | nein | `false` | Wenn `true`: Vor jedem Ollama-Call wird der **vollständige Kontext** (System-Prompt, Messages, Token-Schätzung, verbleibende Tokens für Response/Thinking) in `$config_dir/logs/context.log` geschrieben. Format analog zu `agent_actions.log` mit Zeitstempel. Nützlich zum Debugging des Kontexts und Token-Budgets. |
| `track_usage` | boolean | nein | `false` | Wenn `true`: Jeder LLM-Aufruf wird mit Zeitstempel, Modell, Typ und Dauer (Sekunden) in `$config_dir/usage/usage.csv` aufgezeichnet. Typen: `chat`, `vision`, `subagent`, `image` (Erfolg) sowie `chat_error`, `vision_error`, `subagent_error`, `image_error` (Timeout/Fehler – inkl. Retry-Zeit). Die Daten können in der Web-UI unter **Nutzung** (`/nutzung`) mit Zeitfiltern und Charts eingesehen werden. |
| `rate_limit` | integer | nein | `100` | Maximale Anzahl Anfragen pro IP-Adresse **pro Minute** (Sliding-Window). Gilt für alle Endpunkte außer statischen Dateien. Bei Überschreitung: HTTP 429 mit `Retry-After: 60`. Auf `0` setzen zum Deaktivieren. |
| `log_rotate_mb` | integer | nein | `20` | Größen-Rotation für `agent_actions.log` (und Group-Tee-Logs): erreicht die Datei N MB, wird sie zu `.1` rotiert (`.1`→`.2` usw.). `0` = Rotation aus. Greift nur, wenn `log_agent_actions` aktiv ist (Rotation passiert beim Schreiben). |
| `log_rotate_keep` | integer | nein | `3` | Anzahl behaltener rotierter Generationen (`.1` bis `.N`); ältere werden verworfen. |
| `trust_forwarded` | boolean | nein | `false` | Nur hinter einem **vertrauenswürdigen** Reverse-Proxy auf `true` setzen. Dann werden `X-Forwarded-For`/`X-Real-IP` als echte Client-IP genutzt (für Rate-Limit und Brute-Force-Schutz). **Ohne diese Option** sieht der Server hinter einem Proxy jede Anfrage als von `127.0.0.1` kommend → alle Clients teilen sich einen Zähler, und ein einzelner Angreifer kann per fehlgeschlagener Logins **alle** Nutzer 1 h aussperren. **Niemals** ohne davorgeschalteten Proxy aktivieren, sonst kann jeder Client seine IP per Header fälschen. Läuft der Proxy auf einem **anderen Host** (Bind `0.0.0.0` nötig), stattdessen `trusted_proxies` verwenden. |
| `trusted_proxies` | Liste | nein | `[]` | Peer-IPs, deren `X-Forwarded-For`/`X-Real-IP` akzeptiert wird (z. B. `["10.0.0.1"]` = IP des Reverse-Proxys). Sobald gesetzt, wird `trust_forwarded` **ignoriert**: Nur Requests, die direkt von einer dieser IPs kommen, dürfen forwarden — Direktzugriffe am Proxy vorbei können ihre IP damit **nicht** mehr fälschen und zählen mit ihrer echten Peer-IP. Der sichere Weg, wenn der Proxy auf einem anderen Host läuft und der Port deshalb auf `0.0.0.0` gebunden ist. Einträge können auch CIDR sein (`"10.0.0.0/8"`). **Achtung:** Es zählt die *TCP-Peer-IP*, nicht die Host-IP — bei Proxy auf derselben Maschine also `"127.0.0.1"` eintragen (oder stattdessen `trust_forwarded: true`), bei Docker/NAT die Gateway-IP. |

**Body-Size-Limits (fix):** Chat-, Onboarding-, OpenAI-compat-, Raw-Proxy- und Webhook-Endpoints akzeptieren bis zu **35 MB** (Bilder/Audio/Dokumente als base64). Config + andere `/api/*` Endpoints: **1 MB**. Bei Überschreitung: HTTP 413.

**SSRF-Schutz:** `read_url`, `check_url`, `download_file` lehnen Requests zu privaten/Loopback-/Link-Local-/Cloud-Metadata-Hosts ab — auch wenn ein öffentlicher Host per Redirect dorthin verweist. Pro Redirect-Hop wird neu geprüft.

**Keine API-Docs:** Die FastAPI-Auto-Dokumentation (`/docs`, `/redoc`, `/openapi.json`) ist deaktiviert — sie würde die komplette API-Struktur ohne Auth offenlegen.

**Webhook-Token:** In der `/webhooks` UI wird der Token maskiert dargestellt (`xxxx…yyyy`). Plaintext nach Erstellung einmal per Alert, danach on-demand via Reveal-Button (Endpoint `GET /api/webhook/{wid}/token`, server.token-authed).

Wenn `token` nicht gesetzt ist, wird beim ersten Start von `miniassistant serve` eines generiert und in der Config gespeichert.

### Reverse Proxy (Nginx)

Um MiniAssistant über einen Reverse Proxy erreichbar zu machen, müssen folgende Endpunkte weitergeleitet werden:

| Endpunkt | Methode | Zweck |
|----------|---------|-------|
| `/api/chat/stream` | POST | Chat mit Streaming (SSE) – Haupt-Endpunkt |
| `/api/chat` | POST | Chat ohne Streaming |
| `/api/chat/tool_result` | POST | Tool-Ergebnis zurückgeben |
| `/api/token` | GET | Auth-Token abrufen |
| `/v1/chat/completions` | POST | OpenAI-kompatibler Endpunkt |

Minimale Nginx-Konfiguration:

```nginx
location /api/ {
    proxy_pass http://127.0.0.1:8765;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;

    # Pflicht für SSE (Streaming)
    proxy_buffering off;
    proxy_cache off;
    proxy_set_header Connection '';
    proxy_http_version 1.1;
    chunked_transfer_encoding on;
}

location /v1/ {
    proxy_pass http://127.0.0.1:8765;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

Der Token muss bei jedem Request im Header mitgeschickt werden: `Authorization: Bearer <token>`.

> **Wichtig hinter dem Proxy:** Damit Rate-Limit und Brute-Force-Schutz die echte Client-IP sehen, muss der Proxy `X-Forwarded-For`/`X-Real-IP` setzen (siehe `proxy_set_header` oben) **und** in der Config entweder `server.trust_forwarded: true` (Proxy auf gleicher Maschine, Bind `127.0.0.1`) oder `server.trusted_proxies: ["<Proxy-IP>"]` (Proxy auf anderem Host, Bind `0.0.0.0`) gesetzt sein. Ohne beides zählt jeder Request gegen die Proxy-IP — dann sperrt ein einzelner Angreifer alle Nutzer aus.

---

## 5. models (pro Provider: providers.\<name\>.models)

Standard-Modell und Aliase gelten **pro Provider**. Sie stehen unter **`providers.<name>.models`**. Aliase werden immer aufgelöst (Chat, `/model`, invoke_model).

Für **Cross-Provider-Zugriff** (z.B. Subagents) wird das Modell mit **Provider-Präfix** angegeben: `ollama2/llama3.3:70b`.

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `default` | string | nein | (keins) | Modellname für die Standard-Session (z. B. `llama3.2`). |
| `aliases` | Objekt | nein | `{}` | Kurznamen → Modellname, z. B. `compiler: qwen2.5-coder:14b`. |
| `list` | array | nein | (nicht gesetzt) | Optional: Liste erlaubter Modelle (Einschränkung). |
| `fallbacks` | array | nein | `[]` | **Optional.** Bei Fehler (z. B. HTTP 400, Timeout) nacheinander versuchen; der User sieht „Wechsel zu Modell X (Grund: …)“. |
| `subagents` | boolean | nein | `false` | **Optional.** Wenn `true`: Tool **invoke_model** (Subagenten) aktivieren – Haupt-KI kann ein anderes Modell (Name/Alias) für eine Aufgabe aufrufen. |

**Beispiel (unter Anbieter):**

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: llama3.2
      aliases:
        small: llama3.2
        compiler: qwen2.5-coder:14b
      fallbacks: [llama3.2]   # optional
      subagents: true         # optional, dann invoke_model verfügbar
```

**Subagenten (optional):** Wenn mindestens ein Provider `subagents: true` hat, kann die Haupt-KI mit **invoke_model** ein Modell aufrufen. Für Cross-Provider: `invoke_model(model="ollama2/big", message="...")`. Die Antwort des Subagenten wird der Haupt-KI zurückgegeben.

---

## 6. agent_dir

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `agent_dir` | string | nein | `~/.config/miniassistant/agent` (bzw. `get_config_dir()/agent`) | Verzeichnis mit AGENTS.md, SOUL.md, IDENTITY.md, TOOLS.md, USER.md. |

Absoluter oder relativer Pfad; Tilde wird auf das Home-Verzeichnis aufgelöst.

**Rollen der Dateien (OpenClaw-inspiriert, schlank):** AGENTS.md = optionaler Top-Level-Vertrag (Prioritäten, Grenzen, Qualitätsbarriere; wenige Zeilen). SOUL = Persönlichkeit, Ton, Werte. IDENTITY = Name, Rolle, Ziele, **Antwortsprache** (z. B. „Response language: Deutsch“). TOOLS = Umgebung, Pfade, Hinweise. USER = Nutzer-Präferenzen, Format. AGENTS.md wird zuerst ins Prompt geladen; fehlt sie, erscheint ein Hinweis. Merken über workspace/exec bzw. Memory bei Modellwechsel. **Antwortsprache-Priorität:** `respond_in_input_language: true` (Config) → `Response language:` in IDENTITY.md → Default Deutsch.

---

## 6b. memory

Steuert den **Memory-Auszug** (tägliche Logs unter `agent_dir/memory/YYYY-MM-DD.md`), der in den System-Prompt übernommen wird.

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `enabled` | boolean | nein | `true` | **Master-Switch.** `false` = Memory komplett aus: keine Tagesdateien, kein `last_summary.json`, kein Memory-Block im System-Prompt — und mempalace wird zwangsweise deaktiviert (überschreibt `mempalace.enabled`). Tool `search_memory` verschwindet aus dem Tool-Schema. |
| `max_chars_per_line` | integer | nein | `300` | Maximale Zeichen pro Zeile beim Lesen des Memory. Längere Zeilen werden mit „…“ gekürzt. `0` = keine Kürzung. |
| `days` | integer | nein | `2` | Anzahl Tage Memory für den Auszug (heute + vergangene Tage). Z. B. `2` = heute und gestern. |

**Beispiel:**

```yaml
memory:
  max_chars_per_line: 400
  days: 2
  track_user_id: true
```

**Memory komplett deaktivieren** (Master-Switch — schaltet mempalace zwangsweise mit ab):

```yaml
memory:
  enabled: false
```

| `track_user_id` | boolean | nein | `false` | User-ID (Discord/Matrix) in Memory-Einträgen mitspeichern. Format: `User [discord_id]: ...` bzw. `User [@user:matrix.org]: ...`. Nützlich bei Multi-User-Umgebungen, um Gespräche einzelnen Nutzern zuzuordnen. |

---

## 6b2. chat (Smart Compacting)

Steuert das **automatische Komprimieren** des Chatverlaufs, wenn der Kontext voll wird.

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `context_quota` | float | nein | `0.85` | Anteil von `num_ctx`, der für System-Prompt + Tools + Messages genutzt wird (Bereich: 0.5–0.95). Bei Überschreitung wird Smart Compacting ausgelöst. |

**Funktionsweise:** Wenn `system_prompt + tools + messages` den Wert `num_ctx × context_quota` überschreitet:
1. Ältere Messages werden vom Modell zu einer kurzen Zusammenfassung komprimiert
2. Neueste Messages (≈15% von `num_ctx`) bleiben unverändert
3. Ergebnis im Kontext: `[Zusammenfassung] + [neueste Messages]`

**Skaliert automatisch:** Bei einem 32K-Modell wird ab ~27K komprimiert, bei 128K ab ~111K. Keine festen Token-Limits nötig.

Jeder Exchange wird nach jeder Runde in `memory/YYYY-MM-DD.md` gespeichert — nichts geht verloren wenn Messages aus dem aktiven Kontext entfernt werden.

**Beispiel:**

```yaml
chat:
  context_quota: 0.85
```

---

## 6b3. mempalace (Semantic Memory)

Optional: ersetzt den plain-Markdown-Memory-Auszug durch **mempalace** — eine ChromaDB-basierte semantische Memory-Engine. L0 (Identity) + L1 (Top Moments) gehen in den System-Prompt (~500–900 Tokens statt ~4500). Das LLM bekommt zusätzlich ein `search_memory` Tool. Daten liegen **lokal** unter `agent_dir/mempalace/`. ChromaDB-Telemetrie ist deaktiviert.

**Voraussetzung:** `pip install 'miniassistant[mempalace]'`

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `enabled` | boolean | nein | `false` | Aktiviert mempalace (Palace wird beim ersten Start automatisch erstellt). |
| `wing` | string | nein | `miniassistant` | Wing-Name für gespeicherte Gespräche. |
| `default_room` | string | nein | `conversations` | Default-Room für neue Exchanges. |
| `max_tokens` | integer | nein | `900` | Token-Budget für L0+L1 im System-Prompt (~500–900). |
| `language` | string/list | nein | (leer = `en`) | Sprache(n) für Entity-Detection (Person, Dialog, Topic). Eine Sprache als String (`de`), mehrere als Liste (`[de, en]`). Wirkt process-weit via `MEMPALACE_ENTITY_LANGUAGES` und persistiert in `~/.mempalace/config.json`. |
| `palace_path` | string | nein | `agent_dir/mempalace/palace` | Alternativer ChromaDB-Pfad. |
| `identity_path` | string | nein | `agent_dir/mempalace/identity.txt` | L0 Identity-Datei. |
| `docs_index` | boolean | nein | `true` | Semantischer Docs-Index über `agent_dir/docs/` + `agent_dir/directions/` + `agent_dir/prefs/` (eigene Collection `docs_chunks` im selben Palace). Das LLM bekommt ein `search_docs`-Tool. Die Markdown-Dateien bleiben die einzige Quelle — der Index wird inkrementell per Content-Hash nachgezogen (Service-Start, Speichern im Vorgaben-Editor, 🔄-Button auf `/agent`, Freshness-Check vor jeder Suche). Nur wirksam wenn `mempalace.enabled: true`. |

**Sprach-Hinweis:** Ohne `language` nutzt mempalace englische Entity-Patterns — Personen- und Themen-Erkennung auf deutschem Chatverlauf funktioniert dann schlechter. Für deutschsprachige Assistenten `language: de` setzen.

**Beispiel:**

```yaml
mempalace:
  enabled: true
  wing: miniassistant
  default_room: conversations
  max_tokens: 900
  language: de
```

Wenn `mempalace.enabled: true`, werden `memory.days` / `memory.max_tokens` / `memory.max_chars_per_line` **nicht** mehr benutzt (nur Fallback wenn mempalace nicht verfügbar).

> ⚠️ **Master-Switch:** `memory.enabled: false` deaktiviert mempalace zwangsweise — unabhängig von `mempalace.enabled`. Wer die gesamte Memory-Schicht (Tagesdateien + Palace + `search_memory`-Tool) abschalten will, setzt `memory.enabled: false`.

---

## 6c. search_engines

Mehrere Suchmaschinen (SearXNG) mit fester ID. **default_search_engine** legt fest, welche standardmäßig genutzt wird; fehlt der Eintrag oder ist nur eine Engine konfiguriert, wird diese verwendet.

| Schlüssel | Typ | Beschreibung |
|-----------|-----|--------------|
| `search_engines` | Objekt | `id → { url: "https://..." }`. Z. B. `main`, `vpn`. |
| `default_search_engine` | string | ID der Standard-Engine (optional). |
| `search_engine_strategy` | string | Auswahlstrategie bei mehreren Engines (default: `first`). |

**VPN-Suche:** Eine Engine mit ID, die „vpn“ enthält (z. B. `vpn`, `searxng_vpn`), wird vom Assistenten **nur** genutzt, wenn der Nutzer ausdrücklich VPN/gesicherte Suche wünscht oder es in Prefs (z. B. Suchgewohnheiten) steht. Die Default-Engine ist für die normale Suche.

**Strategien (`search_engine_strategy`):**

| Wert | Verhalten | Wann nutzen |
|------|-----------|-------------|
| `first` (default) | Default-Engine; bei Error/leerem Ergebnis 1× Fallback zu zufälliger anderer | Konservativ, ein Hauptsystem |
| `roundrobin` | Engines rotieren über Queries (Q1→A, Q2→B, Q3→C, Q4→A …); bei Fehler sequenzieller Fallback | **API-Quota schonen**, Load gleichmäßig verteilen |
| `fallback` | Default zuerst, bei Fehler alle anderen sequenziell durch | Maximale Resilienz, eine Engine bevorzugt |
| `random` | Zufällige Engine pro Query, kein Fallback | Einfaches Load-Spread ohne State |
| `specific` | Nur Default-Engine, NIE Fallback | Wenn nur eine Engine vertrauenswürdig ist |

**Wichtig — `roundrobin`:** Mit 3 Engines sieht jede ~33 % des Traffics; jede Query trifft **eine** Engine (nicht alle gleichzeitig). Fällt die zugewiesene aus → automatisch nächste in Rotation. Thread-safe; Counter ist in-process (bei Service-Restart wieder bei 0).

**Beispiel:**

```yaml
search_engines:
  main:
    url: https://search.example.org
  vpn:
    url: https://search-vpn.example.org
  vpn2:
    url: https://search-vpn2.example.org
default_search_engine: main
search_engine_strategy: roundrobin    # Load auf alle 3 verteilen
```

---

## 6d. read_url (Proxy-Konfiguration)

Das Tool `read_url` unterstützt optionale Proxy-Konfiguration für serverseitige URL-Abrufe. Ohne Konfiguration wird immer direkt verbunden. Der Assistent kennt die konfigurierten Proxy-Namen und kann per `proxy`-Parameter gezielt einen auswählen.

| Schlüssel | Typ | Beschreibung |
|-----------|-----|--------------|
| `read_url.proxies` | Objekt | Benannte Proxies: `name → URL`. Leerstring `""` = direkter Slot (kein Proxy). |
| `read_url.default_proxy` | string | Welcher Proxy standardmäßig genutzt wird (Name aus `proxies`). Fehlt er: erster Eintrag. |
| `read_url.proxy_strategy` | string | Auswahlstrategie wenn kein expliziter Name angegeben (default: `first`). |

**Strategien (`proxy_strategy`):**

| Wert | Verhalten |
|------|-----------|
| `first` | `default_proxy` nutzen, sonst ersten Eintrag (default) |
| `random` | Zufällig aus allen Einträgen wählen |
| `roundrobin` | Reihum rotieren (thread-safe) |
| `none` | Immer direkt verbinden, auch wenn Proxies konfiguriert sind |

**Wichtig:** `first` ohne konfigurierte Proxies = direkte Verbindung (= `none`). Ein Leerstring `""` als Proxy-URL ist ein expliziter Direkt-Slot — nützlich für Roundrobin mit gelegentlich direktem Zugriff.

**Unterstützte Proxy-Formate:**
```
http://host:port
https://host:port
socks5://host:port              # socksio ist in den Base-Dependencies enthalten
socks5://user:pass@host:port
```

**Standardbeispiel (VPN-Proxy, default direkt):**
```yaml
read_url:
  proxies:
    direct: ""                        # kein Proxy (direkter Slot)
    vpn: "socks5://10.0.0.1:1080"
  default_proxy: direct               # Standard: kein Proxy
  proxy_strategy: first
```
Der Assistent kann dann explizit `proxy: "vpn"` in `read_url` angeben, wenn er über den Proxy gehen soll.

**Roundrobin zwischen mehreren Proxies:**
```yaml
read_url:
  proxies:
    vpn1: "socks5://10.0.0.1:1080"
    vpn2: "socks5://10.0.0.1:1081"
    direct: ""
  proxy_strategy: roundrobin
```

**Immer einen festen Proxy (kein manuelles Auswählen nötig):**
```yaml
read_url:
  proxies:
    vpn: "socks5://10.0.0.1:1080"
  default_proxy: vpn
  proxy_strategy: first
```

---

## 7. Weitere Optionen

| Schluessel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `workspace` | string | nein | `~/.config/miniassistant/workspace` | Arbeitsverzeichnis fuer Kompilate, Notizen, Merkdateien. |
| `search_engines` | Objekt | nein | `{}` | Suchmaschinen: `id → { url: "https://..." }`. Z. B. `main`, `vpn`. Wenn nicht leer: Tool `web_search` mit optionalem Parameter `engine`. |
| `default_search_engine` | string | nein | (erste Engine) | ID der Standard-Suchmaschine. Fehlt sie oder ist nur eine Engine konfiguriert, wird diese genutzt. |
| `max_chars_per_file` | integer | nein | `500` | Maximale Zeichen pro Agent-Datei (SOUL.md, IDENTITY.md, TOOLS.md, USER.md, AGENTS.md) die in den System-Prompt geladen werden. Längere Dateien werden gekürzt. Kleiner = weniger Kontextverbrauch. |
| `prefs_max_chars` | integer | nein | `2500` | Maximale Zeichen gesamt fuer Stored preferences (prefs/*, *.md im agent_dir). |
| `prefs_max_chars_per_file` | integer | nein | `1000` | Maximale Zeichen pro Pref-Datei; jede Datei wird vor dem Einbau auf dieses Limit gekuerzt. |
| `respond_in_input_language` | boolean | nein | `false` | Wenn `true`: Antwortet automatisch in der Sprache des eingehenden Nutzerprompts (Spracherkennung). Überschreibt die `Response language` in IDENTITY.md. Nützlich bei Multi-User-Bots (Matrix/Discord) mit gemischten Sprachen. Default bleibt Deutsch wenn nicht gesetzt und IDENTITY.md keine Sprache vorgibt. |
| `scheduler` | Objekt | nein | (nicht gesetzt) | Wenn `enabled: true`: Tool **schedule** verfuegbar. |
| `stream_thinking_token_budget` | integer | nein | `3000` | Stream-Guard: max. Thinking-Tokens ohne Content/Tool-Call, danach Runden-Abbruch + Loop-Recovery. Bei ausführlich denkenden Modellen (z. B. 35B mit langen Directions) ggf. erhöhen (`6000`). `0` = aus. |
| `stream_loop_freq_threshold` | integer | nein | `5` | Doom-Loop-Detektor: gleiche Zeile N× im 30-Zeilen-Fenster (`stream_loop_freq_window`) → Abbruch. Bei Output mit legitimen Wiederholungen (Changelogs mit gleichen Commit-Messages) ggf. erhöhen (`8`). |
| `schedule_slim_prompt` | boolean | nein | `true` | Scheduled/Webhook-Tasks bekommen einen schlanken System-Prompt: Persona (SOUL/IDENTITY/USER), Environment und alle Verhaltensregeln bleiben; Chat-Memory/Palace, Prefs sowie Vision/Voice-Abschnitte entfallen (kein Chat-Kontext nötig, Directions definieren Format selbst). Spart ~2k Tokens pro Run. `false` = voller Prompt wie im Chat. |
| `schedule_lazy_tools` | boolean | nein | `true` | Scheduled/Webhook-Tasks laden nur Core-Tool-Schemas (exec, web_search, read_url, invoke_model, send_image, …) plus per Keyword getriggerte Gruppen. In der Task referenzierte `directions/*.md` werden für den Keyword-Scan vorgelesen, damit dort verlangte Tools (z. B. email) geladen werden. `false` = alle Tool-Schemas wie bisher. |
| `chat_clients` | Objekt | nein | (nicht gesetzt) | Chat-Client-Anbindungen (Matrix, Discord, Telegram). Siehe unten. |

---

## 7a. chat_clients

Chat-Clients werden unter `chat_clients:` konfiguriert. Momentan unterstuetzt: **Matrix**, **Discord** und **Telegram**.

### Matrix

**Abhaengigkeit:** `pip install miniassistant[matrix]` (matrix-nio + mistune fuer HTML-Formatierung). Fuer E2EE: `pip install miniassistant[matrix-e2e]` + `apt install libolm-dev` (macOS: `brew install libolm`; `install.sh` setzt dort `CFLAGS`/`LDFLAGS` auf den Brew-Prefix, sonst findet python-olm die Header nicht).

**Config:**

| Schluessel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `enabled` | boolean | nein | `true` | `false` = Matrix-Bot nicht starten. |
| `homeserver` | string | ja | - | Serveradresse (z. B. `https://matrix.example.org`). |
| `bot_name` | string | nein | `MiniAssistant` | Anzeigename des Bots. |
| `user_id` | string | ja | - | Matrix-Benutzer-ID (z. B. `"@bot:example.org"` - wegen @ in Anfuehrungszeichen). |
| `token` | string | ja | - | Access Token des Bot-Accounts. |
| `device_id` | string | nein | `miniassistant` | Device-ID aus der Login-Antwort (wichtig fuer E2EE). |
| `encrypted_rooms` | boolean | nein | `true` | E2EE aktivieren/deaktivieren. |

**Nachrichten-Formatierung:** Der Bot sendet Nachrichten mit HTML-Formatierung (`org.matrix.custom.html`). Markdown wird automatisch via `mistune` zu HTML konvertiert, sodass **fett**, *kursiv*, `code` und Listen in Matrix-Clients korrekt dargestellt werden.

### Discord

**Abhaengigkeit:** `pip install miniassistant[discord]` (discord.py).

**Config:**

| Schluessel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `enabled` | boolean | nein | `true` | `false` = Discord-Bot nicht starten. |
| `bot_token` | string | ja | - | Bot-Token aus dem Discord Developer Portal. |
| `command_prefix` | string | nein | `!` | Befehlspraefix (momentan nicht genutzt, fuer spaeter). |

**Discord-Bot einrichten:**

1. Im [Discord Developer Portal](https://discord.com/developers/applications) eine neue Application erstellen.
2. Unter **Bot**: Token generieren und in die Config eintragen.
3. Unter **Bot > Privileged Gateway Intents**: **Message Content Intent** aktivieren.
4. Bot einladen: OAuth2 > URL Generator > Scopes: `bot`, Permissions: `Send Messages`, `Read Message History`.
5. Der Bot reagiert auf **DMs** und **@-Mentions** in Channels.

**Nachrichten-Formatierung:** Discord unterstuetzt nativ Markdown - keine Konvertierung noetig.

**Befehle:** `/model MODELLNAME` und `/models` funktionieren in Matrix, Discord und Telegram. **`/new`** (neue Session, Verlauf leeren, Memory bleibt im Prompt) wirkt nur in **Web-UI und CLI** – in Matrix und Discord wird `/new` ignoriert (keine Antwort), da dort pro Nutzer ohnehin eine Session läuft. **Alle Befehle können auch mit `:` statt `/` eingegeben werden** (z.B. `:new`, `:model NAME`), was besonders auf Matrix-Mobile nützlich ist, da dort `/`-Befehle vom Client abgefangen werden.

### Telegram

**Keine Extra-Abhaengigkeit** — der Telegram-Bot laeuft ueber die Bot-HTTP-API (Long-Polling, httpx ist bereits Teil der Basis-Installation).

**Config:**

| Schluessel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `enabled` | boolean | nein | `true` | `false` = Telegram-Bot nicht starten. |
| `bot_token` | string | ja | - | Bot-Token von @BotFather. |

```yaml
chat_clients:
  telegram:
    enabled: true
    bot_token: "123456789:AAF..."
```

**Telegram-Bot einrichten:**

1. In Telegram **@BotFather** anschreiben, `/newbot`, Name + Username (endet auf `bot`) waehlen.
2. Den Token aus der BotFather-Antwort in die Config eintragen, Service neu starten.
3. **Fuer Gruppen wichtig:** Bei BotFather `/setprivacy` → **Disable** setzen. Sonst sieht der Bot in Gruppen nur @-Mentions und Commands — Auto-Context und `read_recent_messages` bleiben dann leer.
4. Der Bot reagiert auf **DMs** (jede Nachricht) und **@-Mentions** in Gruppen (Default-Modus, pro Chat unter `/rooms` aenderbar).

**Besonderheiten gegenueber Matrix/Discord:**

- Die Telegram Bot-API hat **keine History-Endpoints**. MiniAssistant fuehrt einen eigenen Nachrichten-Cache (`telegram_history.json` im Config-Verzeichnis, letzte ~300 Nachrichten pro Chat, restart-fest). `read_recent_messages`, `search_chat_history` und der Gruppen-Auto-Context sehen nur Nachrichten, die der Bot **live empfangen** hat.
- Telegram-Bots koennen ihre Chats **nicht auflisten** — ein Chat erscheint unter `/rooms` erst, nachdem der Bot dort eine Nachricht gesehen hat (Registry `telegram_chats.json`).
- Chat-IDs sind numerisch, Gruppen negativ (z.B. `-1001234567890`). Bei privaten Chats gilt User-ID = Chat-ID.
- Nachrichten-Limit **4096 Zeichen**; laengere Antworten werden automatisch gesplittet.
- **Gruppen-Trust:** Wird der Bot von einem freigeschalteten User in eine Gruppe geholt, sind alle Gruppenmitglieder vertraut (Inviter wird beim Hinzufuegen erfasst und in `telegram_inviters.json` persistiert). Bei Bestandsgruppen: Bot entfernen und von einem authed User neu hinzufuegen.
- **Sprachnachrichten** funktionieren wie bei Discord: Voice → STT → Agent → TTS-Antwort (bei konfiguriertem `voice:`-Block).
- Group-Mode-Einstellungen liegen unter `chat_clients.telegram.chat_settings.<chat_id>`, Antwort-Modi unter `chat_clients.telegram.chat_modes` — gleiche Felder wie bei Matrix/Discord, konfigurierbar ueber `/rooms`.

### Gruppenraeume: room_modes & room_settings (Matrix) / channel_modes & channel_settings (Discord) / chat_modes & chat_settings (Telegram)

Am einfachsten ueber die **Web-UI unter `/rooms`** konfigurierbar (Zahnrad-Button pro Raum) — die Keys landen in der Config unter `chat_clients.matrix.room_settings.<room_id>`, `chat_clients.discord.channel_settings.<channel_id>` bzw. `chat_clients.telegram.chat_settings.<chat_id>`.

**Antwort-Modus** (`room_modes` / `channel_modes`): `always` | `mention` | `off` pro Raum. Default: `always` in DMs, `mention` in Gruppen. Bei `always` in Gruppen werden **Quote-Replies auf Nachrichten anderer User ignoriert** (Mensch-zu-Mensch), ausser der Bot ist erwaehnt oder die zitierte Nachricht stammt vom Bot. Raum-Betritte/-Austritte triggern den Bot nie.

**room_settings / channel_settings** (pro Raum, alle optional):

| Schluessel | Typ | Default | Beschreibung |
|-----------|-----|---------|--------------|
| `context` | `agent` \| `group` | `group` ab 3 Mitgliedern | `group` = schlanker Kontext ohne persoenliche Daten, `exec` sandboxed (bwrap auf Linux, `sandbox-exec`/Seatbelt auf macOS). |
| `language` | `auto`, `de`, `en`, ... | `auto` | Antwortsprache erzwingen. |
| `tools_allow` | Liste | Auto-Default | Tool-Whitelist (nur Group-Mode-Tools erlaubt). |
| `workspace_subdir` | string | aus Raum-ID | Workspace-Ordner unter `<workspace>/groups/`. |
| `auto_context_count` | 0–20 | 3 | Vorherige Raum-Nachrichten als Kontext (0 = aus). |
| `auto_context_max_chars` | 20–5000 | 200 | Truncate pro Kontext-Nachricht. |
| `auto_context_max_age_min` | 0–10080 | 360 | Aeltere Nachrichten fliegen ganz raus (0 = kein Limit). |
| `user_daily_limit` | 0–100000 | 0 | **Nachrichten pro User pro Tag** (0 = unbegrenzt). Drueber wird verworfen; ein Hinweis pro User/Tag, danach still. Zaehler in-memory: Reset um Mitternacht und bei Neustart. |
| `user_daily_limit_warn` | 0–100 | 0 | Wenn ≤ N Nachrichten uebrig: Bot sagt dem User in dessen Sprache, wie viele noch (0 = keine Warnung). |
| `docs_in_sandbox` | bool | false | Agent-Doku read-only nach `/docs/` mounten. |
| `mid_task_inject` | bool | true | Nachrichten bei beschaeftigtem Bot in die laufende Aufgabe injizieren statt sie abzulehnen. Im Group-Mode steuert nur der Auftraggeber direkt (`steer`), andere Nutzer werden eingereiht (`queue`). Global-Abschaltung: `mid_task_inject: false` (Top-Level). |
| `search_chat_history_max` | 10–500 | 200 | Scan-Limit fuer `search_chat_history`. |
| `model_switch` / `models_allow` / `model` | — | aus | `/model`-Wechsel im Raum erlauben + Allowlist + Raum-Modell. |

### Auth-Flow (Matrix + Discord + Telegram)

1. **Nutzer schreibt dem Bot** (Matrix-/Discord-/Telegram-DM oder @-Mention).
2. **Der Bot** erzeugt einen Code und sendet ihn direkt im Chat: "Dein Auth-Code: **ABC123**. Antworte mit: `/auth ABC123`"
3. **Nutzer antwortet direkt im Chat** mit `/auth ABC123` (oder nur dem Code).
4. **Die App** prueft den Code (gueltig 30 Minuten), speichert den Nutzer als autorisiert.
5. Alternativ in der Web-UI: `/auth matrix ABC123`, `/auth discord ABC123` bzw. `/auth telegram ABC123`.

**Speicherort:** Auth-Daten liegen unter `config/auth/` (`pending_codes.json`, `authorized.json`). Alte Daten aus `config/matrix/` werden automatisch migriert.

### Token und device_id fuer Matrix

`token` und `device_id` kommen aus der Login-Antwort des Matrix-Servers:

```bash
curl --request POST \
  --url "https://DEIN_HOMESERVER/_matrix/client/v3/login" \
  --header "Content-Type: application/json" \
  --data '{
  "type": "m.login.password",
  "identifier": { "type": "m.id.user", "user": "BOT_BENUTZERNAME" },
  "password": "BOT_PASSWORT"
}'
```

`token` = `access_token`, `user_id` in Anfuehrungszeichen, `device_id` exakt aus der Antwort.

---

## 7b. email

E-Mail-Konten werden unter `email.accounts` konfiguriert. Der Assistent nutzt die eingebauten `send_email` und `read_email` Tools — kein Python-Code nötig. Mails lesen (IMAP), schreiben und senden (SMTP) funktioniert direkt über Tool-Aufrufe.

**Mehrere Konten:** Jedes Konto hat einen frei wählbaren Namen. `default` gibt an, welches Konto standardmäßig genutzt wird.

| Schlüssel | Typ | Pflicht? | Default | Beschreibung |
|-----------|-----|----------|---------|--------------|
| `email.default` | string | nein | (erstes Konto) | Name des Standard-Kontos. |
| `email.accounts.<name>.imap_server` | string | ja | — | IMAP-Server (z. B. `imap.gmail.com`). |
| `email.accounts.<name>.imap_port` | integer | nein | `993` | IMAP-Port. |
| `email.accounts.<name>.smtp_server` | string | ja | — | SMTP-Server (z. B. `smtp.gmail.com`). |
| `email.accounts.<name>.smtp_port` | integer | nein | `587` | SMTP-Port (587 = STARTTLS, 465 = SSL). |
| `email.accounts.<name>.username` | string | ja | — | E-Mail-Adresse / Benutzername. |
| `email.accounts.<name>.password` | string | ja | — | Passwort oder App-Passwort. |
| `email.accounts.<name>.ssl` | boolean | nein | `true` | `true` = SSL/TLS; STARTTLS wird automatisch verwendet. |
| `email.accounts.<name>.name` | string | nein | (username) | Anzeigename (z. B. `Max Mustermann`). |

**Beispiel (zwei Konten):**

```yaml
email:
  default: privat
  accounts:
    privat:
      imap_server: imap.gmail.com
      imap_port: 993
      smtp_server: smtp.gmail.com
      smtp_port: 587
      username: ich@gmail.com
      password: app_passwort_hier
      ssl: true
      name: Max Mustermann
    arbeit:
      imap_server: imap.firma.de
      imap_port: 993
      smtp_server: smtp.firma.de
      smtp_port: 587
      username: max@firma.de
      password: firmen_passwort
      ssl: true
```

**Was der Assistent damit kann:**
- Mails lesen via `read_email` Tool (UNSEEN, ALL, nach Absender/Betreff filtern)
- Mails verfassen und senden via `send_email` Tool — inklusive automatisch generiertem Betreff
- Mails regelmäßig prüfen (via `schedule` + `read_email`) und neue Nachrichten zusammenfassen
- Auto-Antworten einrichten (für bestimmte Absender via `schedule`)

**Hinweise:**
- Gmail: App-Passwort verwenden (nicht das Hauptpasswort) — 2FA muss aktiviert sein.
- Outlook/Office365: SMTP-Server `smtp.office365.com`, Port `587`.
- Port 465 (SSL-only): Konfiguration mit `ssl: true` und Port `465` nutzt `SMTP_SSL` statt STARTTLS.
- Zugangsdaten nie per Hand in die Config-Datei schreiben — immer über `save_config` (Assistent kann das für dich erledigen).

---

## 8. Vollstaendiges Beispiel (minimal)

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: llama3.2

server:
  host: 127.0.0.1
  port: 8765

# Raw OpenAI Proxy (optional, deaktiviert wenn nicht gesetzt)
raw_proxy:
  enabled: true
  rate_limit: 100                # req/min (default 100; 0 = deaktiviert)
  keys:                          # Zugang nur ueber Sub-Keys (Details: Abschnitt 10b)
    - name: meine-app
      token: "dein-geheimes-token"

agent_dir: ~/.config/miniassistant/agent
```

---

## 9. Vollstaendiges Beispiel (mit Chat-Clients)

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    num_ctx: 8192
    think: true
    options:
      temperature: 0.7
    model_options:
      "qwen3:14b":
        num_ctx: 32768
      "llama3.1:8b":
        num_ctx: 4096
    models:
      default: deepseek-r1
      aliases:
        fast: llama3.2
        reasoning: deepseek-r1
      fallbacks: [llama3.2]
      subagents: false

server:
  host: 0.0.0.0
  port: 8765
  token: "dein-geheimes-token"
  show_estimated_tokens: false
  rate_limit: 100       # req/min pro IP (default 100; 0 = deaktiviert)
  # trust_forwarded: true   # NUR hinter vertrauenswuerdigem Reverse-Proxy aktivieren
                            # (dann zaehlt Rate-Limit/Brute-Force gegen die echte Client-IP).
                            # Ohne Proxy weglassen — sonst kann jeder Client seine IP faelschen.
  # trusted_proxies:        # Proxy auf ANDEREM Host: nur diese Peer-IPs duerfen
  #   - 10.0.0.1            # X-Forwarded-For/X-Real-IP setzen (trust_forwarded wird dann ignoriert).
  #                         # CIDR geht auch ("10.0.0.0/8"). Bei Proxy auf gleicher
  #                         # Maschine hier "127.0.0.1" eintragen (Peer-IP!) oder
  #                         # stattdessen trust_forwarded: true verwenden.

# Raw OpenAI Proxy (optional)
raw_proxy:
  enabled: true
  rate_limit: 200            # req/min (default 100; 0 = deaktiviert)
  keys:                      # Zugang nur ueber Sub-Keys
    - name: coding-tool
      token: "raw-proxy-key-1"

agent_dir: /opt/miniassistant/agent
workspace: /home/user/projekte

search_engines:
  main:
    url: https://search.example.org
  vpn:
    url: https://search-vpn.example.org
default_search_engine: main

chat_clients:
  matrix:
    enabled: true
    homeserver: https://matrix.example.org
    bot_name: MiniAssistant
    user_id: "@miniassistant:example.org"
    token: "syt_..."
    device_id: miniassistant
    encrypted_rooms: true
  discord:
    enabled: true
    bot_token: "dein-discord-bot-token"

memory:
  max_chars_per_line: 400
  days: 2

chat:
  context_quota: 0.85

email:
  default: privat
  accounts:
    privat:
      imap_server: imap.gmail.com
      imap_port: 993
      smtp_server: smtp.gmail.com
      smtp_port: 587
      username: ich@gmail.com
      password: app_passwort_hier
      ssl: true
      name: Max Mustermann
```

---

## 10. Kurz: Was passiert, wenn etwas fehlt?

- **providers** fehlt komplett: Default-Provider `ollama` mit `http://127.0.0.1:11434`.
- **server.token** fehlt: wird beim ersten `serve` erzeugt und gespeichert.
- **providers.\<name\>.models.default** fehlt: Nutzer muss mit `/model MODELLNAME` waehlen.
- **agent_dir** fehlt: Default-Pfad unter `~/.config/miniassistant/agent`.
- **chat_clients** fehlt: Kein Matrix/Discord/Telegram, nur CLI und Web-UI.
- **email** fehlt: Keine E-Mail-Funktion. Konto hinzufügen mit `save_config` — der Assistent führt dich durch die Einrichtung.
- **raw_proxy** fehlt: Raw Proxy ist deaktiviert (`/raw/v1/` nicht erreichbar).

Alles ist optional; eine leere oder minimale Config ist ausreichend.

---

## 10b. Raw OpenAI Proxy

Der `raw_proxy` Endpunkt (`/raw/v1/`) leitet Requests **direkt** an die konfigurierten Provider weiter (OpenAI, DeepSeek, llama-swap, etc.) **ohne** Agent-Context, Memory oder System-Prompt.

### Konfiguration

```yaml
raw_proxy:
  enabled: true        # Proxy aktivieren (default: false)
  rate_limit: 100      # Requests pro Minute pro IP (default: 100; 0 = deaktiviert)
  keys:                # Sub-Keys ("Anwendungen") — der einzige Zugang zu /raw/v1/
    - name: mc-plugin          # [A-Za-z0-9._-], max 64, eindeutig (steht in Logs/Statistik)
      token: "key-a"           # Pflicht; Eintraege ohne Token werden verworfen
      enabled: true            # false = Key abgelehnt (401), Token bleibt erhalten
      allowed_models:          # Beschraenkung NUR fuer diesen Key (leer = alle Modelle)
        - qwen3-35b-a3b
      rate_limit: 60           # req/min pro Key (0 = aus); useful hinter Reverse-Proxy,
                               # weil dort alle Clients sich die IP-Budget teilen
    - name: coding-tool
      token: "key-b"
```

Auth gibt es **nur** ueber `keys`: jeder Client (Minecraft-Plugin, Coding-Tool, …)
bekommt einen eigenen Key mit Allowlist und Limit. Ohne einen einzigen Key mit
Token liefert `/raw/v1/` 503; fehlender oder falscher Token wird mit identischer
401 beantwortet (nicht unterscheidbar, ob ein Key existiert aber deaktiviert ist).
Felder `token` und `allowed_models` direkt unter `raw_proxy` gibt es nicht mehr —
alte Werte in der Config werden ignoriert und beim naechsten Speichern entfernt.

Die Key-Allowlist (`keys[*].allowed_models`) ist leer oder nicht gesetzt => alle
Modelle erlaubt. Mit Eintraegen gilt:
- `GET /raw/v1/models` gibt nur erlaubte Modelle zurueck
- `POST /raw/v1/chat/completions` gibt 403 fuer nicht erlaubte Modelle
- Matching per Suffix: `qwen3-35b-a3b` trifft `llama-swap/qwen3-35b-a3b`

### Verwaltung (Web-UI)

In **Konfiguration → Sektion „Raw-Proxy (/raw/v1)"** gibt es den Unterbereich
**„Sub-Keys (Anwendungen)"**: Keys anlegen (Token wird serverseitig generiert),
aktivieren/deaktivieren, Allowlist + Rate-Limit bearbeiten und loeschen. Pro Key
zeigt ein eigenes Feld mit Augen-Symbol den Token (Ein-/Ausblenden); der Wert
wird erst bei Klick auf das Auge vom Server geholt (token-pflichtiger
Admin-Endpunkt) und steht nie ungefragt im HTML. Aenderungen an Sub-Keys sind
sofort wirksam (eigener Endpunkt, nicht Teil des Form-Save) — so koennen sie
beim Form-Save nie verlorengehen; Token-Werte im Form-Editor werden maskiert und
beim Speichern anhand des Key-Namens aus dem Original restauriert.

CLI: `miniassistant token --raw-proxy` (Keys anzeigen),
`miniassistant token --raw-proxy --regenerate` (neuen Key anlegen, Token
einmalig sichtbar).

### Nutzungsstatistik

Raw-Aufrufe bleiben komplett im Scope **Raw** (Raw-Karte auf `/nutzung` unveraendert).
Zusaetzlich fuehrt `usage.csv` eine Spalte `key` mit dem Key-Namen; die Seite
zeigt unten die Tabelle **„Raw-Proxy nach Anwendung"** — die Einzelwerte
addieren sich exakt auf den Raw-Gesamtwert.

### Endpunkte

| Methode | Pfad | Beschreibung |
|---------|------|-------------|
| GET | `/raw/v1/models` | Alle Modelle von OpenAI-kompatiblen Providern auflisten |
| POST | `/raw/v1/chat/completions` | Chat-Completion (direkter Proxy) |
| POST | `/raw/v1/completions` | Text-Completion (direkter Proxy) |

### Unterschiede zu `/v1/`

| Feature | `/v1/` (OpenAI-kompatibel) | `/raw/v1/` (Raw Proxy) |
|---------|---------------------------|-----------------------|
| Agent-Context | Ja (SOUL, IDENTITY, Memory) | Nein |
| System-Prompt | Ja | Nein |
| Provider-Auswahl | Automatisch (Default-Provider) | Explizit (`provider/model`) |
| Auth | `server.token` (auto-generated) | `raw_proxy.keys[*].token` (Sub-Keys) |
| Rate Limit | `server.rate_limit` pro IP | `raw_proxy.rate_limit` pro IP + `keys[*].rate_limit` pro Key |

### Beispiel

```bash
# Modelle auflisten
curl http://localhost:8765/raw/v1/models \
  -H "Authorization: Bearer <token-eines-sub-keys>"

# Chat-Completion (Modell muss provider/model Format haben)
curl http://localhost:8765/raw/v1/chat/completions \
  -H "Authorization: Bearer <token-eines-sub-keys>" \
  -H "Content-Type: application/json" \
  -d '{"model": "llama-swap/qwen3.5-122b-a10b", "messages": [{"role": "user", "content": "Hallo"}]}'
```

---

## 11. Web-UI und Zugriff

- **Token:** Chat, API und Konfiguration erfordern ein Token.
- **Favicon/Logo:** Die Web-UI zeigt das MiniAssistant-Logo (`miniassistant.png`) als Favicon und im Header.
- **Chat:** Nachrichten sind durch Trennlinien getrennt. Thinking wird als aufklappbarer Spoiler angezeigt.
- **Auth:** Freischaltung fuer Matrix/Discord/Telegram erfolgt direkt im jeweiligen Chat-Client oder per `/auth <platform> <CODE>` in der Web-UI. Es gibt keine separate Auth-Seite mehr.

---

## 12. Schlankheit

| Konfiguration | Wirkung | Default |
|---------------|---------|---------|
| `max_chars_per_file` | Max. Zeichen pro Agent-Datei im System-Prompt | 500 |
| `memory.days` | Tage Memory im Prompt | 2 |
| `memory.max_chars_per_line` | Max. Zeichen pro Memory-Zeile | 300 |
| `prefs_max_chars` (Merkdateien) | Max. Zeichen gesamt im Prompt | 2500 |
| `prefs_max_chars_per_file` | Max. Zeichen pro Pref-Datei | 1000 |

---

## 13. Zweite Instanz (gleiche Maschine, anderes Config-Verzeichnis)

Du kannst mehrere MiniAssistant-Instanzen auf derselben Maschine betreiben, jede mit eigenem Config-Verzeichnis und eigenem Port. **Dasselbe venv** reicht.

### Schritte

1. **Config-Verzeichnis anlegen** (z. B. für Instanz 2):
   ```bash
   sudo mkdir -p /etc/miniassistant-instance2
   sudo chown DEIN_USER:DEIN_GROUP /etc/miniassistant-instance2
   ```
   Oder im Home: `mkdir -p ~/.config/miniassistant2`

2. **Config-Datei** in diesem Verzeichnis: `config.yaml` (nicht `miniassistant.yaml`). Port **muss** sich von Instanz 1 unterscheiden, z. B.:
   ```yaml
   server:
     port: 8766
   # Rest wie gewohnt (providers, agent_dir, …)
   ```
   Erste Instanz nutzt z. B. Port 8765, zweite 8766.

3. **Starten mit Umgebungsvariable:**
   ```bash
   export MINIASSISTANT_CONFIG_DIR=/etc/miniassistant-instance2
   miniassistant serve
   ```
   Oder in einer Zeile: `MINIASSISTANT_CONFIG_DIR=/etc/miniassistant-instance2 miniassistant serve`

4. **Gleiches venv:** Ein Aufruf aus demselben venv mit gesetztem `MINIASSISTANT_CONFIG_DIR` lädt Config, Agent, Auth und Debug-Logs aus dem angegebenen Verzeichnis. Es gibt keine Konflikte mit der anderen Instanz (anderer Port, andere Dateien).

### systemd (Beispiel zweite Instanz)

Unit-Datei z. B. `/etc/systemd/system/miniassistant-instance2.service`:

```ini
[Unit]
Description=MiniAssistant instance 2
After=network.target

[Service]
Type=simple
User=DEIN_USER
Group=DEIN_GROUP
Environment="MINIASSISTANT_CONFIG_DIR=/etc/miniassistant-instance2"
WorkingDirectory=/pfad/zu/miniassistant
ExecStart=/pfad/zu/miniassistant/venv/bin/miniassistant serve
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
```

- `WorkingDirectory`: Projekt-Root (dort, wo das venv liegt).
- `ExecStart`: absoluter Pfad zur `miniassistant`-Executable im **gleichen** venv wie Instanz 1 (z. B. `/opt/miniassistant/venv/bin/miniassistant serve`).
- Port steht in der Config unter `MINIASSISTANT_CONFIG_DIR` (`server.port`, z. B. 8766).

Aktivieren und starten:
```bash
sudo systemctl daemon-reload
sudo systemctl enable miniassistant-instance2
sudo systemctl start miniassistant-instance2
```

### Klassisches init.d (SysV)

Script z. B. `/etc/init.d/miniassistant-instance2` (ausführbar, `chmod +x`): Umgebung setzen, dann dasselbe venv aufrufen, z. B.:

```bash
#!/bin/bash
export MINIASSISTANT_CONFIG_DIR=/etc/miniassistant-instance2
/pfad/zu/venv/bin/miniassistant serve
```

Für Dienste mit Start/Stop nutzt du üblicherweise einen Wrapper (z. B. `start-stop-daemon` oder ein kleines Script, das die PID speichert und beim Stop killt). Oder du betreibst beide Instanzen per systemd (empfohlen).

### launchd (macOS, Beispiel zweite Instanz)

Kopie der Vorlage `launchd/com.miniassistant.plist` mit **eigenem Label** — Label und Dateiname muessen uebereinstimmen, sonst laedt launchd den Job nicht. Datei etwa `~/Library/LaunchAgents/com.miniassistant.instance2.plist`:

```xml
<key>Label</key>
<string>com.miniassistant.instance2</string>
<key>ProgramArguments</key>
<array>
    <string>/pfad/zu/miniassistant/venv/bin/miniassistant</string>
    <string>serve</string>
</array>
<key>WorkingDirectory</key>
<string>/pfad/zu/miniassistant</string>
<key>EnvironmentVariables</key>
<dict>
    <key>MINIASSISTANT_CONFIG_DIR</key>
    <string>/Users/DEIN_USER/.config/miniassistant2</string>
    <key>PATH</key>
    <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
</dict>
<key>RunAtLoad</key>
<true/>
```

Absolute Pfade sind Pflicht — launchd startet mit minimalem `PATH`. Laden und steuern:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.miniassistant.instance2.plist
launchctl print     gui/$(id -u)/com.miniassistant.instance2    # Status
launchctl kickstart -k gui/$(id -u)/com.miniassistant.instance2 # Neustart
launchctl bootout   gui/$(id -u)/com.miniassistant.instance2    # Stoppen
```

Nach jeder Aenderung am plist: erst `bootout`, dann wieder `bootstrap` — launchd liest die Datei nicht von selbst neu.

**Restart-Button der Web-UI:** `/api/restart` sucht auf macOS die Labels `com.miniassistant`, `local.miniassistant`, `miniassistant` — zuerst unter `/Library/LaunchDaemons/`, dann `~/Library/LaunchAgents/` und `/Library/LaunchAgents/`. Eine Instanz mit abweichendem Label (wie `com.miniassistant.instance2`) wird nicht gefunden; dort faellt der Button auf SIGTERM zurueck, was nur mit `KeepAlive` im plist einen Neustart ergibt.

---

## 14. Ollama Online (Cloud-Provider mit API-Key)

Neben lokalen Ollama-Instanzen kannst du auch **Cloud-basierte Ollama-Endpunkte** nutzen (z. B. Ollama Online, oder eigene GPU-Server mit Auth). Dafür gibt es das Feld `api_key` im Provider.

**Wichtig:** `api_key` ist **nur für Remote-/Online-Provider** gedacht. Lokale Ollama-Instanzen brauchen keinen API-Key — lass das Feld einfach weg.

```yaml
providers:
  ollama:                          # Lokal – KEIN api_key
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
  ollama-online:                   # Cloud – MIT api_key
    type: ollama
    base_url: https://api.ollama.com
    api_key: dein-geheimer-api-key
    num_ctx: 32768
    models:
      default: llama3.3:70b
      aliases:
        big: llama3.3:70b
```

Der `api_key` wird als `Authorization: Bearer <key>` Header bei allen API-Calls mitgeschickt. In der Web-UI wird er maskiert angezeigt (erste 4 Zeichen + `****`).

### CLI-Verwaltung

```bash
miniassistant providers list              # Alle Provider anzeigen
miniassistant providers add ollama-online  # Neuen Provider hinzufügen (interaktiv)
miniassistant providers edit ollama-online # Provider bearbeiten
miniassistant providers delete ollama-online
miniassistant providers models ollama-online --online  # Verfügbare Modelle abrufen
```

---

## 15. Claude Code als Subagent

Du kannst **Claude Code** (Anthropic CLI) als Subagent-Provider nutzen. Claude Code hat eigene Tools (Dateizugriff, Shell, etc.) und wird über die `claude` CLI angesprochen — kein Ollama nötig.

### Voraussetzungen

1. Claude Code installieren: `npm install -g @anthropic-ai/claude-code`
2. Authentifizieren: `claude login` (OAuth) oder `ANTHROPIC_API_KEY` als Umgebungsvariable setzen

### Konfiguration

```yaml
providers:
  ollama:                          # Lokaler Provider (Standard)
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
      subagents: true
  claude:                          # Claude Code als Subagent
    type: claude-code              # ← Spezieller Typ!
    models:
      aliases:
        claude: claude-sonnet-4-20250514
```

### Nutzung

Der Hauptagent kann Claude über `invoke_model(model='claude/claude', message='...')` aufrufen. Claude Code:
- Handhabt **eigene Authentifizierung** (`claude login`)
- Hat **eigene Tools** (Shell, Dateisystem, Web) — braucht keine von uns
- Wird im **nicht-interaktiven Modus** aufgerufen (`claude --print`)
- Bekommt den `subagent.md` System-Prompt
- Ist auf **max. 3 Agentic-Turns** begrenzt
- Timeout: 5 Minuten pro Aufruf

### Vorteile

- **Kein extra Context** im Hauptagent (Persönlichkeit wird nur beim Aufruf injiziert)
- Claude Code managed seine eigene Auth — wir speichern **keinen API-Key**
- Lokales Modell (z.B. qwen3) bleibt Hauptagent, Claude wird nur bei Bedarf gerufen

---

## 15b. Anthropic Messages API (type: anthropic)

Alternativ zur Claude Code CLI kannst du die **Anthropic Messages API** direkt nutzen. Das ist schneller (kein CLI-Overhead) und unterstützt **Extended Thinking**.

### Voraussetzungen

- Anthropic API Key (https://console.anthropic.com/settings/keys)

### Konfiguration

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
      subagents: true
  anthropic:
    type: anthropic
    api_key: sk-ant-api03-DEIN-KEY-HIER
    think: true                    # Extended Thinking aktivieren
    models:
      default: claude-sonnet-4-20250514
      aliases:
        sonnet: claude-sonnet-4-20250514
        opus: claude-opus-4-20250514
        haiku: claude-haiku-35-20241022
```

### Verfügbare Modelle

```bash
miniassistant providers models anthropic --online
```

Listet alle verfügbaren Modelle über `GET /v1/models` auf.

### Extended Thinking

Wenn `think: true` im Provider oder `model_options` gesetzt ist, wird **Extended Thinking** aktiviert:
- Anthropic nennt das "extended thinking" (nicht "reasoning" wie bei Ollama)
- Budget: 10.000 Tokens für den Thinking-Prozess (konfigurierbar)
- Die Thinking-Ausgabe wird im Agent-Log protokolliert
- Kompatibel mit `claude-sonnet-4-20250514` und `claude-opus-4-20250514`

### Unterschied zu Claude Code (type: claude-code)

| Feature | `type: claude-code` | `type: anthropic` |
|---------|--------------------|--------------------|
| Auth | `claude login` (OAuth) | `api_key` in Config |
| Verbindung | CLI subprocess | HTTP API |
| Eigene Tools | Ja (Shell, Dateien) | Nein (nur Text) |
| Extended Thinking | Nein | Ja |
| Modelle abrufen | Statische Liste | Live via API |
| Geschwindigkeit | Langsamer (CLI-Start) | Schneller (direkt) |
| Kosten | Claude Code Abo | Pay-per-Token |

### API-Details

- **Base URL:** `https://api.anthropic.com` (konfigurierbar via `base_url`)
- **Auth:** `x-api-key` Header (nicht Bearer!)
- **API-Version:** `2023-06-01`
- **Streaming:** Unterstützt (SSE)
- **Maskierung:** `api_key` wird in der WebUI maskiert (erste 4 Zeichen + `****`)

---

## 15c. Google Gemini API (type: google)

Du kannst die **Google Gemini API** als Provider nutzen. Gemini-Modelle sind nativ multimodal (Vision + Text + Image Generation) und unterstützen Function Calling.

### Voraussetzungen

- Google API Key (https://aistudio.google.com/apikey)

### Konfiguration

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
      subagents: true
  google:
    type: google
    api_key: AIzaSy...DEIN-KEY-HIER
    think: true                    # Thinking aktivieren (nur Gemini 2.5+)
    models:
      default: gemini-2.5-flash
      aliases:
        flash: gemini-2.0-flash
        pro: gemini-2.5-pro
```

### Verfügbare Modelle

```bash
miniassistant providers models google --online
```

Listet alle verfügbaren Modelle über `GET /v1beta/models` auf.

### Thinking (Gemini 2.5+)

Wenn `think: true` im Provider oder `model_options` gesetzt ist, wird **Thinking** aktiviert:
- Nur bei Gemini 2.5 Pro und Gemini 2.5 Flash unterstützt
- Budget: 10.000 Tokens für den Thinking-Prozess
- Die Thinking-Ausgabe wird im Agent-Log protokolliert

### Vision (nativ)

Gemini-Modelle sind **nativ multimodal** — kein separates Vision-Modell nötig. Bilder werden direkt als `inlineData` (base64) in der Anfrage mitgeschickt. Wenn `vision.model` auf ein Google-Modell zeigt (z.B. `google/gemini-2.0-flash`), wird es automatisch für Bildanalyse genutzt.

### Image Generation

Gemini 2.0 Flash und Imagen unterstützen Bildgenerierung direkt über die API (`responseModalities: ["TEXT", "IMAGE"]`). Generierte Bilder werden als base64 zurückgegeben.

### Function Calling (Tools)

Google Gemini unterstützt **Function Calling** — alle MiniAssistant-Tools (exec, web_search, schedule, etc.) funktionieren. Das Tool-Schema wird automatisch ins Google-Format (`functionDeclarations`) konvertiert.

### Unterschied zu anderen Providern

| Feature | `type: google` | `type: anthropic` | `type: ollama` |
|---------|---------------|--------------------|--------------------|
| Auth | `api_key` (AIza...) | `api_key` (sk-ant...) | Optional (Bearer) |
| Vision | Nativ (alle Modelle) | Nein | Modell-abhängig |
| Image Gen | Ja (Gemini 2.0 Flash) | Nein | Modell-abhängig |
| Thinking | Gemini 2.5+ | Claude Sonnet/Opus | Modell-abhängig |
| Tools | Ja (functionDeclarations) | Nein (nur Text) | Modell-abhängig |
| Streaming | Ja (SSE) | Ja (SSE) | Ja (NDJSON) |
| Kosten | Pay-per-Token (Free Tier verfügbar) | Pay-per-Token | Lokal kostenlos |

### API-Details

- **Base URL:** `https://generativelanguage.googleapis.com` (konfigurierbar via `base_url`)
- **Auth:** `x-goog-api-key` Header
- **API-Version:** `v1beta`
- **Streaming:** Unterstützt (SSE via `streamGenerateContent?alt=sse`)
- **Maskierung:** `api_key` wird in der WebUI maskiert (erste 4 Zeichen + `****`)
- **Free Tier:** Gemini 2.0 Flash bietet ein kostenloses Kontingent (15 RPM, 1M TPM)

### CLI-Verwaltung

```bash
miniassistant providers add google           # Neuen Google-Provider hinzufügen (interaktiv)
miniassistant providers models google --online  # Verfügbare Modelle abrufen
miniassistant providers edit google           # Provider bearbeiten
miniassistant providers delete google
```

---

## 15d. OpenAI API (type: openai)

Du kannst die **OpenAI API** als Provider nutzen. GPT-4o-Modelle unterstützen Vision, Function Calling und Reasoning (o-Serie). DALL-E kann Bilder generieren.

**Auch kompatibel** mit OpenAI-kompatiblen APIs wie **Together AI**, **Groq**, **Perplexity**, **OpenRouter**, **vLLM**, etc. – einfach `base_url` anpassen.

### Voraussetzungen

- OpenAI API Key (https://platform.openai.com/api-keys)

### Konfiguration

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
      subagents: true
  openai:
    type: openai
    api_key: sk-...DEIN-KEY-HIER
    think: true                    # Reasoning aktivieren (nur o1/o3/o4-mini)
    num_ctx: 128000
    models:
      default: gpt-4o
      aliases:
        mini: gpt-4o-mini
        o4: o4-mini
```

### Verfügbare Modelle

```bash
miniassistant providers models openai --online
```

Listet alle verfügbaren Modelle über `GET /v1/models` auf.

### Reasoning (o-Serie)

Wenn `think: true` im Provider oder `model_options` gesetzt ist, wird **Reasoning** aktiviert:
- Nur bei o1, o3, o4-mini unterstützt
- `think` als String (`low`/`medium`/`high`, offene Modelle wie Qwen auch `off`/`xhigh`) sendet `reasoning_effort` explizit. Bei `think: true` wird **kein** `reasoning_effort` gesendet – das Backend entscheidet den Default.
- Thinking früherer Runden wird als `reasoning_content` in den Verlauf zurückgeschrieben (Reasoning-Modelle erwarten das, sonst imitieren sie Thinking als Antworttext)
- Die Reasoning-Ausgabe wird im Agent-Log protokolliert (als `reasoning_content`)

### Vision

GPT-4o-Modelle sind **multimodal** — sie unterstützen Vision. Bilder werden als `data:image/png;base64,...` URLs in der Anfrage mitgeschickt. Wenn `vision.model` auf ein OpenAI-Modell zeigt (z.B. `openai/gpt-4o`), wird es automatisch für Bildanalyse genutzt.

### Image Generation (DALL-E)

DALL-E 3 kann Bilder generieren über `POST /v1/images/generations`. Generierte Bilder werden als base64 zurückgegeben.

### Function Calling (Tools)

OpenAI unterstützt **Function Calling** — alle MiniAssistant-Tools (exec, web_search, schedule, etc.) funktionieren. Das Tool-Schema ist direkt kompatibel (identisches Format wie Ollama).

### OpenAI-kompatible APIs

Viele Cloud-Provider nutzen das OpenAI-Format. Einfach `base_url` anpassen:

```yaml
providers:
  groq:
    type: openai
    base_url: https://api.groq.com/openai
    api_key: gsk_...
    models:
      default: llama-3.3-70b-versatile
  together:
    type: openai
    base_url: https://api.together.xyz
    api_key: ...
    models:
      default: meta-llama/Llama-3.3-70B-Instruct-Turbo
```

### vLLM / lokale OpenAI-kompatible APIs

Für lokale Setups mit **vLLM**, **llama.cpp**, **llama-swap** u.ä. empfiehlt sich `type: openai-compat` statt `type: openai` — damit wird die Modell-Verfügbarkeitsprüfung übersprungen.

#### `no_api_tools` — Tool-Calling ohne API-Tools-Mechanismus

Manche Modelle (z. B. Qwen3, Nemotron) geben Tool-Calls im XML-Format aus (`<function=name>...</function>`), nicht im JSON-Format das vLLMs `--tool-call-parser hermes` erwartet. Der hermes-Parser schlägt beim Streaming fehl (`JSONDecodeError`) und verwirft die Tool-Calls.

Mit `no_api_tools: true` schickt MiniAssistant **kein `tools`-Array** an die API. Das Modell erfährt die verfügbaren Tools über den System-Prompt und gibt sie als XML im Content aus — MiniAssistant parst das clientseitig. Tool-Calling funktioniert damit zuverlässig in allen Pfaden (Streaming, Matrix, Go-Client etc.).

```yaml
providers:
  vllm:
    type: openai-compat
    base_url: http://10.0.0.175:8080
    no_api_tools: true        # kein tools-Array an API — XML-Parsing clientseitig
    think: true
    num_ctx: 256000
    models:
      default: qwen3-32b
      list:
        - qwen3-32b
        - nemotron-super
        - qwen3.5-fast
```

> **Hinweis:** `--enable-auto-tool-choice --tool-call-parser hermes` kann aus der vLLM-/llama-swap-Config entfernt werden wenn `no_api_tools: true` gesetzt ist — die Flags werden nicht mehr ausgelöst.

### Unterschied zu anderen Providern

| Feature | `type: openai` | `type: google` | `type: anthropic` | `type: ollama` |
|---------|---------------|---------------|--------------------|--------------------|
| Auth | `api_key` (sk-...) | `api_key` (AIza...) | `api_key` (sk-ant...) | Optional (Bearer) |
| Vision | GPT-4o, o-Serie | Nativ (alle) | Nein | Modell-abhängig |
| Image Gen | DALL-E 3 | Gemini 2.0 Flash | Nein | Modell-abhängig |
| Reasoning | o1/o3/o4-mini | Gemini 2.5+ | Claude Sonnet/Opus | Modell-abhängig |
| Tools | Ja (functions) | Ja (functionDeclarations) | Nein (nur Text) | Modell-abhängig |
| Streaming | Ja (SSE) | Ja (SSE) | Ja (SSE) | Ja (NDJSON) |
| Kompatible APIs | Groq, Together, OpenRouter, vLLM, ... | — | — | — |

### API-Details

- **Base URL:** `https://api.openai.com` (konfigurierbar via `base_url`)
- **Auth:** `Authorization: Bearer <api_key>` Header
- **Chat:** `POST /v1/chat/completions`
- **Models:** `GET /v1/models`
- **Image Gen:** `POST /v1/images/generations`
- **Streaming:** SSE mit `stream: true`
- **Maskierung:** `api_key` wird in der WebUI maskiert (erste 4 Zeichen + `****`)

### CLI-Verwaltung

```bash
miniassistant providers add openai           # Neuen OpenAI-Provider hinzufügen (interaktiv)
miniassistant providers models openai --online  # Verfügbare Modelle abrufen
miniassistant providers edit openai           # Provider bearbeiten
miniassistant providers delete openai
```

---

## 15e. DeepSeek API (type: deepseek)

Du kannst die **DeepSeek API** als Provider nutzen. DeepSeek-V3 unterstützt Function Calling, DeepSeek-R1 bietet natives Reasoning (Thinking). Die API ist **OpenAI-kompatibel** – intern wird der `openai_client` verwendet.

### Voraussetzungen

- DeepSeek API Key (https://platform.deepseek.com/api_keys)

### Konfiguration

```yaml
providers:
  ollama:
    type: ollama
    base_url: http://127.0.0.1:11434
    models:
      default: qwen3:14b
      subagents: true
  deepseek:
    type: deepseek
    api_key: sk-...DEIN-KEY-HIER
    think: true                    # Reasoning aktivieren (nur DeepSeek-R1)
    num_ctx: 65536
    models:
      default: deepseek-chat
      aliases:
        r1: deepseek-reasoner
```

### Verfügbare Modelle

```bash
miniassistant providers models deepseek --online
```

Aktuelle Modelle:
- **deepseek-chat** – DeepSeek-V3 (Chat, Function Calling, 64k Context)
- **deepseek-reasoner** – DeepSeek-R1 (Reasoning/Thinking, 64k Context)

### Thinking (DeepSeek-R1)

Wenn `think: true` gesetzt ist und das Modell `deepseek-reasoner` genutzt wird:
- R1 liefert `reasoning_content` in der Antwort
- Die Thinking-Ausgabe wird im Agent-Log protokolliert
- Bei `deepseek-chat` (V3) hat `think` keinen Effekt

### Function Calling (Tools)

DeepSeek-V3 (`deepseek-chat`) unterstützt **Function Calling** – alle MiniAssistant-Tools (exec, web_search, schedule, etc.) funktionieren. DeepSeek-R1 (`deepseek-reasoner`) unterstützt **keine** Tools.

### Einschränkungen

- **Kein Vision** – DeepSeek-Modelle unterstützen keine Bildanalyse über die API
- **Keine Image Generation** – Keine Bildgenerierung verfügbar
- **Context:** 64k Tokens (V3 und R1)

### API-Details

- **Base URL:** `https://api.deepseek.com` (konfigurierbar via `base_url`)
- **Auth:** `Authorization: Bearer <api_key>` Header (OpenAI-kompatibel)
- **Chat:** `POST /v1/chat/completions`
- **Models:** `GET /v1/models`
- **Streaming:** SSE mit `stream: true`
- **Protokoll:** OpenAI-kompatibel (nutzt intern `openai_client.py`)
- **Preis:** Pay-per-Token, sehr günstig im Vergleich zu OpenAI/Anthropic

### CLI-Verwaltung

```bash
miniassistant providers add deepseek           # Neuen DeepSeek-Provider hinzufügen (interaktiv)
miniassistant providers models deepseek --online  # Verfügbare Modelle abrufen
miniassistant providers edit deepseek           # Provider bearbeiten
miniassistant providers delete deepseek
```

---

## 15f. OpenCode als Coding-Connector

MiniAssistant ist der **Orchestrator**; echte Coding-Aufgaben (Features implementieren, refactoren, Tests schreiben, Code-Review) werden an **[OpenCode](https://opencode.ai)** delegiert — einen spezialisierten Coding-Agenten mit eigenem Repo-Kontext, eigenen Modellen und eigener Auth.

**Kein Provider im Sinne von `invoke_model`.** OpenCode wird über eigene Tools (`code_task*`) angesprochen, nicht als Subagent-Modell. Der Orchestrator delegiert, wartet nicht, und fragt bei Bedarf zurück.

### Voraussetzungen

1. OpenCode installieren (liegt üblicherweise unter `~/.opencode/bin/opencode`)
2. In OpenCode Provider + Modelle konfigurieren: `~/.config/opencode/config.json` und `opencode auth login`.
   **MiniAssistant speichert keinen Model-Key** — Auth gehört komplett OpenCode.

> **Läuft OpenCode „hier"?** Ja: der `opencode`-Prozess läuft lokal auf **derselben Maschine** wie MiniAssistant (Aufruf via Subprocess `opencode run`). Die **Modell-Inferenz** kann lokal (z. B. llama-swap) oder remote (z. B. ollama-cloud) sein — je nach OpenCode-Provider. MiniAssistant startet nur den lokalen Prozess.

### Konfiguration

```yaml
opencode:
  enabled: true
  default_repo: /root/miniassistant   # Repo, wenn der Task keins nennt
  max_concurrent: 3                    # gleichzeitig laufende Jobs (Kosten/Last-Deckel)
  max_runtime: 1200                    # Sekunden pro Job, danach Kill (timeout)
  presets:                             # benannte Model-/Agent-Bündel
    coder:
      model: ollama/qwen3-coder-next-80b
    reviewer:
      model: ollama-cloud/deepseek-v4-pro
```

Alle Keys optional außer `enabled`. Ist `enabled` nicht gesetzt/false, erscheinen die `code_task*`-Tools **gar nicht** im Schema.

- `default_repo` — absoluter Pfad zum git-Repo; der Orchestrator kann pro Task ein anderes `repo` übergeben.
- `presets.<name>.model` — Format `provider/model` (aus `opencode models`). `<name>.agent` optional (OpenCode-Agent), `<name>.max_runtime` überschreibt global.
- `jobs_dir` — wo Job-Registry + Logs liegen (Default `~/.miniassistant/opencode_jobs`).
- `attach_url` — leer = lokaler Subprocess. Gesetzt (z. B. `http://host:4096`) = **Remote-Modus** (s. u.).

### Remote OpenCode (andere Maschine)

Der Connector kann OpenCode auch auf einem **anderen Host** ansprechen:

1. Auf dem Remote-Host: `opencode serve --hostname 0.0.0.0 --port 4096` (dort liegen Repos + Auth + Modelle).
2. In MiniAssistant: `opencode.attach_url: http://REMOTE:4096`.

Der Connector ruft dann `opencode run --attach <url> --dir <repo>` — `repo`/`--dir` ist der Pfad **auf dem Remote**. Sessions/Kontext liegen auf dem Remote-Server; Job-Status/Follow-up funktionieren normal über die Registry. **Nicht** im Remote-Modus: lokale git-worktree-Isolation und `git diff --stat` (das ist Sache des Remote-Hosts).

### Agents / Skills

OpenCode hat ein eigenes **Agent-System** (`opencode agent create` / `opencode agent list`, Definitionen in OpenCodes Config bzw. `AGENTS.md`). Ein Agent bündelt Instruktionen + erlaubte Tools = de facto eine „Skill". Der Orchestrator wählt pro Task einen Agent über den `agent`-Parameter (oder ein `preset` mit `agent:`). Die Skills/Agents selbst werden **in OpenCode** gepflegt, nicht in MiniAssistant — MiniAssistant nennt nur den Namen.

### Tools (für den Orchestrator)

| Tool | Zweck |
|------|-------|
| `code_task(prompt, repo?, model?, preset?)` | Task starten → gibt sofort `job_id` zurück (läuft im Hintergrund, in eigenem git-worktree) |
| `code_task_status(job_id)` | Status (`running`/`done`/`failed`/`timeout`/`crashed`) + `git diff --stat` + Ergebnis-Text + `session_id` |
| `code_task_followup(job_id, prompt)` | Nachfrage in **derselben** OpenCode-Session (Kontext bleibt) → neuer `job_id` |
| `code_task_list()` | Alle Jobs auflisten |
| `code_task_cancel(job_id)` | Laufenden Job killen |

### Ablauf

1. Orchestrator ruft `code_task(...)` → Job startet detached in einem **git-worktree** (Prod-Baum bleibt unberührt), `job_id` kommt sofort zurück.
2. Orchestrator **wartet nicht**, sondern pollt `code_task_status`.
3. OpenCode kann während des Laufs **nicht** zurückfragen. Enthält das Ergebnis eine Frage/Unsicherheit, entscheidet der Orchestrator selbst **oder fragt den User** (Matrix/Discord).
4. Antwort → `code_task_followup(job_id, antwort)` → **gleiche Session**, OpenCode macht mit vollem Kontext weiter.

### Sessions & mehrtägige Projekte

- **Ein `code_task` = eine neue Session** (frischer Gesprächs-Kontext). `code_task_followup` **setzt dieselbe Session fort**.
- OpenCode-Sessions liegen **dauerhaft** in `opencode.db` → eine `session_id` von Tag 1 ist an Tag 3 noch fortsetzbar.
- **Zusammenhängende Arbeit über Tage → immer `code_task_followup` auf dieselbe `job_id`** (nicht jedes Mal ein neues `code_task`). Sonst verliert OpenCode den *Reasoning*-Kontext (getroffene Entscheidungen, Zwischenstände).
- **Unabhängige Tasks → jeweils neues `code_task`** (getrennte Sessions, damit sich Kontexte nicht vermischen).
- Wichtig: OpenCode liest bei **jedem** Lauf den **aktuellen Code von der Platte**. Ein frischer Task verliert also nur das *Gespräch*, nicht den Code-Stand — für bereits committete Arbeit ist eine neue Session unkritisch.

### Sicherheit / Isolation

- Jeder Job läuft in einem eigenen **git-worktree** (`--detach` von HEAD) → parallele Edits kollidieren nicht, Prod-Baum bleibt sauber.
- **Restart-fest:** Der Bot hält kein Prozess-Handle über Neustarts. Jobs schreiben ihren Exit-Code in eine Sentinel-Datei; Status wird aus Sentinel + PID-Liveness (Prozessgruppe) rekonstruiert.
- **Deckel:** `max_concurrent` (Last/Kosten), `max_runtime` (Kill bei Überlauf). Bei `timeout`/`crash`/`failed`: neuen `code_task` mit korrigiertem Prompt starten (kein Auto-Retry).

### Vorteile ggü. `exec` im Hauptagent

- Spezialisierter Coding-Kontext (OpenCode baut eine Repo-Map, kennt die Struktur) statt blinder File-Ops.
- Eigenes Coding-Modell (z. B. qwen-coder) statt Generalist-Orchestrator.
- Der Orchestrator bleibt **schlank** — Diffs/Code fressen nicht sein Kontext-Fenster.

---

## 15g. MCP-Server (externe Tools)

MiniAssistant kann sich zu beliebigen **MCP-Servern** (Model Context Protocol) verbinden und deren Tools als eigene verwenden. Jeder Server wird in der Konfiguration definiert:

```yaml
mcp_servers:
  pdfcraft:
    command: "pdfcraft-cli"
    args: ["mcp", "--root", "/home/user/dokumente"]
    enabled: true
    expose_to_agent: true
    timeout: 60
  remote_tool:
    url: "https://mcp.example.com/api"
    enabled: true
    expose_to_agent: true
    timeout: 30
```

**Konfigurationsoptionen pro Server:**

| Option | Beschreibung | Default |
|--------|-------------|---------|
| `command` | Executable/Script (lokal) oder leer für remote | — |
| `args` | Argumente als Liste (lokal) | `[]` |
| `url` | Remote-URL (Streamable HTTP) oder leer für lokal | — |
| `bearer_token` | Bearer-Token für Auth (wird als `Authorization: Bearer …` gesendet) | — |
| `headers` | Beliebige HTTP-Header als Dict (nur Raw-YAML, z. B. API-Keys) | `{}` |
| `enabled` | Server aktivieren/deaktivieren | `true` |
| `expose_to_agent` | Dem Assistenten als Tools anzeigen (mit Context) | `true` |
| `expose_to_groups` | Server in Group-Räumen (Multi-User) zulassen | `false` |
| `timeout` | Timeout pro Tool-Aufruf in Sekunden | `60` |

**Lokaler Server (stdio):** `command` + `args` setzen, `url` leer lassen.
**Remote-Server (Streamable HTTP):** `url` setzen, `command` leer lassen. Auth optional über `bearer_token` oder `headers`.

**Beispiel: Home Assistant MCP-Server**

Der `mcp_server`-Integration in Home Assistant (Settings → System → AI → Model Context Protocol) ist nicht unauthenticated – sie verlangt einen Login. Für MiniAssistant einen Long-Lived Access Token erzeugen (Profil → Sicherheit → Langlebige Access Tokens) und die Individual-URL für "Gerätesteuerung" verwenden:

```yaml
mcp_servers:
  homeassistant:
    url: "http://homeassistant.local:8123/api/mcp/assist"
    bearer_token: "eyJhbGciOi…"
    enabled: true
    expose_to_agent: true
```


**"Mit Context" vs. "Raw" (expose_to_agent):**

- `expose_to_agent: true` (**mit Context**): Der Assistent sieht die Tools, kann sie eigenständig aufrufen und die Ergebnisse interpretieren. Tool-Namen im Assistenten: `mcp_<server>_<tool>`.
- `expose_to_agent: false` (**raw**): Tools sind nicht für den Assistenten sichtbar. Für zukünftige interne Nutzung gedacht.

**Beispiel: PdfCraft als PDF-Backend**

```yaml
mcp_servers:
  pdfcraft:
    command: "pdfcraft-cli"
    args: ["mcp", "--root", "/home/user/dokumente"]
    enabled: true
    expose_to_agent: true
    timeout: 60
```

Nach der Konfiguration kann der Assistent PDF-Operationen wie Text-Extraktion, Seiten-Manipulation, Kommentare und mehr durchführen — ganz ohne dass der Nutzer manuell Eingriffe vornimmt.

**Hinweise:**

- MCP-Server werden bei Bedarf automatisch verbunden (beim ersten Tool-Aufruf oder Tool-Discovery).
- Verbindungen werden pro Aufruf aufgebaut und danach sauber geschlossen (lokale Server-Prozesse starten dabei neu).
- Server-Namen dürfen **keine Unterstriche** enthalten (Tool-Namen werden als `mcp_<server>_<tool>` gebaut und zurückgeparst).
- Jeder Server erhält einen eindeutigen Namen, der im Tool-Namen vorkommt (`mcp_pdfcraft_text_extract`).
- Die Tool-Schemas der MCP-Server werden **immer** mitgeschickt – auch bei `lazy_tools: true` bzw. `schedule_lazy_tools: true`. Grammar-constrained Server (llama.cpp, vLLM) können beim Tool-Call nur Namen ausgeben, die im Request standen; ein nur im Prompt genanntes MCP-Tool ist dort technisch nicht aufrufbar und das Modell weicht dann auf `invoke_model` aus.
- Group-Mode (Multi-User) ist **zweifach gesperrt**: erst `expose_to_groups: true` pro Server (Owner-Gate, Default `false`), dann muss der Raum das Tool in `tools_allow` nennen (`mcp_homeassistant` für einen Server oder der volle Tool-Name). Fehlt eines von beiden, sieht der Raum weder die Schemas noch führt `_run_tool` den Call aus.

---

## 16. Globale Fallback-Modelle

Wenn das primäre Modell fehlschlägt (Timeout, HTTP-Fehler), werden Fallback-Modelle nacheinander versucht.

```yaml
fallbacks:
  - chipspc/llama-chips
  - qwen3:14b
```

Fallbacks gelten **nur für den Hauptagent** — Subagent-Aufrufe haben ihre eigene Fehlerbehandlung. Zusätzlich kann jeder Provider eigene Fallbacks unter `providers.<name>.models.fallbacks` haben. Die werden vor den globalen Fallbacks versucht.

---

## 17. Subagents (Worker-Modelle)

Subagents erlauben dem Hauptagent, Aufgaben an andere Modelle zu delegieren.

```yaml
subagents:
  - chipspc/llama-chips
  - qwen3-coder
```

### Fähigkeiten der Subagents

Subagents haben **eingeschränkte Tools**:
- ✅ `exec` — Shell-Befehle ausführen (mit Sicherheitsregeln)
- ✅ `web_search` — Websuche
- ✅ `check_url` — URLs prüfen
- ❌ `save_config` — Konfiguration ändern (nur Hauptagent)
- ❌ `schedule` — Jobs planen (nur Hauptagent)
- ❌ `invoke_model` — Weitere Subagents aufrufen (keine Kaskade)

### Sicherheit

Subagents haben eigene Sicherheitsregeln (aus `basic_rules/subagent.md`):
- Kein `rm -rf` — immer Trash verwenden
- Keine System-Pakete installieren ohne explizite Anweisung
- Keine Services starten/stoppen
- Max. 3 Tool-Runden pro Aufruf

### Kontext

Die Subagent-Persönlichkeit wird **nur beim Aufruf** injiziert und verbraucht **keinen Kontext** im Hauptagent. Das bedeutet: mehr Platz für Konversation und Memory im Hauptagent.

---

## 18. basic_rules (editierbare Verhaltensregeln)

Die Verhaltensregeln des Assistenten liegen als **editierbare Markdown-Dateien** im Agent-Verzeichnis:

```
agent_dir/basic_rules/
├── safety.md              # Sicherheitsregeln, Prompt Injection Defense
├── exec_behavior.md       # Exec-Verhaltensregeln (Research first, one command at a time, …)
├── knowledge_verification.md  # Wissensverifikation (web_search bei Unsicherheit)
├── language.md            # Antwortsprache (Default: Deutsch)
└── subagent.md            # Regeln für Subagent-Aufrufe
```

### Verhalten

- **Automatisch erstellt:** Beim ersten Start werden die Default-Dateien nach `agent_dir/basic_rules/` kopiert.
- **User-editierbar:** Du kannst die Dateien frei anpassen — sie werden **nie** automatisch überschrieben.
- **Wiederherstellung:** Wenn eine Datei gelöscht wird, wird sie beim nächsten Start aus den Defaults neu erstellt.
- **RAM-Cache:** Die Dateien werden beim Start eingelesen und im Speicher gehalten. Änderungen werden erst nach einem Neustart wirksam.
- **Eigene Regeln:** Du kannst zusätzliche `.md`-Dateien in `basic_rules/` anlegen — sie werden ebenfalls geladen.

---

## 19. Notizen und Merkdateien

Der Assistent kann sich Dinge merken — Präferenzen, Projektnotizen, etc.

### Präferenzen (`prefs/`)

Wenn der User sagt "merke dir…" oder "speichere meine Präferenz für…", schreibt der Assistent eine `.md`-Datei nach `agent_dir/prefs/`. Diese werden beim Start in den Kontext geladen.

```
agent_dir/prefs/
├── wetter.md          # Wetteranzeige-Präferenzen
├── backup.md          # Backup-Einstellungen
└── display.md         # Darstellungs-Präferenzen
```

### Projektnotizen

Bei "mach dir Notizen" schreibt der Assistent eine Zusammenfassung nach `agent_dir/prefs/notes-TOPIC.md`. Bei "schau dir die Notizen an" liest er sie als Kontext.

### Memory

Automatische Gesprächs-Zusammenfassungen (letzte N Tage):

```yaml
memory:
  enabled: true           # Master-Switch (Default: true). false = komplett aus, mempalace zwangsweise mit deaktiviert.
  days: 2                # Tage im Prompt (Default: 2)
  max_chars_per_line: 300 # Zeilenlänge kürzen (Default: 300, 0 = kein Limit)
  max_tokens: 6000        # Token-Budget für Memory (Default: 6000)
```

`max_tokens` verhindert, dass Memory zu viel Kontext verbraucht. Bei 32k num_ctx: ~8k System + ~6k Memory + ~1.3k Tools = ~15k, Rest für Konversation.

**Memory komplett deaktivieren:** `memory.enabled: false` schaltet Tagesdateien, `last_summary.json`, den Memory-Block im System-Prompt sowie mempalace (inkl. `search_memory`-Tool) gemeinsam ab — unabhängig von `mempalace.enabled`.

---

## 20. Vision & Bildgenerierung

### Vision (Bildanalyse)

Wenn ein Vision-Modell konfiguriert ist, kann der Assistent Bilder analysieren (z. B. Bild-Uploads in Discord/Matrix).

```yaml
vision:
  model: "llava:13b"       # Modellname (Ollama oder provider/model)
  num_ctx: 32768            # optional: Context-Größe für das Vision-Modell
```

**Kurzform** (nur Modellname):
```yaml
vision: "llava:13b"
```

Wenn das aktuelle Chat-Modell selbst Vision unterstützt (z. B. `gemma3`, `llava`, `minicpm-v`), wird direkt analysiert — kein Umweg über ein separates Modell.

Ohne `vision`-Config: Der Assistent weist den User darauf hin, ein Vision-Modell zu konfigurieren.

### Bildgenerierung

```yaml
image_generation:
  model: "stable-diffusion"  # Modellname
  num_ctx: 32768              # optional
```

**Kurzform:**
```yaml
image_generation: "stable-diffusion"
```

#### Bild-Editing (img2img / Edit-Strength)

Schickt man ein Bild mit Edit-Anweisung, läuft img2img/Edit auf dem Backend. Die **Edit-Strength**
(Denoise-Stärke) steuert, wie stark das Quellbild verändert wird:

- `1.0` = voller Denoise ab reinem Rauschen → Anweisung greift, Komposition wird via Referenz-Conditioning erhalten. **Default.**
- `< 1.0` = startet vom Input-Latent (partial denoise) → Output bleibt näher am Original.

> **Wichtig — Edit-Modelle sind oft bimodal:** `qwen-image-edit` (und andere distillierte Edit-Pipelines
> auf sd-server / stable-diffusion.cpp) injizieren das Quellbild **zusätzlich** als Referenz-Conditioning.
> Bei `strength < 1.0` ankert der Output doppelt am Input → das Ergebnis sieht ~identisch zum Original aus,
> die Anweisung wird ignoriert. Für solche Modelle **muss `image_edit_strength = 1.0`** sein.
> Echte img2img-Backends (nicht-Edit) wollen evtl. `0.5`–`0.8`.

Präzedenz (spezifisch → allgemein):

1. **Pro Modell** (empfohlen) — in `providers.<prov>.model_options.<modell>.image_edit_strength`:
   ```yaml
   providers:
     llama-swap:
       model_options:
         qwen-image-edit:
           image_edit_strength: 1.0   # bimodal → nicht runtersetzen
         my-img2img-model:
           image_edit_strength: 0.65  # echtes img2img → weicher
   ```
2. **Pro Provider** — `providers.<prov>.image_edit_strength`.
3. **Global** — top-level `image_edit_strength` (auch im Form-Editor unter *Tuning*).
4. Default `1.0`.

Pro Request lässt sich Strength zusätzlich via Tool-Parameter `strength` bzw. einer Größe im Prompt überschreiben.

| Key | Typ | Default | Beschreibung |
|-----|-----|---------|-------------|
| `image_edit_model` | string | — | Bevorzugtes Edit-Modell (z. B. `"llama-swap/flux.2-klein"`). Muss ein Eintrag der `image_generation:`-Liste sein (sonst Fallback auf erstes Listenelement). Wird bei Bild-Edits (`image_path` gesetzt) hart erzwungen — auch wenn der Agent ein anderes Bildmodell explizit nennt (Vision-Analysen und vom User im Chat genannten Modellen bleiben ausgenommen). |
| `image_edit_strength` | float | `1.0` | Denoise-Stärke beim Edit (0–1). Global / Provider / `model_options`. |
| `image_edit_max_edge` | integer | `2048` | Längste Kante der Quelle wird beim Edit darauf gecappt (verhindert OOM bei 4K-Quellen). |

#### Ideogram-4 & Co. — Safety-Filter & JSON-Prompts

Ideogram 4 (open weights) hat einen **in die Modell-Gewichte eingebauten Safety-Filter** — er lässt
sich nicht abschalten und blockt Plain-Text-Prompts mit hoher False-Positive-Rate: statt des Bildes
kommt ein graues PNG mit *"Image blocked by safety filter"* (HTTP-technisch ein Erfolg!). Das Modell
ist auf **strukturierte JSON-Captions** trainiert; JSON-Prompts senken die Block-Rate drastisch.

MiniAssistant behandelt das automatisch für alle Bildmodelle mit `ideogram` im Namen (plus manuell
gelistete):

1. **JSON-Wrap:** Plain-Text-Prompts werden vor dem Senden ins JSON-Caption-Format gewrappt.
   Liefert der Orchestrator bereits das volle Schema (siehe `docs/IMAGE_GENERATION.md`), geht es
   unverändert durch.
2. **Platzhalter-Erkennung:** Kommt trotzdem das graue Blocked-PNG zurück (Heuristik: nahezu
   uniformes Graubild), wird es **nicht** in den Chat gesendet, sondern als Fehler an den
   Orchestrator gemeldet (→ umformulieren oder anderes Modell).

| Key | Typ | Default | Beschreibung |
|-----|-----|---------|-------------|
| `image_json_prompt_models` | list | `[]` | Weitere Bildmodelle, die JSON-Wrap + Platzhalter-Check bekommen. Modelle mit `ideogram` im Namen sind immer aktiv. Auch im Form-Editor unter *Tuning*. |

### Bekannte Vision-Modelle

| Modell | Beschreibung |
|--------|-------------|
| `llava:13b` / `llava:7b` | LLaVA (gute allgemeine Vision) |
| `gemma3` | Google Gemma 3 (eingebaute Vision) |
| `minicpm-v` | MiniCPM-V (leichtgewichtig) |
| `llama3.2-vision` | Llama 3.2 Vision |

### Verhalten

- **Immer verfügbar** wenn konfiguriert — kein `enabled: true` nötig, nicht an Provider gebunden wie Subagents.
- **Avatar ändern:** Der Assistent kann sein eigenes Profilbild auf Matrix/Discord setzen. Details in `docs/AVATARS.md`.

## 21. Dokument-Anhänge (PDF, DOCX, Text)

Anhänge werden in **Discord, Matrix und Web-UI** unterstützt: PDF, DOCX, sowie reine Textformate (`.txt`, `.md`, `.csv`, `.json`, `.xml`, `.log`, `.rst`).

**Installation:**
```bash
pip install -e '.[docs]'
```

Bringt `pypdf` (Text-PDFs), `pypdfium2` (rendert gescannte PDFs als PNG → Vision-Pfad) und `python-docx` (Word).

**Funktionsweise:**

- **Text-PDF / DOCX / Plain text:** Inhalt wird extrahiert und an den User-Prompt angehängt.
- **Gescanntes PDF:** Erkennt der Extractor wenig Text pro Seite, werden die ersten N Seiten als PNG gerendert und durchs Vision-Modell geschickt. Dafür muss `vision` konfiguriert sein.
- **History:** Im Chat-Verlauf werden lange Anhang-Texte nach der Antwort durch einen Marker (`[Anhang: dateiname — N Zeichen]`) ersetzt, damit nachfolgende Turns nicht zugemüllt werden.

**Adaptive Größenanpassung:** Vor dem LLM-Call wird der Anhang automatisch an die freie Kontextgröße des aktuellen Modells angepasst (nach evtl. History-Compacting). Die `<doc>`-Inhalte werden proportional gekürzt, wenn sie nicht reinpassen — sichtbar an `truncated="true"` und einem `[...gekuerzt um in Kontext zu passen...]`-Marker. Heißt konkret: bei kleinem Modell (z. B. 4k num_ctx) bekommt der Agent automatisch weniger Doku-Text, bei großem (128k) nahezu alles.

**Limits (optional in der Config):**
```yaml
doc_max_chars: 200000         # Sicherheits-Decke bei der Extraktion (Default 200000)
doc_max_pages_render: 10      # max. Seiten als PNG bei gescannten PDFs (Default 10)
doc_response_reserve: 2000    # Tokens, die für die Antwort frei bleiben (Default 2000)
```

`doc_max_chars` ist nur die OOM-Bremse beim Einlesen — der Runtime-Fit kürzt darunter weiter. `doc_max_pages_render` limitiert direkt den Vision-Token-Verbrauch bei gescannten PDFs.


## 22. Slot Cache (Performance)

Persistiert llama.cpp KV-Cache pro Conversation **am LLM-Server** auf disk. Spart bei Resume
einer alten Conversation 5-30s prompt-eval. Funktioniert **nur mit llama.cpp / llama-swap**
Backend (Provider type `openai-compat`).

### ⚠️ Inkompatibilitäten (llama.cpp-seitig — kein MA-Bug)

llama.cpp lehnt slot save/restore mit **HTTP 501** ab wenn:

- `--mmproj` (multimodale / Vision-Modelle) aktiv ist — KV-Cache-Layout inkompatibel
- `--slot-save-path` nicht gesetzt ist — save/restore nicht aktiviert
- `--draft-model` (speculative decoding) aktiv ist — meist 501
- Bestimmte Backends (Vulkan, OpenCL) — teilweise 501

**Was passiert wenn `slot_cache.enabled=true` und das Modell unterstützt es nicht?**

→ **Kein Fehler, kein Crash, keine Auswirkung auf Chat-Funktion.** MA erkennt 501, loggt
einmal eine Warning pro Session:

```
WARNING: slot_cache: model X does not support slot save (501) — disabling for this session
```

Markiert das Modell intern als unsupported, skippt alle weiteren save/restore-Versuche für
diese Session. Chat läuft normal weiter, einfach ohne Slot-Cache-Win. Reset bei MA-Restart
(falls llama-swap-Config geändert wurde, kann's beim nächsten Start wieder versuchen).

→ Heißt: **safe to enable global**, auch wenn manche Modelle es nicht können — MA filtert
automatisch. Per-Modell explizit ausschalten ist trotzdem sauberer (vermeidet die einmalige
Warning + spart einen 501-Roundtrip pro Session-Start).

### Voraussetzungen am llama-server

`--slot-save-path /path/to/slots` muss in der llama.cpp-Argumentliste gesetzt sein.

```
${llama-docker} \
  -m /models/Model.gguf \
  --slot-save-path /mnt/nvme/llama-slots \
  -np 6 \
  --cache-reuse 256 \
  ...
```

Ohne diesen Flag returnt llama.cpp 501 und MA skippt das Modell automatisch für die Session.

### Globale Config

```yaml
slot_cache:
  enabled: false              # Default OFF — opt-in
  ttl_days: 14                # Auto-Invalidierung bei Inaktivität
  max_files: 40               # LRU-Cap (MA-Tracking)
  min_tokens_to_cache: 10000  # Cachen lohnt erst ab N Tokens
  llama_swap_url: ""          # leer = aus providers ableiten
  remote_slot_path: "/slots"  # informativ — wo's am LLM-Server liegt
```

### Per-Provider/Per-Modell

Wie `num_ctx` direkt im providers/model_options Block:

```yaml
providers:
  llama-swap:
    type: openai-compat
    base_url: http://10.0.0.2:8080
    slot_cache: true                  # Default für alle Modelle dieses Providers
    model_options:
      qwen3.6-35b-a3b-uncensored:
        num_ctx: 128000
        slot_cache: false             # explizit aus (z.B. weil multimodal)
      qwen3.5-9b:
        slot_cache: false             # zu klein, lohnt nicht
```

Resolution: globale `slot_cache.enabled` muss `true` sein, sonst alles aus.
Sonst: `model_options.{model}.slot_cache` > `provider.slot_cache` > implizit `true`.

### Per-Endpoint

| Endpoint | Verhalten |
|----------|-----------|
| `/api/chat/stream` und `/api/chat` (Web-Chat) | aktiv wenn `track=true` |
| `/v1/chat/completions` (OpenAI-kompat) | aktiv wenn `slot_cache.enabled` |
| `/raw/v1/chat/completions` | greift nicht durch chat_round → kein Cache (by design) |
| Matrix / Discord | aktiv wenn `slot_cache.enabled` |

Subagent-Calls, Image-Gen, STT/TTS, Compaction, Scheduler-Jobs werden **nicht** gecached.

### Multi-Instance

`{config_dir}/instance_id` enthält 8-Hex-UUID, beim ersten Start automatisch erzeugt. Slot-Files
auf LLM-Server haben Filename-Prefix `{instance_id}_` — zwei MA-Instanzen kollidieren nicht.

### Storage / Cleanup

MA hat keinen Filesystem-Zugriff auf den LLM-Server (separate Maschine). Cleanup-Strategien:

- **MA-Seite**: stündlicher async Job (TTL + LRU + unknown-models) — automatisch.
- **LLM-Server-Seite**: cron einrichten, sonst wachsen orphan-Files:
  ```bash
  # /etc/cron.daily/cleanup-llama-slots
  find /slots -type f -name '*.bin' -mtime +30 -delete
  ```

### Web-UI

Auf `/nutzung` (Stats-Page) wird automatisch eine Sektion "Slot Cache" angezeigt wenn aktiv.
Zeigt: total files, hit-rate, instance-id, Tabelle aller cached Conversations mit Forget-Buttons.

API:
- `GET /api/slot_cache/list` — Liste + Stats
- `DELETE /api/slot_cache/{conv_id}` — Forget Entry (orphan-File bleibt bis cron)
- `POST /api/slot_cache/cleanup` — manueller TTL+LRU Sweep
