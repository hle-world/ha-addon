# HomeLab Everywhere — Add-on Documentation

This add-on runs the HLE agent and a small **HLE** panel (Home Assistant
sidebar). Every endpoint is declared in the
[hle.world dashboard](https://hle.world/dashboard) and the agent converges
within seconds, with no add-on restart. Use the panel to set up the agent, check
its status, and let the add-on configure Home Assistant's reverse-proxy
settings. Creating and editing endpoints stays in the dashboard.

## Setup

1. In the [dashboard](https://hle.world/dashboard/connections/agents), go to **Connections → Agents → New**
2. Copy the `hle_…` key (a tunnel-scoped key, `hle_` + 32 hex) — it is shown only once in the New Agent dialog. Older `hlea_…` agent tokens keep working; no one needs to re-enrol. <!-- docs-guard: allow hlea-agent-token -->
3. Open the **HLE** panel from the sidebar and paste the key into **Connect →
   Save** (or paste it into **agent_token** on the add-on's **Configuration**
   tab instead)

With the panel, the agent starts as soon as the token is saved — no add-on
restart. A token set in the **agent_token** option wins over one saved in the
panel. Without any token the panel shows **Connect** and the agent stays idle.

When adding endpoints for Home Assistant itself, point them at
`http://homeassistant.local.hass.io:8123` and apply the `trusted_proxies`
prerequisite below.

## Configuration

| Option | Description |
|--------|-------------|
| `agent_token` | Agent token from the dashboard. The panel runs `hle agent run` with it; without any token the agent stays idle and the panel shows **Connect**. |
| `configure_home_assistant_proxy` | Default `true`. On start, set up Home Assistant's reverse-proxy settings (`use_x_forwarded_for` + `trusted_proxies`) in `configuration.yaml` and create a notification to restart Home Assistant. Set to `false` to manage `configuration.yaml` yourself. |

## The panel

Reached from the **HLE** sidebar entry, the panel has four sections:

- **Connect** — paste the agent token and **Save** it to `/data/hle_config.json`
  (mode `0600`). The token is never shown again; only a masked hint is. Shown
  only while no token is set.
- **Status** — the agent's state (running / connected / reconnecting / stopped),
  its public id and version, endpoint count and last connected time, a button to
  restart it, and the last 200 lines of the agent log (auto-refreshing, with keys
  and tokens redacted). When the running agent serves live stats, a **Live** row
  shows request and transfer rates and the active stream count; older agents
  simply omit it.
- **Home Assistant access** — the result of the reverse-proxy check. When setup
  is needed, **Apply** edits `configuration.yaml`; then **Restart Home Assistant**
  calls the Supervisor to apply it. The restart notice clears itself once Home
  Assistant is running the new settings, so a restart from anywhere counts.
  When `http:` is defined through an
  `!include` or a package, the add-on cannot edit it — the panel shows the exact
  snippet to paste.
- **On this Home Assistant** — the started add-ons the agent can reach, with the
  address the agent would use and an **Expose** link to that add-on on the
  dashboard's **Discovered** tab (**Open** once it is exposed).

## Exposing Home Assistant

> **Prerequisite:** Home Assistant blocks requests from reverse proxies by
> default. The add-on sets this up for you unless
> `configure_home_assistant_proxy` is `false`:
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
> spoof `X-Forwarded-For`. The panel edits this block for you; when `http:` comes
> from an `!include` or a package it shows the snippet instead.
>
> This is required by every reverse proxy (Nginx, Traefik, Cloudflare Tunnel,
> etc.) — not specific to HLE.

Then add an endpoint in the dashboard pointing at
`http://homeassistant.local.hass.io:8123` with SSO enabled.

## Exposing Other Services

In the dashboard, add an endpoint and enter the internal URL of the service
(e.g. `http://192.168.1.50:8096`). Choose **SSO** to require visitors to sign
in, or **Open** to allow anyone.

## SSO Access Rules

When an endpoint uses SSO, you can restrict access to specific email addresses
from the dashboard.

## Security

The add-on runs the HLE agent as a child of the panel, which makes outbound
connections to hle.world. The agent token is stored in `/data/hle_config.json`
with owner-only permissions. The panel serves through Home Assistant ingress and
refuses every peer except the Supervisor's ingress proxy. To configure the
reverse proxy, the add-on maps Home Assistant's configuration folder
(`homeassistant_config:rw`) and requests the least Supervisor role that can
restart Core and list add-ons.

## Logs

The agent's log is shown in the panel under **Status**. It is also written to
`/data/logs/agent.log`, and the panel's own output appears at **Settings →
Add-ons → HomeLab Everywhere → Log** in Home Assistant.
