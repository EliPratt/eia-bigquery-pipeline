#!/bin/sh
# Entry point for the dbt-build Cloud Run job.
#
# No args (the hourly run): dbt build, then dbt source freshness. Freshness runs
# even if build fails, and the job fails if either does. dbt build never checks
# freshness, so without this a stalled ingest would leave the mart quietly stale.
#
# With args: passed straight to dbt, e.g. --args=build,--full-refresh,-s,fct_hourly_demand

if [ "$#" -gt 0 ]; then
    exec dbt "$@"
fi

dbt build
build_status=$?

dbt source freshness
freshness_status=$?

if [ "$build_status" -ne 0 ] || [ "$freshness_status" -ne 0 ]; then
    echo "dbt build exit $build_status, source freshness exit $freshness_status" >&2
    exit 1
fi
