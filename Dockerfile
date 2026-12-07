FROM python:3.12-slim

WORKDIR /app

RUN groupadd -g 10001 backupguard && useradd -u 10001 -g backupguard -M backupguard && mkdir -p /data && chown 10001:10001 /data

COPY app.py .
COPY source/ source/

ENV DATA_DIR=/data
ENV SOURCE_DIR=/app/source
ENV HOST=0.0.0.0
ENV PORT=8080
ENV BACKUP_INTERVAL_SECONDS=300
ENV PYTHONDONTWRITEBYTECODE=1

USER 10001:10001

EXPOSE 8080

HEALTHCHECK --interval=15s --timeout=3s --start-period=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=2)"

CMD ["python", "-u", "app.py"]