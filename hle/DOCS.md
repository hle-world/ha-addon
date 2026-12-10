# HomeLab Everywhere — Add-on Documentation

This add-on runs the HLE agent. Every endpoint is declared in the
[hle.world dashboard](https://hle.world/dashboard) and the agent converges
within seconds, with no restart. There is no local panel — endpoints are
created and edited in the dashboard.

## Setup

1. In the [dashboard](https://hle.world/dashboard/connections/agents), go to **Connections → Agents → New**
2. Copy the `hle_…` key (a tunnel-scoped key, `hle_` + 32 hex) — it is shown only once in the New Agent dialog. Older `hlea_…` agent tokens keep working; no one needs to re-enrol. <!-- docs-guard: allow hlea-agent-token -->
3. In the add-on's **Configuration** tab, paste it into **agent_token** and save
4. Restart the add-on

With no **agent_token** the add-on logs these steps and stays idle instead of
restarting in a loop. Any configuration left over from the previous local mode
is ignored — there is no migration.

When adding endpoints for Home Assistant itself, point them at
`http://homeassistant:8123` and apply the `trusted_proxies` prerequisite below.

## Configuration

| Option | Description |
|--------|-------------|
| `agent_token` | Agent token from the dashboard. `run.sh` runs `hle agent run` with it; without it the add-on logs the setup steps and sleeps. |

## Exposing Home Assistant

> **One-time prerequisite:** Home Assistant blocks requests from reverse proxies by default.
> Before using the HA endpoint, add the following to your `configuration.yaml` and restart HA:
>
> ```yaml
> http:
>   use_x_forwarded_for: true
>   trusted_proxies:
>     - <the HLE add-on's IP>/32
> ```
>
> Use the add-on's own address with a `/32` prefix, not the whole hassio subnet.
> Trusting the whole subnet would let any other add-on on the same Supervisor
> spoof `X-Forwarded-For`.
>
> This is required by every reverse proxy (Nginx, Traefik, Cloudflare Tunnel, etc.) — not specific to HLE.

Then add an endpoint in the dashboard pointing at `http://homeassistant:8123`
with SSO enabled.

## Exposing Other Services

In the dashboard, add an endpoint and enter the internal URL of the service
(e.g. `http://192.168.1.50:8096`). Choose **SSO** to require visitors to sign
in, or **Open** to allow anyone.

## SSO Access Rules

When an endpoint uses SSO, you can restrict access to specific email addresses
from the dashboard.

## Security

The add-on runs the HLE agent, which makes outbound connections to hle.world.
It requests no Home Assistant Supervisor API access, and its only filesystem
map is `/data`, the add-on's own files.

## Logs

The agent's logs are shown at **Settings → Add-ons → HomeLab Everywhere → Log**
in Home Assistant.
