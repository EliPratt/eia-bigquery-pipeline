"""Cloud Run job: pull one time window of EIA hourly demand and land it in GCS.

The same entry point serves hourly runs (no args: the trailing 48 hours) and
backfills (explicit --start/--end). Object names depend only on the window, so
re-running a window overwrites its file instead of duplicating it.

Env vars:
    EIA_API_KEY   injected from Secret Manager (eia-api-key) by Cloud Run
    RAW_BUCKET    GCS bucket name (terraform output raw_bucket)
"""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

DEFAULT_LOOKBACK = timedelta(hours=48)
EIA_ROUTE = "electricity/rto/region-data"


@dataclass(frozen=True)
class Window:
    start: datetime  # inclusive, UTC, on the hour
    end: datetime  # exclusive, UTC, on the hour

    def object_path(self) -> str:
        return f"raw/eia/dt={self.start:%Y-%m-%d}/{self.start:%Y%m%dT%H}_{self.end:%Y%m%dT%H}.json"


def floor_hour(ts: datetime) -> datetime:
    return ts.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def parse_hour(value: str) -> datetime:
    """Parse 'YYYY-MM-DDTHH' or any ISO timestamp; naive values are treated as UTC."""
    ts = datetime.fromisoformat(value)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return floor_hour(ts)


def resolve_window(start: str | None, end: str | None, now: datetime | None = None) -> Window:
    end_ts = parse_hour(end) if end else floor_hour(now or datetime.now(UTC))
    start_ts = parse_hour(start) if start else end_ts - DEFAULT_LOOKBACK
    if start_ts >= end_ts:
        raise ValueError(f"start {start_ts:%Y-%m-%dT%H} must be before end {end_ts:%Y-%m-%dT%H}")
    return Window(start_ts, end_ts)


def fetch_eia(window: Window, api_key: str) -> list[dict]:
    """Fetch all demand rows for the window from the EIA API v2, following pagination.

    Phase 2: implement with requests against
    https://api.eia.gov/v2/{EIA_ROUTE}/data/ using frequency=hourly,
    data[]=value, start/end in YYYY-MM-DDTHH, and offset/length paging.
    """
    raise NotImplementedError("EIA fetch is built in phase 2")


def write_raw(bucket_name: str, window: Window, rows: list[dict]) -> str:
    from google.cloud import storage  # imported here so tests don't need GCP libs

    blob = storage.Client().bucket(bucket_name).blob(window.object_path())
    blob.upload_from_string(
        "\n".join(json.dumps(r) for r in rows),  # newline-delimited JSON for bq load
        content_type="application/x-ndjson",
    )
    return f"gs://{bucket_name}/{blob.name}"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", help="Window start, UTC, e.g. 2024-01-01T00")
    parser.add_argument("--end", help="Window end (exclusive), UTC. Default: current hour")
    parser.add_argument("--dry-run", action="store_true", help="Print the window and path only")
    args = parser.parse_args(argv)

    window = resolve_window(args.start, args.end)
    if args.dry_run:
        print(f"window {window.start:%Y-%m-%dT%H} -> {window.end:%Y-%m-%dT%H}")
        print(f"would write {window.object_path()}")
        return

    rows = fetch_eia(window, os.environ["EIA_API_KEY"])
    uri = write_raw(os.environ["RAW_BUCKET"], window, rows)
    print(f"wrote {len(rows)} rows to {uri}")


if __name__ == "__main__":
    main()
