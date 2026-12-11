-- The transfer writes one partition per day; a second copy would double spend.
select segments_date, count(distinct date(_partitiontime)) as partitions
from {{ source('google_ads', 'campaign_basic_stats') }}
where segments_date >= date_sub(current_date(), interval 60 day)
group by segments_date
having count(distinct date(_partitiontime)) > 1
