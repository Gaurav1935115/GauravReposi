-- No FX yet: ROAS must never be computed across currencies.
select *
from {{ ref('brand_daily') }}
where blended_roas is not null and currency != ad_currency
