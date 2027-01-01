-- The versions of each day that has closed. The first one is made when the day closes, also if nothing was ordered.
-- Each one after it is made when late orders of the day are booked.
with made as (
  select d.shop, d.shop_day, d.closes_us as made_us
    from shop_days d
   cross join closing c
   where d.closes_us <= c.at_us
  union
  select b.shop, b.shop_day, b.booked_us as made_us
    from booked b
   cross join closing c
   where b.booked_us <= c.at_us
)
select shop, shop_day, made_us, row_number() over (partition by shop, shop_day order by made_us) as version
  from made
