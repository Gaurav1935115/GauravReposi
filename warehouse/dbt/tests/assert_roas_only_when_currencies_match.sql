-- ROAS must never divide revenue and spend in different currencies.
select *
from {{ ref('brand_daily') }}
where blended_roas is not null and currency != ad_currency
