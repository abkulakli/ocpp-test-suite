# ocpp-test in a container.
#
#   docker build -t ocpp-test-suite:dev .                  # the image to run by hand (non-root)
#   docker build --target action -t ocpp-test-suite:action .   # the GitHub Action image
#
# The last stage is the default, so a plain `docker build` gives the non-root command line image.

FROM python:3.13-slim AS base
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# Trigger hooks are shell commands that usually call a CSMS admin API with curl, so the image
# carries curl and the CA bundle it needs for HTTPS.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /src
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip install . && rm -rf /src

# GitHub runs a Docker action as root: the workspace it mounts belongs to the runner user, so
# a non-root user could not write the reports. This image adds only the entrypoint that turns
# action inputs into command line flags.
FROM base AS action
COPY docker/action-entrypoint.sh /usr/local/bin/ocpp-test-action
RUN chmod 0755 /usr/local/bin/ocpp-test-action
ENTRYPOINT ["/usr/local/bin/ocpp-test-action"]

FROM base AS cli
RUN useradd --create-home --uid 10001 ocpp
USER ocpp
WORKDIR /work
ENTRYPOINT ["ocpp-test"]
