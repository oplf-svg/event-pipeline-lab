-- When each valid order is booked. A day closes at 6 in the morning of the next one, by the clock of its shop.
-- What was received before its day closed is booked when it closes, and is in the first version of the day.
-- What came later is booked when the shop's next day closes, and makes a new version of its own day. The old one stays as it was.
select v.place, a.shop, a.n, v.shop_day, a.cents, a.line_print,
       case when a.received_us < v.closes_us then v.closes_us else r.closes_us end as booked_us
  from valid v
  join arrived a on a.place = v.place
  left join shop_days r on r.shop = a.shop and a.received_us >= r.closed_before_us and a.received_us < r.closes_us
 where v.why_not is null
