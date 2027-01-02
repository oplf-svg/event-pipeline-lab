-- One total for each version. An order is in every version that was made when it was booked or later, and in none before.
-- The fee is taken of the whole total and rounded once, half up. The fingerprint is of exactly the lines that are in the total.
with sums as (
  select v.shop, v.shop_day, v.version, v.made_us,
         count(b.place) as orders, coalesce(sum(b.cents), 0) as cents, fingerprint(b.line_print) as lines_print
    from versions v
    left join booked b on b.shop = v.shop and b.shop_day = v.shop_day and b.booked_us <= v.made_us
   group by v.shop, v.shop_day, v.version, v.made_us
)
select s.shop, s.shop_day, s.version, s.made_us, s.orders, s.cents,
       whole(s.cents * x.fee_per_mille + 500, 1000) as fee_cents, s.lines_print
  from sums s
 cross join limits x
