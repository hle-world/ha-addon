# HomeLab Everywhere — Home Assistant Add-on

Expose Home Assistant and other homelab services to the internet via [HLE](https://hle.world) tunnels, with built-in SSO. This add-on runs the HLE agent, so every endpoint is managed from the [hle.world dashboard](https://hle.world/dashboard).

## Installation

[![Add repository to my Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fhle-world%2Fha-addon)

Or manually:

1. Go to **Settings → Add-ons → Add-on Store → ⋮ → Repositories**
2. Add `https://github.com/hle-world/ha-addon`
3. Install **HomeLab Everywhere**
4. Create an agent in the [dashboard](https://hle.world/dashboard/connections/agents) under **Connections → Agents → New** and copy its token
5. Open the **HLE** panel from the sidebar and paste the token into **Connect → Save** (or paste it into the add-on **Configuration** tab as **agent_token** and start the add-on)

The add-on also configures Home Assistant's reverse-proxy settings on start; the
panel shows the status and offers to restart Home Assistant when needed.

For detailed setup with screenshots, see the [full guide on hle.world/docs](https://hle.world/docs/integrations/home-assistant/).

## Features

- Expose Home Assistant itself with one click
- Add tunnels for any service on your homelab (by URL)
- Manage SSO allow-lists per tunnel
- Per-tunnel start/stop controls
- Create webhook tunnels to receive callbacks from GitHub, Stripe, and other services
- Manage everything from the hle.world dashboard
