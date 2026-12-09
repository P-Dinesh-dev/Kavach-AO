# Live agent desktop: Xvfb + fluxbox + x11vnc/noVNC + headed Chromium served by `playwright run-server`.
# Built once as kavach-desktop; compose runs desktop1..desktop3 from it. See infra/README.md.
#
# Base image is already cached on the remote Docker host. Keep Playwright at 1.50.0: the Python
# client in pyproject.toml is pinned to the same version, and the browser build must match.
FROM mcr.microsoft.com/playwright:v1.50.0-noble

ENV DEBIAN_FRONTEND=noninteractive \
    DISPLAY=:99 \
    SCREEN_GEOMETRY=1366x768x24 \
    PLAYWRIGHT_PORT=3000 \
    VNC_PORT=5900 \
    NOVNC_PORT=6080

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      xvfb fluxbox x11vnc novnc websockify curl procps fonts-noto-core \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g playwright@1.50.0 \
 && npm cache clean --force \
 && mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix

COPY entrypoint.sh healthcheck.sh /usr/local/bin/
RUN chmod 0755 /usr/local/bin/entrypoint.sh /usr/local/bin/healthcheck.sh

# Non-root. The base image already has this user.
USER pwuser
WORKDIR /home/pwuser

# 3000 = Playwright ws (clients connect here), 6080 = noVNC (view-only). 5900 stays inside the container.
EXPOSE 3000 6080

HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=3 \
  CMD ["/usr/local/bin/healthcheck.sh"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
