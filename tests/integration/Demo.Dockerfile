# Official VHS v2.0.0; no browser/desktop automation or AI-generated terminal image.
# https://github.com/charmbracelet/vhs/releases/tag/v2.0.0
FROM ghcr.io/charmbracelet/vhs:v2.0.0@sha256:7aeb3b71e4bb872e0177b6945a622c252ee9ced46b7a0007ede1b96c557799ca
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir . \
    && mkdir -p /record/docs && chown -R 10001:10001 /record
COPY docs/demo.tape /record/docs/demo.tape
ENV PATH="/opt/venv/bin:${PATH}" HOME=/tmp
USER 10001:10001
WORKDIR /record
CMD ["docs/demo.tape"]
