## 2026-12-10 12:00

Restored a small agent panel — no API-key mode and no tunnel management.
Endpoints stay in the [hle.world dashboard](https://hle.world/dashboard); the
panel only does what the add-on itself must.

- The add-on serves the **HLE** sidebar panel through ingress.
- **Connect**: paste the agent token; it is saved to `/data/hle_config.json`
  (0600) and the agent starts without an add-on restart.
- **Status**: agent state, name/version, endpoint count and last connected time,
  a restart button, and the last 200 redacted agent log lines.
- **Home Assistant access**: shows and applies the `use_x_forwarded_for` +
  `trusted_proxies` prerequisite (or the snippet when `http:` is included
  elsewhere), with a **Restart Home Assistant** button.
- **On this Home Assistant**: the started add-ons the agent can reach, linking to
  the dashboard's Discovered tab.
- New option `configure_home_assistant_proxy` (default true): set up the
  reverse-proxy settings and create a restart notification on start, so a fresh
  install works without opening the panel (apart from the Home Assistant
  restart).
- The panel is the main process and supervises `hle agent run`: restart with
  backoff, stop on disconnect, output to `/data/logs/agent.log`.

<details>
<summary>Technical details</summary>

- `hle/panel/` (FastAPI + uvicorn): ingress-only (Supervisor proxy
  `172.30.32.2`, proxy headers ignored), `ha_proxy.py` (stdlib) for the
  `configuration.yaml` edit, an agent supervisor, and log redaction.
- `config.yaml` maps `homeassistant_config:rw`, enables ingress on 8099, and
  requests `hassio_api` with the `homeassistant` role plus `homeassistant_api`.
- `run.sh` execs the panel; the Dockerfile installs fastapi/uvicorn and copies
  `panel/`.
- Tests under `hle/tests/` (proxy, ingress gate, token API, supervisor, log
  redaction) run in CI via `.github/workflows/test.yml`.

</details>

## 2026-12-10

Breaking: the add-on is now agent-only. API-key mode — the local backend and the
HLE sidebar panel — is removed.

- Manage every endpoint from the [hle.world dashboard](https://hle.world/dashboard).
- Set `agent_token` in the add-on **Configuration** tab. Existing API-key users
  create an agent in the dashboard and paste its token there.
- Without a token the add-on logs the setup steps and stays idle instead of
  restarting in a loop.
- No sidebar panel, no ingress, and no local backend/frontend.

<details>
<summary>Technical details</summary>

- `run.sh` always runs `hle agent run`; with no token it logs the setup steps and
  sleeps forever so the Supervisor does not restart-loop.
- Dropped the FastAPI/uvicorn dependencies and the add-on's Supervisor API
  access and Home Assistant configuration mount.

</details>

## 2026-02-25 00:00

Initial scaffold: HA add-on for HomeLab Everywhere.

- Add-on manifest, Dockerfile, supervisord config
- FastAPI backend: tunnel management via supervisord XML-RPC, HLE API proxy
- React frontend skeleton: dashboard, settings, access rules

<details>
<summary>Technical details</summary>

- Uses `hle-client` from PyPI to drive `hle expose` subprocesses via supervisord
- Tunnel configs persisted to `/data/tunnels.json`, restored on container restart
- Frontend served via HA Ingress (hash routing to avoid base-path issues)

</details>
