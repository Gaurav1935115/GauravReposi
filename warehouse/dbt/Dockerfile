# Runs `dbt build` (models + tests) as the mos-dbt Cloud Run job. Credentials: the job's service
# account via Application Default Credentials; no keys in the image.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 DBT_SEND_ANONYMOUS_USAGE_STATS=false \
    DBT_PROFILES_DIR=/app DBT_PROJECT_DIR=/app
RUN pip install "dbt-core>=1.12,<1.13" "dbt-bigquery>=1.12,<1.13"
WORKDIR /app
COPY . .
RUN useradd --uid 10001 dbt && chown -R dbt /app
USER dbt
ENTRYPOINT ["dbt"]
CMD ["build"]
