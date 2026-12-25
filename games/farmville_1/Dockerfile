FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TMPDIR=/tmp \
    HOST=0.0.0.0 \
    PORT=5057

RUN addgroup --system --gid 10001 arcade && \
    adduser --system --uid 10001 --ingroup arcade --no-create-home arcade

WORKDIR /app

COPY packages/cloud-save-py /packages/cloud-save-py
COPY games/farmville_1/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir \
    /packages/cloud-save-py \
    -r /app/requirements.txt \
    "psycopg[binary]>=3.2" \
    "gunicorn>=22.0" && \
    rm -rf /packages/cloud-save-py

# Root-owned, world-readable runtime files for read-only container execution
# (assets/, embeds/, xml/, assethash/ remain optional when STATIC_ASSETS_BASE_URL points at R2
#  or when mounted read-only as Docker volumes)
COPY games/farmville_1 /app

USER arcade

EXPOSE 5057

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; port = os.environ.get('PORT', '5057'); urllib.request.urlopen(f'http://127.0.0.1:{port}/healthz', timeout=5).read()"

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 60 --worker-tmp-dir /tmp --chdir /app --access-logfile - --error-logfile - wsgi:app"]
