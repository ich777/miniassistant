# MiniAssistant

### German only... Sorry...

Schlanker lokaler Assistent mit Multi-Provider-Support: **Ollama** (lokal/remote), **Google Gemini API**, **OpenAI API** (GPT-4o, DALL-E, o-Serie), **DeepSeek API** (V3, R1), **Anthropic API** (Claude), **Claude Code CLI**. Agent-Dateien (optional AGENTS.md, SOUL, IDENTITY, TOOLS, USER), Modellwechsel per `/model MODELLNAME` oder Alias, Token-Auth, kleines Memory, minimalistisches Web-UI und CLI.

## Installation (so schmerzlos wie möglich)

**Voraussetzungen:** Python 3.10 oder neuer, Modul `venv` (z.B. Debian: `apt install python3 python3-venv python3-pip`). Das Install-Skript prüft das vor dem Start.

```bash
cd /pfad/zum/projekt
./install.sh
source venv/bin/activate
```

**System-Pakete:** Das Install-Skript versucht zu Beginn automatisch, System-Pakete zu installieren (python3, python3-venv, python3-pip, libolm-dev für Matrix-E2EE). Dafür sind ggf. Rechte nötig (z. B. `sudo ./install.sh`). Schlägt die Installation fehl, die genannten Pakete manuell installieren und `./install.sh` erneut ausführen.

**Systemweit verfügbar machen** (optional): Damit `miniassistant` ohne venv-Aktivierung aus jeder Shell aufrufbar ist:

```bash
sudo ln -s /pfad/zum/projekt/venv/bin/miniassistant /usr/local/bin/miniassistant
```

Optional: Autostart einrichten:

```bash
# sysvinit (z. B. Debian ohne systemd)
./install.sh --init
sudo service miniassistant start

# systemd
./install.sh --systemd
sudo systemctl daemon-reload
sudo systemctl enable --now miniassistant

# macOS: launchd
./install.sh --launchd                # LaunchAgent, startet beim Login
sudo ./install.sh --launchd-system    # LaunchDaemon, startet beim Boot
```

### macOS (Intel und Apple Silicon)

Läuft auf beiden Architekturen. `./install.sh` erkennt macOS und bietet an, fehlendes
Homebrew zu installieren; danach holt es `python@3.13`, `libolm`, `cmake` und `ffmpeg`.
Das mitgelieferte System-Python (3.9) ist zu alt — MiniAssistant braucht 3.10+.

Unterschiede zu Linux:

| Thema | macOS |
|---|---|
| Autostart | launchd (`launchctl`), Vorlage in `launchd/com.miniassistant.plist`. Label `com.miniassistant` — darauf greift auch der Restart-Button der WebUI zu. |
| Logs | `~/.config/miniassistant/logs/miniassistant.log` (launchd schreibt stdout nicht von selbst) |
| Group-Room-`exec` | Sandbox über `sandbox-exec` (Seatbelt) statt bubblewrap — im System enthalten, nichts zu installieren |
| Matrix-E2EE | `libolm` aus Homebrew; `install.sh` setzt `CFLAGS`/`LDFLAGS` auf den Brew-Prefix (`/opt/homebrew` auf ARM, `/usr/local` auf Intel) |
| Voice | `ffmpeg` aus Homebrew |

## Ersteinrichtung

Ähnlich wie bei OpenClaw – geführt über CLI oder später Web:

```bash
miniassistant config
```

Durchlauf: Ollama-URL, num_ctx, Bind (localhost oder 0.0.0.0), Port, Agent-Verzeichnis, Standard-Modell, optional SearXNG-URL. Config landet in `~/.config/miniassistant/config.yaml` oder im Projekt als `miniassistant.yaml`.

## Ollama-Optionen (temperature, top_p, …)

Unter `providers.ollama.options` können alle von Ollama unterstützten **ModelOptions** gesetzt werden (werden bei jedem Chat-Request mitgeschickt):

- **temperature** (float): Zufälligkeit (niedriger = deterministischer, z. B. 0.2 für Fakten; höher = kreativer, z. B. 0.8–1.2). Default oft 0.8.
- **top_p** (float): Nucleus Sampling (z. B. 0.9). Nur entweder temperature oder top_p stark verändern.
- **top_k** (int): Nur die K wahrscheinlichsten nächsten Tokens (z. B. 40).
- **num_ctx** (int): Kontextlänge in Tokens (kann auch oben unter `providers.ollama.num_ctx` stehen).
- **num_predict** (int): Maximale Anzahl zu generierender Tokens.
- **seed** (int): Fester Zufallssamen für reproduzierbare Ausgaben.
- **min_p** (float): Mindest-Wahrscheinlichkeit für Token-Auswahl.
- **stop** (string oder Liste): Stop-Sequenzen, die die Generierung beenden.

Beispiel in `config.yaml` / `miniassistant.yaml`:

```yaml
providers:
  ollama:
    base_url: http://127.0.0.1:11434
    num_ctx: 8192
    think: true
    options:
      temperature: 0.7
      top_p: 0.9
      top_k: 40
```

## Nutzung

- **CLI-Chat**: `miniassistant chat` (Modellwechsel: `/model MODELLNAME` oder `/model ALIAS`)
- **Web-UI**: `miniassistant serve` – dann http://127.0.0.1:8765 (Host/Port in Config änderbar, z. B. `server.port: 8080` oder `--port 8080`)
- **Token**: Beim ersten `serve` wird ein Token generiert (CLI-Ausgabe oder `miniassistant token`). **Im Browser:** Startseite öffnen, Token eingeben und „Zum Chat“ klicken – oder direkt z. B. `http://host:8765/chat?token=DEIN_TOKEN` aufrufen. API: `?token=...` in der URL oder Header `Authorization: Bearer <token>`.
- **Anhänge** (Web-UI / Discord / Matrix / Telegram): Bilder (PNG, JPG, GIF, WebP) gehen ans Vision-Modell. Dokumente (PDF, DOCX, `.txt`, `.md`, `.csv`, `.json`, `.xml`, `.log`, `.rst`) werden extrahiert und in die Nachricht eingebettet. Gescannte PDFs werden als Seitenbilder durchs Vision-Modell geschickt. Optional via `pip install -e '.[docs]'`. Details/Limits: siehe `CONFIGURATION.md` Abschnitt 21.

## OpenAI-kompatible API

MiniAssistant stellt zwei OpenAI-kompatible Schnittstellen bereit:

### `/v1/` - MiniAssistant API (mit Agent-Context)

Vollstaendig OpenAI-kompatibel **mit** dem konfigurierten Agent-Kontext (SOUL, IDENTITY, TOOLS, USER, Memory). Ideal fuer **Open WebUI**, **Continue.dev**, **Cursor** und Tools die den vollen MiniAssistant-Funktionsumfang nutzen sollen.

**Endpunkte:**
- `GET /v1/models` - Alle Modelle auflisten (inkl. Aliases)
- `POST /v1/chat/completions` - Chat mit Agent-Context
- `POST /v1/completions` - Text Completion (optional)

```bash
# Modelle auflisten (inkl. Aliases wie "fast", "code", "sonnet")
curl -s http://localhost:8765/v1/models -H "Authorization: Bearer TOKEN"

# Chat Completion mit Kurzname
curl -s http://localhost:8765/v1/chat/completions \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model": "fast", "messages": [{"role": "user", "content": "Hallo!"}]}'

# Streaming (SSE)
curl -s -N http://localhost:8765/v1/chat/completions \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model": "fast", "stream": true, "messages": [{"role": "user", "content": "Hallo!"}]}'
```

Details, Integrationsbeispiele und Einschraenkungen: **[OPENAI_API.md](OPENAI_API.md)**

## Raw OpenAI Proxy (Optional)

Aktiviere in der Config `raw_proxy.enabled: true` fuer einen direkten Proxy (`/raw/v1/`) ohne Agent-Context. Ideal fuer externe Tools die **keinen** System-Prompt wollen.

```yaml
# config.yaml
raw_proxy:
  enabled: true
  rate_limit: 100       # Requests pro Minute pro IP (default 100; 0 = deaktiviert)
  keys:                 # Sub-Keys ("Anwendungen") — der einzige Zugang zu /raw/v1/
    - name: mc-plugin
      token: "key-a"
      allowed_models: [qwen3-35b-a3b]   # nur fuer diesen Key (leer = alle)
      rate_limit: 60                    # req/min pro Key (0 = aus)
      enabled: true                     # false = abgelehnt (401), Token bleibt erhalten
```

**Wichtig:**
- Auth laeuft **ausschliesslich** ueber `keys`: ohne Key mit Token liefert `/raw/v1/` 503, fehlender/falscher Token 401.
- Sub-Keys verwalten (anlegen/deaktivieren/loeschen, Token pro Key ein-/ausblenden): Web-UI → Konfiguration → Sektion „Raw-Proxy" → Unterbereich „Sub-Keys". Statistik auf `/nutzung`: Raw bleibt Gesamt, plus Breakdown pro Anwendung.
- Sub-Keys anzeigen: `miniassistant token --raw-proxy`; neuen Key anlegen: `miniassistant token --raw-proxy --regenerate` (Token wird einmalig angezeigt).
- Separate Rate Limits: `server.rate_limit` fuer `/v1/`, `raw_proxy.rate_limit` pro IP fuer `/raw/v1/`, `keys[*].rate_limit` pro Key.

```bash
# Modelle von allen OpenAI-kompatiblen Providern
curl -s http://localhost:8765/raw/v1/models -H "Authorization: Bearer TOKEN"

# Chat-Completion (Modellname ohne provider-prefix)
curl -s http://localhost:8765/raw/v1/chat/completions \
  -H "Authorization: Bearer TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model": "qwen3.5-122b-a10b", "messages": [{"role": "user", "content": "Hallo!"}]}'
```

**Reverse-Proxy Beispiel (Nginx) - Nur Raw-Proxy freigeben:**

```nginx
server {
    listen 443 ssl;
    server_name ai.deinedomain.de;

    ssl_certificate /path/to/cert.pem;
    ssl_certificate_key /path/to/key.pem;

    # Nur Raw-Proxy Endpunkte freigeben (kein Agent-Context)
    location /raw/v1 {
        proxy_pass http://127.0.0.1:8765/raw/v1;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
        
        # Streaming unterstuetzen
        proxy_buffering off;
        chunked_transfer_encoding off;
    }

    # Alles andere verweigern
    location / {
        return 404;
    }
}
```

**Client-Usage (OpenAI SDK):**

```python
from openai import OpenAI

client = OpenAI(
    base_url="https://ai.deinedomain.de/raw/v1",
    api_key="dein-raw-proxy-token"
)

response = client.chat.completions.create(
    model="qwen3.5-122b-a10b",
    messages=[{"role": "user", "content": "Hallo!"}]
)
```

---

### Alle Endpunkte im Ueberblick

| Pfad | Beschreibung | Auth | Agent-Context |
|------|--------------|------|---------------|
| `/chat` | Web-UI | `server.token` | Ja |
| `/v1/*` | MiniAssistant API | `server.token` | Ja |
| `/raw/v1/*` | Raw Proxy | `raw_proxy.keys[*].token` (Sub-Keys) | Nein |
| `/api/*` | Interne APIs | `server.token` | Ja |
| `/nutzung` | Usage Tracking | `server.token` | Ja |
| `/config` | Config-Editor (inkl. Raw-Proxy Sub-Keys) | `server.token` | Ja |

**Nur Raw-Proxy freigeben?** Siehe Reverse-Proxy Beispiel oben - dann sind `/v1/`, `/chat`, `/api/*` usw. **nicht** von aussen erreichbar.

Unterschiede: `/v1/` = mit Agent-Context (MiniAssistant), `/raw/v1/` = direkter Proxy (OpenAI-kompatibel). Details: **[CONFIGURATION.md](CONFIGURATION.md)** (#10b)

## MCP-Server (externe Tools)

MiniAssistant kann sich zu beliebigen **MCP-Servern** (Model Context Protocol) verbinden und deren Tools als eigene verwenden. Jeder Server wird in der Konfiguration definiert:

```yaml
mcp_servers:
  pdfcraft:
    command: "pdfcraft-cli"
    args: ["mcp", "--root", "/home/user/dokumente"]
    enabled: true
    expose_to_agent: true
  remote_service:
    url: "https://mcp.example.com/api"
    enabled: true
    expose_to_agent: true
```

**Optionen pro Server:**

| Option | Beschreibung | Default |
|--------|-------------|---------|
| `command` | Executable/Script (lokal) oder leer für remote | — |
| `args` | Argumente als Liste (lokal) | `[]` |
| `url` | Remote-URL (Streamable HTTP) oder leer für lokal | — |
| `enabled` | Server aktivieren | `true` |
| `expose_to_agent` | Assistent sieht Tools (Context) | `true` |
| `timeout` | Timeout pro Aufruf (Sekunden) | `60` |

**"Mit Context" vs. "Raw":**
- `expose_to_agent: true` → Assistent sieht die Tools und kann sie eigenständig aufrufen
- `expose_to_agent: false` → Tools sind nicht für den Assistenten sichtbar (nur intern/manuell)

**Beispiel: PdfCraft als PDF-Backend**
Nach Installation von [PdfCraft](https://github.com/storytold/pdfcraft) und dem CLI-Tool (`pdfcraft-cli`) kann MiniAssistant PDF-Dokumente öffnen, Text extrahieren, Seiten manipulieren und mehr:

```bash
# PdfCraft CLI installieren (Linux)
tar xzf printcraft-cli-0.2.1-linux-x86_64.tar.gz
sudo cp pdfcraft-cli /usr/local/bin/
```

Danach kann der Assistent sagen: *"Öffne invoice.pdf und extrahiere alle Rechnungen über 100€"* und nutzt die MCP-Tools automatisch.

**Remote-MCP-Server:** Streamable HTTP wird unterstützt. `url` setzen statt `command`/`args`:
```yaml
mcp_servers:
  remote:
    url: "https://mcp.example.com/api"
    enabled: true
```

**Installation:** MCP-Unterstützung ist optional: `pip install -e '.[mcp]'`

Details: **[CONFIGURATION.md](CONFIGURATION.md)** (#15g)

## Binden auf alle Interfaces

In der Config `server.host: "0.0.0.0"` setzen (miniassistant config oder YAML). **Wichtig**: Token setzen, damit nur Berechtigte zugreifen.

## Hinter einem Reverse-Proxy

Wird MiniAssistant nur via Reverse-Proxy ins Internet gestellt (empfohlen), bind weiter auf `127.0.0.1` und beachte:

- **`server.trust_forwarded: true` setzen.** Sonst sieht der Server jede Anfrage als vom Proxy kommend (`127.0.0.1`) — dann teilen sich *alle* Clients einen Rate-Limit- und Brute-Force-Zähler, und ein einzelner Angreifer kann mit fehlgeschlagenen Logins **alle** Nutzer für 1 h aussperren. Nur aktivieren, wenn wirklich ein vertrauenswürdiger Proxy davorsitzt (sonst kann jeder Client seine IP per Header spoofen).
- **Proxy auf anderem Host** (Bind muss `0.0.0.0` bleiben): stattdessen `server.trusted_proxies: ["<Proxy-IP>"]` setzen. Forwarded-Header werden dann nur akzeptiert, wenn der Request direkt vom Proxy kommt — Direktzugriffe am Proxy vorbei können ihre IP nicht fälschen. Details: [CONFIGURATION.md](CONFIGURATION.md) §3.
- **Der Proxy muss die echte Client-IP weiterreichen.** Im Nginx-Beispiel oben zusätzlich:
  ```nginx
  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  proxy_set_header X-Forwarded-Proto $scheme;
  ```
- **`server.rate_limit`** (Requests/Minute pro IP für `/` und `/v1`, Default `100`, `0` = aus) und **`raw_proxy.rate_limit`** greifen erst sinnvoll, wenn `trust_forwarded` bzw. `trusted_proxies` aktiv ist — sonst zählt alles gegen die Proxy-IP.

## System-Erkennung

Die LLM erfährt automatisch, auf welchem System sie läuft (OS, Distribution, Paketmanager, Init-System), damit sie die passenden Befehle nutzt (z. B. apt vs dnf, systemctl vs service vs launchctl). Erkannt werden u. a. Debian/Ubuntu, Fedora/RHEL, Arch, Alpine, openSUSE, macOS. Auf macOS bekommt die LLM zusätzlich eine kompakte launchd-Anleitung (plist-Pfade, `bootstrap`/`bootout`/`kickstart`) in den System-Prompt, damit sie Autostart korrekt einrichtet.

## Coding via OpenCode (Orchestrator-Modell)

MiniAssistant ist der **Orchestrator**. Echte Coding-Aufgaben (Features, Refactoring, Tests, Code-Review) delegiert es an **[OpenCode](https://opencode.ai)** — einen spezialisierten Coding-Agenten mit eigenem Repo-Kontext, eigenen Modellen und eigener Auth. Opt-in via `opencode.enabled: true`.

- **Asynchron:** `code_task(...)` startet den Job im Hintergrund (eigener git-worktree) und gibt sofort eine `job_id` zurück; der Orchestrator pollt mit `code_task_status` statt zu blockieren.
- **Rückfragen:** OpenCode kann nicht mitten im Lauf fragen — steht eine Frage im Ergebnis, entscheidet der Orchestrator oder fragt den User; die Antwort geht via `code_task_followup` in **dieselbe Session** (Kontext bleibt, auch über Tage).
- **Eigene Auth:** Modelle/Keys liegen in OpenCodes Config — MiniAssistant speichert keinen Model-Key. OpenCode läuft lokal auf derselben Maschine (Subprocess), die Inferenz kann lokal oder remote sein.
- **Sicherheit:** worktree-Isolation, `max_concurrent`/`max_runtime`/`max_retries`-Deckel, restart-fest.

Details: **[CONFIGURATION.md §15f](CONFIGURATION.md#15f-opencode-als-coding-connector)**.

## Sprache, Merken, Scheduler

- **Sprache:** Priorität: `respond_in_input_language: true` in der Config (antwortet automatisch in der Sprache des Nutzerprompts) → `Response language:` in IDENTITY.md → Default Deutsch. Beim Onboarding wird die Sprache abgefragt und in IDENTITY.md eingetragen. `respond_in_input_language` ist nützlich für Multi-User-Bots (Matrix/Discord) mit gemischten Sprachen.
- **Merken:** Das Modell weiß, dass es mit **exec** Dateien lesen/schreiben kann. Wenn `workspace` oder `agent_dir` gesetzt sind, werden diese Pfade im System-Prompt genannt – der Assistent kann dort Notizen anlegen, wenn du ihn darum bittest.
- **Memory abschalten:** Per Default protokolliert MiniAssistant Exchanges in tägliche `memory/YYYY-MM-DD.md`-Dateien (und optional in mempalace). Wer das nicht will, setzt `memory.enabled: false` in der Config — dieser Master-Switch killt Tagesdateien, `last_summary.json`, den Memory-Block im System-Prompt und mempalace inkl. `search_memory`-Tool gemeinsam. Details: [CONFIGURATION.md](CONFIGURATION.md#6b-memory).
- **Geplante Jobs (ohne System-Cron):** Optional `scheduler.enabled: true` in der Config und `pip install miniassistant[scheduler]`. Dann steht das Tool **schedule** zur Verfügung (Cron z. B. `0 9 * * *` oder „in 30 minutes“). Jobs werden beim `serve` ausgeführt.
- **Nutzungs-Tracking:** Optional `server.track_usage: true` – zeichnet jeden LLM-Aufruf (Modell, Typ, Dauer in Sekunden) als CSV in `$config_dir/usage/usage.csv` auf. In der Web-UI unter `/nutzung` mit Zeitfiltern (Stunde, Tag, Woche, Monat, Jahr) und Charts einsehbar.
- **Proxy für read_url:** Optionale Proxy-Konfiguration für serverseitige URL-Abrufe (`read_url.proxies` mit Namen). Unterstützt HTTP/HTTPS/SOCKS5 sowie Strategien `first`, `random`, `roundrobin`, `none`. Details: [CONFIGURATION.md](CONFIGURATION.md).
- **JS-Rendering (optional):** `read_url` unterstützt `js: true` für JavaScript-lastige Seiten (SPAs, React/Vue/Angular). Erfordert Playwright: `pip install miniassistant[js] && playwright install chromium` (~300 MB). Ohne Installation: Warnung + Fallback auf normalen Fetch.

## Konfiguration (Doku)

Alle Einträge sind **optional**. Fehlt etwas in der Config, werden Defaults bzw. Ollama-Standards genutzt – es bricht nichts.

Ausführlich und strukturiert: **[CONFIGURATION.md](CONFIGURATION.md)** (wo die Config liegt, alle Bereiche, Optionen, Beispiele). Die Doku wird mit dem Code mitgepflegt.

- **Smart Compacting:** Wenn der Chatverlauf den Kontext füllt, werden ältere Messages automatisch zusammengefasst. Steuerbar via `chat.context_quota` (Default: 0.85 = 85% von `num_ctx`). Skaliert automatisch mit der Modellgröße.
- **Slot Cache (llama.cpp):** Optional persistiert KV-Cache pro Conversation am LLM-Server für schnelle Resumes (10-30s gespart bei langen Conversations). Default OFF, opt-in via `slot_cache.enabled: true` in der Config. Funktioniert nicht mit `--mmproj`-Modellen. Details: [CONFIGURATION.md §22](CONFIGURATION.md#22-slot-cache-performance).

## Lizenz

LGPL 2.1 (GNU Lesser General Public License, Version 2.1)

## KI Hinweis

Was als kleines KI-Projekt von Menschen begann, schreibt sich mittlerweile selbst. Die laufende Umsetzung macht inzwischen direkt die KI; Code, Doku und Fixes entstehen mit einem KI-Agenten.
