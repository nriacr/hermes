FROM debian:bookworm-slim
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium chromium-sandbox ca-certificates fonts-liberation fonts-dejavu-core \
    xvfb x11vnc openbox novnc websockify nginx supervisor dbus-x11 x11-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 1000 --create-home browser
RUN apt-get update && apt-get install -y --no-install-recommends python3-websocket \
    && rm -rf /var/lib/apt/lists/*
COPY cart_bridge.py /cart_bridge.py
COPY nginx.conf /etc/nginx/nginx.conf
COPY supervisord.conf /etc/supervisor/browser.conf
COPY index.html /usr/share/novnc/index.html
COPY run.sh /run.sh
COPY browser.sh /browser.sh
RUN chmod 755 /run.sh /browser.sh
CMD ["/run.sh"]
