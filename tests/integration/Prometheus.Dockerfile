# Official release/image verified 2026-12-06; no provider or external scrape jobs.
# https://github.com/prometheus/prometheus/releases/tag/v3.16.0
# https://prometheus.io/docs/prometheus/latest/installation/
FROM prom/prometheus:v3.16.0 AS prometheus
FROM idlestop-test
COPY --from=prometheus /bin/prometheus /usr/local/bin/prometheus
COPY --from=prometheus /bin/promtool /usr/local/bin/promtool
COPY docs/prometheus.yml /app/docs/prometheus.yml
COPY docs/prometheus-rules.yml /app/docs/prometheus-rules.yml
CMD ["python", "scripts/verify_prometheus_scrape.py"]
