FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY tests ./tests
COPY scripts ./scripts
RUN pip install --no-cache-dir -e '.[dev]' \
    && groupadd --gid 10001 idlestop \
    && useradd --uid 10001 --gid 10001 --create-home idlestop \
    && chown -R 10001:10001 /app
USER 10001:10001
ENV IDLESTOP_HOME=/tmp/idlestop-container
CMD ["python", "-m", "pytest", "-q"]
