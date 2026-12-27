FROM python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0 AS builder
WORKDIR /build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev libpq-dev
COPY requirements*.txt ./
ARG REQUIREMENTS=requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements-build.txt \
    && python -m pip install --no-cache-dir --require-hashes --no-build-isolation --no-deps \
        --prefix=/install --ignore-installed -r "$REQUIREMENTS"

FROM python:3.14.11-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /code
COPY --from=builder /install/ /usr/local/
ARG REQUIREMENTS=requirements.txt
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip check \
    && if [ "$REQUIREMENTS" = requirements.txt ]; then python -m pip uninstall -y pip; fi \
    && groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --home-dir /home/app --create-home app

COPY manage.py ./
COPY app/ app/
COPY auth_app/ auth_app/
COPY project/ project/
COPY templates/ templates/
COPY static/ static/
COPY scripts/run-cron-command.py scripts/
RUN chmod -R u=rwX,go=rX app auth_app project scripts templates static manage.py \
    && install -d -o app -g app /code/static_root /code/media /var/log/carbohydratepro
ENV APP_LOG_DIR=/var/log/carbohydratepro
ARG APP_REVISION=local
LABEL org.opencontainers.image.revision=$APP_REVISION

USER app
CMD ["gunicorn", "project.wsgi:application", "--bind=0.0.0.0:8000", "--access-logfile=-", "--error-logfile=-"]
