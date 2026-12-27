FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    CRICTRADER_HEADLESS=1 \
    CRICTRADER_DATA_DIR=/data \
    PORT=5001

WORKDIR /app
COPY backend/requirements.txt /tmp/requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --upgrade pip \
    && python -m pip install -r /tmp/requirements.txt \
    && python -m playwright install --with-deps chromium

COPY backend /app/backend
RUN mkdir -p /data

EXPOSE 5001
CMD ["python", "/app/backend/app.py"]
