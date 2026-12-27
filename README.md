# hass-agents

Couche multi-agents pour **analyser et reporter** Home Assistant : baselines statistiques, détection d’écarts, rapports quotidien / hebdo / mensuel.

Home Assistant reste la source de vérité. Les agents **ne commandent aucun appareil** — ils publient des rapports (MQTT / JSON).

## Architecture

```
HA (states + history + statistics)
        │
        ▼
 Context Builder (chiffres déterministes)
        │
        ▼
 LLM OpenAI-compatible (optionnel, Infomaniak / Ollama)
   1 appel chat → JSON rapport
        │
        ▼
 Rapport JSON + MQTT (+ Markdown opt)
```

Sans clé LLM : rapport **heuristique** (mêmes chiffres, narratif template).

Les agents de reporting sont définis en YAML sous `AGENTS_DIR` (défaut `config/agents`). Ajouter un fichier + redémarrer `serve` — pas de rebuild d’image.

## Prérequis

- Home Assistant + token long-lived (lecture)
- Broker MQTT **déjà utilisé par HA** (Zigbee2MQTT / add-on Mosquitto / etc.) — renseigner `MQTT_*` dans `.env`
- Compte [Infomaniak AI Tools](https://www.infomaniak.com/fr/hebergement/ai-services/tarifs) ou Ollama (optionnel)

## Installation

```bash
cp .env.example .env
# renseigner HA_URL, HA_TOKEN, MQTT_HOST (broker HA), et éventuellement Infomaniak
```

Exemple MQTT (broker HA existant) :

```env
MQTT_HOST=192.168.x.x          # ou hostname du broker / add-on
MQTT_PORT=1883
MQTT_USERNAME=...
MQTT_PASSWORD=...
MQTT_TOPIC_PREFIX=house
MQTT_DISCOVERY=true            # sensors HA via discovery (défaut)
MQTT_DISCOVERY_PREFIX=homeassistant
AGENTS_DIR=config/agents
```

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

LLM via **httpx** (déjà en dépendance) — pas de CrewAI. Sans `OPENAI_API_KEY`, mode heuristique.

Infomaniak :

```env
OPENAI_API_KEY=<token_api_infomaniak>
OPENAI_API_BASE=https://api.infomaniak.com/2/ai/<product_id>/openai/v1
LLM_MODEL=google/gemma-4-31B-it
```

Ollama (exemple) :

```env
OPENAI_API_KEY=ollama
OPENAI_API_BASE=http://localhost:11434/v1
LLM_MODEL=llama3.2
```

Mapping énergie : [`config/entities.yaml`](config/entities.yaml).  
Agents : [`config/agents/`](config/agents/) — voir `consumption.yaml` et `water.yaml.example`.

## Agents YAML

Exemple générique (`config/agents/water.yaml`) :

```yaml
id: water
name: Analyse eau
enabled: true
engine: generic   # ou consumption
periods: [daily, weekly]
entities:
  - id: total
    entity_id: sensor.water_total_eau
    label: Volume eau
    unit: L
    role: primary
prompts:
  report: "Rédige le rapport JSON..."
markdown: true
discovery: true
```

- `engine: consumption` — analytics énergie existantes (`entities.yaml`)
- `engine: generic` — stats sur `entities[]` + même client LLM / heuristique

Topics MQTT par défaut : `{prefix}/agents/{id}/request|report/{period}|summary/{period}`.

## Usage

```bash
# Rapport heuristique / LLM selon .env
hass-agents analyze-once --period daily
hass-agents analyze-once --agent consumption --period weekly --mqtt
hass-agents analyze-once --agent water --period daily -o reports/water_daily.json

# Écoute MQTT multi-agents + discovery HA (sensors + diagnostics)
hass-agents serve
```

Au démarrage de `serve`, le log montre les subscriptions `…/agents/{id}/request`.  
Quand HA demande une analyse : `Received analysis request agent=… period=…`.

Sensors MQTT discovery sous le device **Hass Agents** :
- rapports : `headline` / `severity` par agent et période
- diagnostics d’exécution : `run_status`, `last_run`, `last_duration_s`, `last_error`
- events : `{prefix}/agents/events` (`started` | `finished` | `failed`)

Docker :

```bash
docker compose up --build -d
```

Base utilisée : `registry.access.redhat.com/hi/python:3.12` (+ `-builder` multi-stage).

### Image GHCR (CI)

Sur push `main` / tags `v*` (et `workflow_dispatch`), GitHub Actions build et pousse vers GHCR :

```bash
docker pull ghcr.io/<owner>/hass-agents:latest
```

### Export Markdown Obsidian (optionnel)

```env
MARKDOWN_DIR=/chemin/vers/vault
MARKDOWN_SUBDIR=Consommation
```

## Package Home Assistant (optionnel)

Les **sensors** viennent de la MQTT discovery.

Copier [`homeassistant/packages/consumption_ai.yaml`](homeassistant/packages/consumption_ai.yaml) dans `config/packages/` pour les automations (daily / weekly / monthly + notification warn/critical).

## Tests

```bash
pytest -q
```

## Sécurité

- Client HA : `GET` states/history + websocket statistics **uniquement**
- MQTT : publication de rapports / discovery — **aucune** commande d’appareil
