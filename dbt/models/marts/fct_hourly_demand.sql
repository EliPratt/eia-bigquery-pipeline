{#
  Region x hour, latest revision of each series.

  Each run re-reads the last `lookback_days` of ingest windows, keeps the newest
  pull of each (region, series, hour), pivots the series to columns and MERGEs
  on (region, period_utc). Re-running with no new loads rewrites the same values.

  The incremental predicate limits the MERGE to recent target partitions. It
  takes one extra day so it always covers the source rows even if the two
  current_timestamp() calls land on either side of midnight.

  Windows loaded more than lookback_days ago (backfills, manual reruns of old
  windows) are not picked up incrementally. After one, run with --full-refresh.
#}

{%- set lookback_days = var('lookback_days') | int -%}

{{ config(
    materialized='incremental',
    incremental_strategy='merge',
    unique_key=['region', 'period_utc'],
    partition_by={'field': 'period_utc', 'data_type': 'timestamp', 'granularity': 'day'},
    cluster_by=['region'],
    require_partition_filter=true,
    on_schema_change='fail',
    incremental_predicates=[
        "DBT_INTERNAL_DEST.period_utc >= timestamp_sub(current_timestamp(), interval " ~ (lookback_days + 1) ~ " day)"
    ],
) }}

with pulls as (
    select *
    from {{ ref('stg_eia_demand') }}
    {% if is_incremental() %}
    where _window_start >= timestamp_sub(current_timestamp(), interval {{ lookback_days }} day)
    {% else %}
    where _window_start >= timestamp('2000-01-01')  -- constant filter; raw requires one
    {% endif %}
),

latest as (
    select *
    from pulls
    qualify row_number() over (
        partition by region, series, period_utc
        order by _ingested_at desc, _source_uri desc
    ) = 1
)

select
    region,
    period_utc,
    any_value(period_local) as period_local,
    max(if(series = 'D', value_mwh, null)) as demand_mwh,
    max(if(series = 'DF', value_mwh, null)) as demand_forecast_mwh,
    max(if(series = 'NG', value_mwh, null)) as net_generation_mwh,
    max(if(series = 'TI', value_mwh, null)) as total_interchange_mwh,
    max(_ingested_at) as _ingested_at
from latest
group by region, period_utc
