ARG BUILD_FROM
FROM $BUILD_FROM

# The HA builder passes its build arg so the panel can report the version even
# when the Supervisor is unreachable.
ARG BUILD_VERSION
ENV HLE_ADDON_VERSION=$BUILD_VERSION

# The panel reports the installed client version, which importlib.metadata reads
# from hle-client's metadata, so keep that dist-info while dropping the rest.
RUN pip3 install --no-cache-dir \
        hle-client==2612.6 \
        fastapi \
        httpx \
        uvicorn \
    && find /usr/lib/python3* /usr/local/lib/python3* -type d -name "*.dist-info" \
        ! -name "hle_client-*.dist-info" -exec rm -rf {} + 2>/dev/null; \
       find /usr/lib/python3* /usr/local/lib/python3* -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null; true

# Tell `hle` it runs as the add-on (updates come from the Supervisor) without
# relying on the Supervisor token.
ENV HLE_INSTALL_METHOD=ha-addon

COPY panel/ /app/panel/
COPY run.sh /run.sh
RUN chmod +x /run.sh && mkdir -p /data/logs

CMD ["/run.sh"]
