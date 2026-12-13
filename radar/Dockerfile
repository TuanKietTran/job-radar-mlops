# Independent build context: docker build -t project-radar radar/
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    RADAR_DB=/data/radar.db \
    LLM_PROVIDER=model \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-vie poppler-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build/radar
COPY . .
RUN pip install --no-cache-dir '.[browser]' \
    && python -m playwright install --with-deps chromium \
    && chmod -R a+rX /ms-playwright \
    && useradd --create-home --uid 10001 radar \
    && mkdir -p /data /app && chown -R radar:radar /data /app \
    && rm -rf /build/radar
WORKDIR /app
USER radar
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5)"
CMD ["python", "-m", "radar", "serve", "--host", "0.0.0.0", "--port", "8000"]
