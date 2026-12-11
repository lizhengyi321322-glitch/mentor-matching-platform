FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 yanlu \
    && useradd --uid 10001 --gid 10001 --no-create-home yanlu \
    && mkdir /data /backups && chown yanlu:yanlu /data /backups
COPY --chown=yanlu:yanlu app.py demo_access.py serve.py seed.json ./
COPY --chown=yanlu:yanlu templates ./templates
COPY --chown=yanlu:yanlu static ./static
COPY --chown=yanlu:yanlu scripts/backup_demo.py ./scripts/backup_demo.py
USER yanlu
ENV HOST=0.0.0.0 PORT=3000 YANLU_INSTANCE_PATH=/data YANLU_DATABASE=/data/yanlu.sqlite3
EXPOSE 3000
CMD ["python", "serve.py"]
