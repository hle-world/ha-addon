ARG BUILD_FROM
FROM $BUILD_FROM

RUN pip3 install --no-cache-dir \
        hle-client==2612.3 \
        fastapi \
        uvicorn \
    && find /usr/lib/python3* /usr/local/lib/python3* -type d -name "*.dist-info" -exec rm -rf {} + 2>/dev/null; \
       find /usr/lib/python3* /usr/local/lib/python3* -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null; true

# Tell `hle` it runs as the add-on (updates come from the Supervisor) without
# relying on the Supervisor token.
ENV HLE_INSTALL_METHOD=ha-addon

COPY panel/ /app/panel/
COPY run.sh /run.sh
RUN chmod +x /run.sh && mkdir -p /data/logs

CMD ["/run.sh"]
