FROM python:3.14.11-slim-trixie@sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0

WORKDIR /app

ENV PORT=80 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TMPDIR=/dev/shm

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --no-compile --only-binary=:all: -r requirements.txt \
    && python -m pip check \
    && python -m pip uninstall --yes pip

COPY config.py deploylab.py experiments.py observability.py routes.py runtime.py ./
COPY static/ ./static/
COPY templates/ ./templates/

ARG APP_VERSION
ARG GIT_SHA
ARG BUILD_TIME
ENV APP_VERSION=${APP_VERSION} \
    GIT_SHA=${GIT_SHA} \
    BUILD_TIME=${BUILD_TIME}
LABEL org.opencontainers.image.title="DeployLab" \
      org.opencontainers.image.source="https://github.com/SwapnajXD/DeployLab" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.created="${BUILD_TIME}"

USER 10001:10001
EXPOSE 80 3000
STOPSIGNAL SIGTERM
CMD ["python", "-m", "deploylab"]
