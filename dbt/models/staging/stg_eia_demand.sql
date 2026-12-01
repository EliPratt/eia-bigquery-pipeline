-- One row per raw row: types fixed, local time added, nothing dropped.
-- Dedupe lives in fct_hourly_demand, not here. raw.eia_demand requires a
-- _window_start filter, and a plain projection like this lets the caller's
-- filter reach raw's partitions. A ROW_NUMBER dedupe here would block that.

select
    raw.respondent as region,
    raw.type as series,
    timestamp(parse_datetime('%Y-%m-%dT%H', raw.period), 'UTC') as period_utc,
    datetime(timestamp(parse_datetime('%Y-%m-%dT%H', raw.period), 'UTC'), regions.time_zone) as period_local,
    cast(raw.value as float64) as value_mwh,
    raw._window_start,
    raw._ingested_at,
    raw._source_uri
from {{ source('raw', 'eia_demand') }} as raw
left join {{ ref('eia_regions') }} as regions
    on raw.respondent = regions.region
