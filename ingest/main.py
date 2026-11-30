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

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

DEFAULT_LOOKBACK = timedelta(hours=48)
EIA_URL = "https://api.eia.gov/v2/electricity/rto/region-data/data/"
EIA_MAX_ROWS = 5000  # hard cap per request, per EIA API v2 docs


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


class EiaError(RuntimeError):
    """EIA request failed. Messages never include the URL, which carries the API key."""


def make_session() -> requests.Session:
    """Session that retries rate limits and server errors with exponential backoff.

    raise_on_status=False hands the final response back to fetch_eia instead of
    raising urllib3's RetryError, whose message would include the keyed URL.
    """
    retry = Retry(
        total=5,
        backoff_factor=2,  # 2, 4, 8, 16, 32 s; EIA suspends keys that hammer it
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET"],
        raise_on_status=False,
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


def fetch_eia(
    window: Window,
    api_key: str,
    session: requests.Session | None = None,
    page_size: int = EIA_MAX_ROWS,
) -> list[dict]:
    """Fetch every row for the window from the EIA API v2, paging with offset/length."""
    session = session or make_session()
    base = {
        "api_key": api_key,
        "frequency": "hourly",
        "data[0]": "value",
        "start": f"{window.start:%Y-%m-%dT%H}",
        "end": f"{window.end - timedelta(hours=1):%Y-%m-%dT%H}",  # EIA end is inclusive
        # A total order makes offset paging stable between requests.
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "sort[1][column]": "respondent",
        "sort[1][direction]": "asc",
        "sort[2][column]": "type",
        "sort[2][direction]": "asc",
        "length": page_size,
    }
    rows: list[dict] = []
    while True:
        try:
            resp = session.get(EIA_URL, params={**base, "offset": len(rows)}, timeout=60)
        except requests.RequestException as exc:
            raise EiaError(
                f"EIA request failed ({type(exc).__name__}) at offset {len(rows)}"
            ) from None
        if resp.status_code >= 400:
            raise EiaError(f"EIA API returned HTTP {resp.status_code} at offset {len(rows)}")

        body = resp.json()["response"]
        page = body["data"]
        rows.extend(page)
        if not page or len(rows) >= int(body["total"]):
            return rows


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
