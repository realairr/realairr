# oficjalny obraz Playwrighta: Chromium (build 1255) + libki, jest tez na arm64
FROM mcr.microsoft.com/playwright/python:v1.65.3-noble
ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# sam obraz ma tylko przegladarki; pakiet python instalujemy w wersji zgodnej z buildem
RUN pip install --break-system-packages playwright==1.65.3
COPY start.sh /usr/local/bin/start.sh
RUN chmod +x /usr/local/bin/start.sh
WORKDIR /app
CMD ["/usr/local/bin/start.sh"]
