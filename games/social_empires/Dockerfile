FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=5055

WORKDIR /app

COPY packages/cloud-save-py /packages/cloud-save-py
COPY games/social_empires/requirements.txt /app/requirements.txt

RUN pip install --no-cache-dir \
    /packages/cloud-save-py \
    -r /app/requirements.txt \
    "psycopg[binary]>=3.2" \
    "gunicorn>=22.0"

COPY games/social_empires /app

EXPOSE 5055

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 60 wsgi:app"]
