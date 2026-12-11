"""Where validated connector rows land (decision D2: raw_* datasets in BigQuery).

Raw tables are append-only; dbt staging models deduplicate on (id, updated_at).
"""

import json
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Protocol


class Sink(Protocol):
    def write(
        self, *, brand_slug: str, source: str, stream: str, rows: list[dict[str, Any]], sync_run_id: str
    ) -> int: ...


def _envelope(rows: list[dict[str, Any]], brand_slug: str, sync_run_id: str) -> list[dict[str, Any]]:
    now = datetime.now(UTC).isoformat()
    return [
        {
            "_brand": brand_slug,
            "_sync_run_id": sync_run_id,
            "_ingested_at": now,
            "id": r.get("id"),
            "updated_at": r.get("updated_at"),
            # A JSON object, not a string: load_table_from_json serialises the row, and a pre-encoded
            # string would land in the JSON column as a JSON *string* (fixed 2026-12-11; dbt staging
            # models still accept the older string-encoded rows).
            "payload": json.loads(json.dumps(r, default=str)),
        }
        for r in rows
    ]


class MemorySink:
    """Test/dev sink. Data written here is never shown as live data."""

    def __init__(self) -> None:
        self.tables: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def write(
        self, *, brand_slug: str, source: str, stream: str, rows: list[dict[str, Any]], sync_run_id: str
    ) -> int:
        self.tables[f"raw_{source}.{stream}"].extend(_envelope(rows, brand_slug, sync_run_id))
        return len(rows)


class BigQuerySink:  # pragma: no cover - exercised in staging against a real project
    """Batch load jobs (free ingestion) into `<project>.raw_<source>.<stream>`,
    partitioned by `_ingested_at`."""

    def __init__(self, project: str, location: str) -> None:
        from google.cloud import bigquery

        self._bq = bigquery
        self.client = bigquery.Client(project=project, location=location)
        self.project = project
        self.location = location
        self._datasets: set[str] = set()

    def _ensure_dataset(self, dataset_id: str) -> None:
        """raw_* datasets normally come from Terraform; this covers a new source before infra catches up."""
        if dataset_id in self._datasets:
            return
        ds = self._bq.Dataset(f"{self.project}.{dataset_id}")
        ds.location = self.location
        ds.labels = {"app": "marketing-os", "layer": "raw"}
        self.client.create_dataset(ds, exists_ok=True)
        self._datasets.add(dataset_id)

    def write(
        self, *, brand_slug: str, source: str, stream: str, rows: list[dict[str, Any]], sync_run_id: str
    ) -> int:
        if not rows:
            return 0
        bq = self._bq
        self._ensure_dataset(f"raw_{source}")
        table = f"{self.project}.raw_{source}.{stream}"
        job_config = bq.LoadJobConfig(
            source_format=bq.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=bq.WriteDisposition.WRITE_APPEND,
            time_partitioning=bq.TimePartitioning(field="_ingested_at"),
            schema=[
                bq.SchemaField("_brand", "STRING", mode="REQUIRED"),
                bq.SchemaField("_sync_run_id", "STRING", mode="REQUIRED"),
                bq.SchemaField("_ingested_at", "TIMESTAMP", mode="REQUIRED"),
                bq.SchemaField("id", "STRING"),
                bq.SchemaField("updated_at", "TIMESTAMP"),
                bq.SchemaField("payload", "JSON"),
            ],
        )
        job = self.client.load_table_from_json(
            _envelope(rows, brand_slug, sync_run_id), table, job_config=job_config
        )
        job.result()
        return len(rows)
