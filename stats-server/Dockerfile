FROM python:3.13-slim AS api
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY scripts/stats.py /app/stats.py
COPY stats-server/server.py stats-server/games.py stats-server/music.py /app/
CMD ["python", "-u", "server.py"]
