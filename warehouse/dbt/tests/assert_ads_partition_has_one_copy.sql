-- The transfer keeps one copy of each day in the partition for that day (_PARTITIONTIME = segments_date).
-- A copy in any other partition would double spend; it shows up as a newer partition than the row's date.
select brand, customer_id, date, _fetched_at
from {{ ref('stg_google_ads__campaign_daily') }}
where date(_fetched_at) != date
