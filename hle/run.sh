#!/usr/bin/with-contenv bashio

export HLE_DATA_DIR="/data"
mkdir -p /data/logs

# The add-on is agent-only: every endpoint is declared in the hle.world
# dashboard rather than in this add-on. The agent token comes from the
# `agent_token` option (Configuration tab) or, for older installs, from
# `agent_token` in /data/hle_config.json.
AGENT_TOKEN="$(bashio::config 'agent_token')"
if bashio::var.is_empty "${AGENT_TOKEN}" || [ "${AGENT_TOKEN}" = "null" ]; then
    AGENT_TOKEN=""
    if [ -f /data/hle_config.json ]; then
        AGENT_TOKEN=$(python3 -c "import json; print(json.load(open('/data/hle_config.json')).get('agent_token',''))" 2>/dev/null || echo "")
    fi
fi

if [ -n "${AGENT_TOKEN}" ]; then
    export HLE_AGENT_TOKEN="${AGENT_TOKEN}"
    bashio::log.info "Starting HLE agent — endpoints are managed from the dashboard."
    # The Supervisor restarts the add-on if this exits, so no local supervisor.
    exec hle agent run
fi

# No token. The previous local mode was removed, so there is nothing local to
# start — a leftover key in /data/hle_config.json is deliberately ignored. Log
# the setup steps, then sleep forever: exiting would make the Supervisor
# restart-loop.
bashio::log.error "No agent token configured — the HLE add-on has nothing to run."
bashio::log.error "Create an agent: https://hle.world/dashboard/connections/agents → New, then copy its token."
bashio::log.error "Paste the token into this add-on's Configuration → agent_token and restart."
bashio::log.error "Waiting; no endpoints are served until a token is set."

exec sleep infinity
