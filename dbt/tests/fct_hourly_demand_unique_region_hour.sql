-- The MERGE key must stay unique. Returns any (region, hour) that appears twice.
select region, period_utc, count(*) as n
from {{ ref('fct_hourly_demand') }}
where period_utc >= timestamp('2000-01-01')
group by region, period_utc
having count(*) > 1
