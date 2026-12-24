FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS python

FROM python AS build
ARG SOURCE_DATE_EPOCH=0
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHON_DOTENV_DISABLED=1
WORKDIR /app
COPY requirements.lock /tmp/requirements.lock
RUN python -m venv --without-pip /opt/venv \
    && /usr/local/bin/python -m pip --python /opt/venv install --no-cache-dir --require-hashes \
        --only-binary=:all: -r /tmp/requirements.lock \
    && /usr/local/bin/python -m pip --python /opt/venv check
COPY backend/apps/ /app/apps/
COPY deploy/static_build.py /app/static_build.py
RUN python -m django collectstatic --settings=static_build --noinput

FROM python AS runtime
ARG SOURCE_DATE_EPOCH=0
ARG IMAGE_CREATED=1970-01-01T00:00:00Z
ARG IMAGE_VERSION=development
ARG VCS_REF
LABEL org.opencontainers.image.title="Clarus" \
      org.opencontainers.image.source="https://github.com/Mendoncin/clarus" \
      org.opencontainers.image.version="$IMAGE_VERSION" \
      org.opencontainers.image.created="$IMAGE_CREATED" \
      org.clarus.capture-contract="clarus.capture-source/bk-024/7" \
      org.opencontainers.image.revision="$VCS_REF"
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHON_DOTENV_DISABLED=1 \
    STATIC_ROOT=/app/staticfiles \
    DJANGO_SETTINGS_MODULE=config.settings.production
WORKDIR /app
RUN test -n "$VCS_REF" \
    && python -m pip uninstall --yes pip \
    && groupadd --gid 10001 clarus \
    && useradd --uid 10001 --gid 10001 --no-create-home clarus \
    && install -d -o 10001 -g 10001 /var/lib/clarus/media
COPY --from=build /opt/venv/ /opt/venv/
COPY --from=build /app/apps/ /app/apps/
COPY --from=build /app/staticfiles/ /app/staticfiles/
COPY backend/config/ /app/config/
COPY backend/manage.py /app/manage.py
COPY deploy/gunicorn.conf.py /app/gunicorn.conf.py
COPY deploy/bk024-p4/reconcile_periodic.py deploy/bk024-p4/worker_supervisor.py /opt/clarus/
USER 10001:10001
EXPOSE 8000
STOPSIGNAL SIGTERM
CMD ["gunicorn", "--config", "/app/gunicorn.conf.py", "config.wsgi:application"]
