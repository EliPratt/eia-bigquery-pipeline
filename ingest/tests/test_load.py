"""Record shaping and the GCS -> BigQuery load, against a fake BigQuery client."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from google.cloud import bigquery

from main import RAW_TABLE, load_raw, resolve_window, to_records

WINDOW = resolve_window("2024-01-01T00", "2024-01-03T00")
URI = "gs://proj-grid-raw/raw/eia/dt=2024-01-01/20240101T00_20240103T00.json"
INGESTED = datetime(2024, 1, 3, 0, 20, tzinfo=UTC)

EIA_ROW = {
    "period": "2024-01-01T05",
    "respondent": "ERCO",
    "respondent-name": "Electric Reliability Council of Texas, Inc.",
    "type": "D",
    "type-name": "Demand",
    "value": "41234",
    "value-units": "megawatthours",
}


# --- to_records ---------------------------------------------------------------


def test_renames_hyphenated_fields_for_bigquery():
    [rec] = to_records([EIA_ROW], WINDOW, URI, INGESTED)
    assert rec["respondent_name"] == "Electric Reliability Council of Texas, Inc."
    assert rec["type_name"] == "Demand"
    assert rec["value_units"] == "megawatthours"
    assert not any("-" in k for k in rec)


def test_keeps_values_exactly_as_eia_sent_them():
    rows = [EIA_ROW, {**EIA_ROW, "value": None}]
    recs = to_records(rows, WINDOW, URI, INGESTED)
    assert recs[0]["value"] == "41234"  # string, cast later in staging
    assert recs[1]["value"] is None


def test_stamps_lineage_columns_on_every_record():
    recs = to_records([EIA_ROW, EIA_ROW], WINDOW, URI, INGESTED)
    for rec in recs:
        assert rec["_window_start"] == "2024-01-01T00:00:00+00:00"
        assert rec["_source_uri"] == URI
        assert rec["_ingested_at"] == "2024-01-03T00:20:00+00:00"


# --- load_raw -------------------------------------------------------------------


class FakeJob:
    def __init__(self, log: list[str], name: str, output_rows: int | None = None):
        self.log, self.name, self.output_rows = log, name, output_rows

    def result(self):
        self.log.append(f"{self.name} done")
        return self


class FakeBigQuery:
    def __init__(self, rows_loaded: int = 0):
        self.log: list[str] = []
        self.rows_loaded = rows_loaded
        self.query_sql = self.query_config = self.load_args = None

    def query(self, sql, job_config=None):
        self.log.append("delete started")
        self.query_sql, self.query_config = sql, job_config
        return FakeJob(self.log, "delete")

    def load_table_from_uri(self, uri, table, job_config=None):
        self.log.append("load started")
        self.load_args = (uri, table, job_config)
        return FakeJob(self.log, "load", self.rows_loaded)


def params(config: bigquery.QueryJobConfig) -> dict:
    return {p.name: p.value for p in config.query_parameters}


def test_removes_rows_from_an_earlier_load_of_the_same_file_first():
    bq = FakeBigQuery()
    load_raw(bq, WINDOW, URI)
    assert bq.log == ["delete started", "delete done", "load started", "load done"]
    assert "DELETE" in bq.query_sql.upper()
    assert params(bq.query_config)["uri"] == URI


def test_delete_is_scoped_to_one_partition():
    bq = FakeBigQuery()
    load_raw(bq, WINDOW, URI)
    # Every row of a file shares _window_start, the partitioning column, so an
    # exact match prunes to one partition and satisfies require_partition_filter.
    assert params(bq.query_config)["window_start"] == WINDOW.start
    assert "_window_start = @window_start" in bq.query_sql


def test_appends_the_file_as_ndjson_using_the_table_schema():
    bq = FakeBigQuery()
    load_raw(bq, WINDOW, URI)
    uri, table, config = bq.load_args
    assert uri == URI
    assert table == RAW_TABLE
    assert config.source_format == bigquery.SourceFormat.NEWLINE_DELIMITED_JSON
    assert config.write_disposition == bigquery.WriteDisposition.WRITE_APPEND
    assert not config.autodetect
    assert not config.ignore_unknown_values  # a new EIA field should fail loudly


def test_returns_rows_loaded():
    assert load_raw(FakeBigQuery(rows_loaded=11520), WINDOW, URI) == 11520


def test_records_match_the_terraform_table_schema():
    # Python shapes the rows, Terraform owns the schema; this keeps them in step.
    schema_path = Path(__file__).parents[2] / "terraform" / "schemas" / "eia_demand.json"
    columns = {c["name"] for c in json.loads(schema_path.read_text())}
    [rec] = to_records([EIA_ROW], WINDOW, URI, INGESTED)
    assert set(rec) == columns
