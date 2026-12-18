FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 COUNTERPOINT_DATA=/data PORT=8780
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY counterpoint ./counterpoint
RUN pip install --no-cache-dir . && useradd -r -u 1000 counterpoint && mkdir -p /data && chown counterpoint /data
USER counterpoint
VOLUME /data
EXPOSE 8780
HEALTHCHECK --interval=60s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8780/api/status')"
CMD ["counterpoint"]
