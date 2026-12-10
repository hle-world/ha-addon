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
