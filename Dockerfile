ARG PYTHON_BASE=python:3.12.16-alpine3.25@sha256:bc21b0346f531d55bcf3759f1f03df668fa0f0ba6bb1f5fa50f395f9dd680ea7
FROM ${PYTHON_BASE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TZ=Asia/Seoul
RUN if command -v apt-get >/dev/null 2>&1; then \
      apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*; \
    elif command -v apk >/dev/null 2>&1; then \
      apk upgrade --no-cache; \
    else \
      echo "Unsupported package manager" >&2; exit 1; \
    fi
WORKDIR /srv/blogpilot
RUN if command -v groupadd >/dev/null 2>&1; then \
      groupadd --system app && useradd --system --gid app --home-dir /srv/blogpilot app; \
    else \
      addgroup -S app && adduser -S -u 999 -G app -h /srv/blogpilot app; \
    fi && mkdir -p /srv/blogpilot/data && chown -R app:app /srv/blogpilot
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir --upgrade pip==26.3.1 setuptools==84.1.0 && \
    python -m pip install --no-cache-dir -r requirements.lock && \
    python -m pip check && \
    python -m pip uninstall -y pip setuptools
COPY --chown=app:app app ./app
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app alembic.ini ./
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
