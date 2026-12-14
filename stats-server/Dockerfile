FROM python:3.13-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY scripts/stats.py /app/stats.py
COPY stats-server/server.py stats-server/games.py stats-server/lastfm.py /app/
CMD ["python", "-u", "server.py"]

FROM mcr.microsoft.com/playwright/python:v1.65.3-noble AS lastfm
ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    HOME=/tmp
RUN pip install --break-system-packages playwright==1.65.3 \
    && install -d -o pwuser -g pwuser /card-cache \
    && install -o pwuser -g pwuser -m 0644 /dev/null /card-cache/.keep
WORKDIR /app
COPY stats-server/lastfm_worker.py stats-server/lf_scrape.py stats-server/lf_proxy.py /app/
USER pwuser
CMD ["xvfb-run", "-a", "-s", "-screen 0 1440x900x24 -nolisten tcp", "python", "-u", "lastfm_worker.py"]
