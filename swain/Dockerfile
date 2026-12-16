FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    HIVE_N=8 \
    HIVE_SCENARIO=mixed \
    HIVE_SEED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY hive ./hive
COPY configs ./configs
COPY web ./web

EXPOSE 8090
HEALTHCHECK --interval=15s --timeout=5s --retries=8 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/health')"

CMD ["python", "-m", "hive.cli", "serve", "--host", "0.0.0.0", "--port", "8090"]
