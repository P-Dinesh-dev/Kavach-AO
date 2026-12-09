# Fictional college replica for Kavach detection tests. Stdlib only, no pip installs.
FROM python:3.13-slim

RUN useradd --create-home --uid 1000 lab
WORKDIR /app
COPY server.py /app/server.py

USER lab
ENV LAB_PORT=8088
EXPOSE 8088

HEALTHCHECK --interval=20s --timeout=4s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8088/robots.txt', timeout=3)"]

CMD ["python", "-u", "/app/server.py"]
