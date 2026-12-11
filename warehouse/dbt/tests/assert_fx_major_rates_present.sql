-- Base currencies must have a rate for every day from 2021 on (ETravelSim history starts Dec 2020).
select date, currency
from {{ ref('fx_daily') }}
where currency in ('USD', 'INR') and date >= '2021-01-01' and per_eur is null
