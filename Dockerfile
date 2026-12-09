FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MAAG_DB=/data/maag.db \
    PORT=8000

WORKDIR /maag

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY eval ./eval
COPY tests ./tests

# The SQLite file lives in a volume; the app creates and seeds it on first start.
VOLUME ["/data"]
EXPOSE 8000

# PORT is 8000 for docker compose; hosts like Render set their own.
# --proxy-headers: behind a host's HTTPS proxy, the app sees https and marks
# the sign-in cookie Secure.
CMD ["sh", "-c", "exec uvicorn --factory app.main:create_app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
