#!/usr/bin/with-contenv bashio

export HLE_DATA_DIR="/data"
mkdir -p /data/logs

# The panel is the add-on's main process. It serves the ingress UI and
# supervises `hle agent run`: the agent token comes from the `agent_token`
# option (Configuration tab) or from the token saved in the panel
# (/data/hle_config.json); the option wins.
AGENT_TOKEN="$(bashio::config 'agent_token')"
if [ -n "${AGENT_TOKEN}" ] && [ "${AGENT_TOKEN}" != "null" ]; then
    export HLE_AGENT_TOKEN="${AGENT_TOKEN}"
fi

# Set up Home Assistant's reverse-proxy settings on start unless disabled.
export HLE_CONFIGURE_HA_PROXY="$(bashio::config 'configure_home_assistant_proxy')"

bashio::log.info "Starting the HLE panel — set up the agent at the HLE sidebar panel or in Configuration."
# Listen on the hassio network because ingress connects over it; the panel
# refuses every peer except the Supervisor's ingress proxy. Proxy headers are
# ignored so a forwarded-for header cannot impersonate that address.
exec python3 -m uvicorn panel.main:app \
    --host 0.0.0.0 \
    --port 8099 \
    --app-dir /app \
    --no-proxy-headers
