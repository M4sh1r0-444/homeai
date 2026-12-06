FROM python:3.12.5-slim@sha256:c24c34b502635f1f7c4e99dc09a2cbd85d480b7dcfd077198c6b5af138906390
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONUTF8=1
ENV RUFF_CACHE_DIR=/tmp/ruff_cache PYTEST_ADDOPTS="-o cache_dir=/tmp/pytest_cache"
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock && pip check
COPY . .
RUN groupadd --gid 10001 homeai && useradd --uid 10001 --gid homeai --no-create-home homeai
USER homeai
EXPOSE 8000
CMD ["sh", "-c", "python -m scripts.migrate && python -m scripts.init_accounts && exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 --ws-ping-interval 15 --ws-ping-timeout 30 --proxy-headers --forwarded-allow-ips '*' --no-access-log"]
