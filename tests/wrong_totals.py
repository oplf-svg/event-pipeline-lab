"""Proves that the tests of the totals and of the second opinion can fail: one mistake at a time, in a copy. See wrong_rules.py.

    python wrong_totals.py           all of them
    python wrong_totals.py 2/4       the second of four parts
    python wrong_totals.py NAME...   only these
"""

import sys

import wrong_rules

CLASSES = {"totals": "test_totals.Totals", "second": "test_second.Second"}


def wrong(file, name, what, noticed_by, *changes):
    return wrong_rules.Wrong(name, what, tuple(test if "." in test else f"test_totals.Totals.test_{test}" for test in noticed_by.split()), file, changes)


BOOKED, VERSIONS, TOTALS = "rules/booked.sql", "rules/versions.sql", "rules/totals.sql"
DAYS, RUN, ENGINE, SECOND, TRACE = "pipeline/days.py", "pipeline/run.py", "pipeline/engine.py", "second/opinion.py", "second/trace.py"
SHOW, PAGE = "tests/show.py", "the_page_of_a_run_ends_red_when_something_does_not_fit"
LATE, BETWEEN, EARLY = "09_a_late_order_makes_a_new_version_and_the_old_one_stays", "09_what_comes_late_before_one_closing_is_one_version", "09_an_order_that_is_early_belongs_to_its_own_day"
FEE, LARGE = "14_the_fee_is_rounded_once_and_half_a_cent_is_a_whole_one", "14_large_sums_stay_whole"
EMPTY, ANYWHERE = "19_a_day_without_orders_has_a_total_that_says_so", "19_a_day_without_orders_wherever_the_shop_is"
CLOCKS, ONLY, PRINT = "the_days_on_which_clocks_are_changed", "only_what_is_valid_counts", "a_fingerprint_is_of_exactly_these_lines"
BACK, NOBODY, STAYS = "every_total_goes_back_to_raw_lines", "22_nothing_is_published_that_nobody_can_vouch_for", "25_what_was_published_stays"
LAST, CHANGED, ASKED, FITS = "25_what_was_published_last_stays_as_well", "18_totals_that_were_changed_are_red", "whoever_asks_gets_the_lines", "whoever_asks_sees_what_does_not_fit"
RIGHT, ENGINES, LOST, DIFFERS = "00_totals_that_cannot_be_right", "00_an_engine_that_is_wrong_publishes_nothing", "00_days_that_an_engine_has_lost", "25_what_differs_from_what_was_published"
MORE_SHOPS, WITHOUT = "25_a_shop_with_days_that_have_closed_is_red", "25_runs_without_a_closing_make_nothing_forgotten"
AGAIN, BOOKED_AGAIN = "18_the_last_totals_come_out_once_more_or_are_red", "18_the_last_booked_orders_come_out_once_more_or_are_red"
NO_VERDICTS = "18_a_run_without_verdicts_is_red"
OLD_LIST, FORM, REPO_FEE = "18_a_list_of_the_version_before_that_somebody_has_seen_goes_on", "18_rows_of_another_form_are_red", "whoever_asks_has_the_settings_of_the_second_opinion"
TOO_EARLY, FOLLOW = (f"test_second.Second.test_{name}" for name in ("32_it_sees_a_total_that_a_closing_asked_too_early_left_wrong", "it_reads_the_raw_files_of_the_last_list_only_if_they_follow"))
HOUR, ANY_FEE, NO_LIMITS = "09_another_hour", "14_another_fee", "11_limits_of_nothing"
BODIES, LINES, SEES, LISTED, OTHER, MOVES, PROGRAM, SHARES, ANY_BODY, ANY_LINE, EACH, TWO_LINES, MISSES, CALLED, LAST_RUN, NO_FOLDER, MORE, NO_CLOCK = (
    f"test_second.Second.test_{name}" for name in (
        "both_readers_say_the_same_of_every_body", "both_say_the_same_of_every_line", "32_it_sees_every_change_of_a_total", "it_reads_only_what_was_listed",
        "other_settings_give_another_opinion", "a_shop_that_moves_is_the_same_for_both", "as_a_program", "it_shares_nothing_with_the_pipeline",
        "both_readers_say_the_same_of_bodies_that_nobody_thought_of", "both_say_the_same_of_lines_that_nobody_thought_of", "both_say_the_same_of_each_case",
        "it_says_that_two_lines_have_one_number", "it_misses_what_was_announced", "it_reads_tables_only_as_they_are_called",
        "it_looks_at_the_last_run_that_has_published_something", "a_folder_that_is_none", "it_says_how_many_more_there_are", "what_has_no_clock_is_in_no_total",
    ))
STORM = "closing_after_closing_everything_at_once"
WALL = "test_days.Days.test_13_what_the_clock_on_the_wall_says"
BOOK = "case when a.received_us < v.closes_us then v.closes_us else r.closes_us end as booked_us"
RECEIPT = "left join shop_days r on r.shop = a.shop and a.received_us >= r.closed_before_us and a.received_us < r.closes_us"
IN_IT = "left join booked b on b.shop = v.shop and b.shop_day = v.shop_day and b.booked_us <= v.made_us"

EVERY_ONE = [
    # When an order is booked.
    wrong(BOOKED, "booked.always_in_time", "A late order changes the total that was published", LATE, (BOOK, "v.closes_us as booked_us")),
    wrong(BOOKED, "booked.at_the_first", "Every order is booked when the next day closes after it was received", EARLY, (BOOK, "r.closes_us as booked_us")),
    wrong(BOOKED, "booked.at_receipt", "Each late order makes a version of its own", BETWEEN, (BOOK, BOOK.replace("else r.closes_us", "else a.received_us"))),
    wrong(BOOKED, "booked.in_time_at_six", "At the moment when a day closes nothing is late", LATE, (BOOK, BOOK.replace("<", "<="))),
    wrong(BOOKED, "booked.closing_before", "A late order is booked when the last day closed before it was received", f"{LATE} {BETWEEN}", (BOOK, BOOK.replace("r.closes_us", "r.closed_before_us"))),
    wrong(BOOKED, "booked.at_midnight", "A late order is booked when the day ends on which it was received", LATE, (BOOK, BOOK.replace("r.closes_us", "r.to_us"))),
    wrong(BOOKED, "booked.other_day", "A late order belongs to the day on which it was received", LATE, ("v.shop_day, a.cents", "coalesce(case when a.received_us < v.closes_us then v.shop_day end, r.shop_day) as shop_day, a.cents")),
    wrong(BOOKED, "booked.not_at_six", "What is received at the moment when a day closes is booked nowhere", LATE, (RECEIPT, RECEIPT.replace(">=", ">"))),
    wrong(BOOKED, "booked.twice_at_six", "What is received at the moment when a day closes is booked twice", LATE, (RECEIPT, RECEIPT.replace("< r.closes_us", "<= r.closes_us"))),
    wrong(BOOKED, "booked.any_shop", "Late is booked by the clocks of all shops", LATE, (RECEIPT, RECEIPT.replace("r.shop = a.shop and ", ""))),
    wrong(BOOKED, "booked.everything", "What is not valid is booked as well", ONLY, ("\n where v.why_not is null", "")),
    # The versions of a day.
    wrong(VERSIONS, "versions.only_with_orders", "A day without orders has no total", f"{EMPTY} {ANYWHERE}", ("where d.closes_us <= c.at_us", "where d.closes_us < 0")),
    wrong(VERSIONS, "versions.not_at_six", "A day has no total at the moment when it closes", f"{LATE} {ANYWHERE}", ("d.closes_us <= c.at_us", "d.closes_us < c.at_us")),
    wrong(VERSIONS, "versions.at_once", "A day has a total before it closes", LATE, ("where d.closes_us <= c.at_us", "where d.to_us <= c.at_us")),
    wrong(VERSIONS, "versions.ahead_of_time", "A version is there before it is made", LATE, ("where b.booked_us <= c.at_us", "where b.booked_us > 0")),
    wrong(VERSIONS, "versions.late_not_at_six", "A version is not there at the moment when it is made", LATE, ("where b.booked_us <= c.at_us", "where b.booked_us < c.at_us")),
    wrong(VERSIONS, "versions.each_order", "Each order makes a version", f"{LATE} {FEE}", ("  union\n", "  union all\n")),
    wrong(VERSIONS, "versions.backwards", "The newest version is the first", LATE, ("order by made_us)", "order by made_us desc)")),
    wrong(VERSIONS, "versions.of_a_shop", "The versions of all days of a shop have one row of numbers", LATE, ("partition by shop, shop_day order", "partition by shop order")),
    wrong(VERSIONS, "versions.of_a_day", "The versions of all shops have one row of numbers", EMPTY, ("partition by shop, shop_day order", "partition by shop_day order")),
    # What a total is.
    wrong(TOTALS, "totals.only_new", "A version has only what is new", LATE, (IN_IT, IN_IT.replace("<=", "="))),
    wrong(TOTALS, "totals.everything", "Every version has everything", f"{LATE} {BETWEEN} {STORM}", (IN_IT, IN_IT.replace(" and b.booked_us <= v.made_us", ""))),
    wrong(TOTALS, "totals.without_empty", "A version without orders has no total", f"{EMPTY} {BETWEEN}", ("left join booked b", "join booked b")),
    wrong(TOTALS, "totals.nothing", "The sum of no orders is nothing and not 0", EMPTY, ("coalesce(sum(b.cents), 0)", "sum(b.cents)")),
    wrong(TOTALS, "totals.one_for_nothing", "A day without orders has one", f"{EMPTY} {BETWEEN}", ("count(b.place)", "count(v.shop)")),
    wrong(TOTALS, "totals.each_amount_once", "Two orders of the same amount count once", FEE, ("sum(b.cents)", "sum(distinct b.cents)")),
    wrong(TOTALS, "totals.all_shops", "The orders of all shops are in each total", f"{CLOCKS} {FEE}", (IN_IT, IN_IT.replace("b.shop = v.shop and ", ""))),
    wrong(TOTALS, "totals.all_days", "The orders of all days are in each total", f"{LATE} {CLOCKS}", (IN_IT, IN_IT.replace("b.shop_day = v.shop_day and ", ""))),
    wrong(TOTALS, "totals.fee_down", "The fee is rounded down", FEE, ("fee_per_mille + 500, 1000", "fee_per_mille, 1000")),
    wrong(TOTALS, "totals.fee_up", "The fee is rounded up", FEE, ("fee_per_mille + 500, 1000", "fee_per_mille + 999, 1000")),
    wrong(TOTALS, "totals.fee_half_down", "Half a cent of the fee is none", FEE, ("fee_per_mille + 500, 1000", "fee_per_mille + 499, 1000")),
    wrong(TOTALS, "totals.fee_each_order", "The fee is rounded for each order", FEE, ("coalesce(sum(b.cents), 0) as cents,", "coalesce(sum(b.cents), 0) as cents, coalesce(sum(whole(b.cents * 25 + 500, 1000)), 0) as fee,"), ("whole(s.cents * x.fee_per_mille + 500, 1000)", "s.fee")),
    wrong(TOTALS, "totals.round", "The fee is rounded by the engine", "test_rules.Rules.test_they_are_plain", ("whole(s.cents * x.fee_per_mille + 500, 1000)", "cast(round(s.cents * 0.025) as bigint)")),
    wrong(TOTALS, "totals.other_print", "The fingerprint is of other lines than the sum", f"{PRINT} {BACK}", ("fingerprint(b.line_print)", "fingerprint(b.shop_day)")),
    wrong(TOTALS, "totals.fee_almost_half", "Almost half a cent of the fee is one", ANY_FEE, ("fee_per_mille + 500, 1000", "fee_per_mille + 501, 1000")),
    wrong(TOTALS, "totals.one_fee", "The fee is always the same", ANY_FEE, ("s.cents * x.fee_per_mille", "s.cents * 25")),
    # What the engines write in their own way.
    wrong(ENGINE, "engine.print_by_arrival", "The fingerprint of a total depends on the order of arrival", PRINT, ("sorted(self.texts)", "self.texts")),
    wrong(ENGINE, "engine.print_joined", "Nothing stands between the fingerprints of two lines", PRINT, ('"\\n".join(sorted', '"".join(sorted')),
    wrong(ENGINE, "engine.print_once", "A line that is in a total twice is in its fingerprint once", "the_same_function_in_every_engine", ("sorted(self.texts)", "sorted(set(self.texts))")),
    wrong(ENGINE, "engine.print_of_nothing", "What is not there is in the fingerprint", EMPTY, ("        if text is not None:\n            self.texts.append(text)\n", "        self.texts.append(str(text))\n")),
    wrong(ENGINE, "engine.divides_roughly", "SQLite divides with a comma", LARGE, ("else a // b", "else int(a / b)")),
    wrong(ENGINE, "engine.by_nothing", "SQLite breaks when it divides by nothing", "the_same_function_in_every_engine", ("None if a is None or not b else", "None if a is None else")),
    wrong("pipeline/store.py", "duck.any_order", "A file of totals is sorted by the shop only", "the_same_totals_are_the_same_file", ("copy (select * from t order by all) to", "copy (select * from t order by 1) to"), ('order by all")]', 'order by 1")]')),
    wrong(ENGINE, "duck.divides_roughly", "DuckDB divides with a comma", LARGE, ("as (a - ((a % b) + b) % b) // b", "as cast(floor(a / b) as bigint)")),
    wrong(ENGINE, "duck.toward_zero", "DuckDB rounds toward zero", "the_same_function_in_every_engine", ("as (a - ((a % b) + b) % b) // b", "as a // b")),
    wrong(ENGINE, "duck.print_by_arrival", "In DuckDB the fingerprint of a total depends on the order of arrival", PRINT, ("string_agg(a, chr(10) order by a)", "string_agg(a, chr(10))")),
    wrong(ENGINE, "duck.print_of_nothing", "In DuckDB a total without lines has no fingerprint", EMPTY, ("sha256(coalesce(string_agg(a, chr(10) order by a), ''))", "sha256(string_agg(a, chr(10) order by a))")),
    # The days.
    wrong(DAYS, "days.only_with_orders", "A day without orders is not there", f"{EMPTY} {ANYWHERE}", ("            mine |= {first + step", "            _ = {first + step")),
    wrong(DAYS, "days.until_yesterday", "The last day is not there", ANYWHERE, ("(_date(until_us) - first).days + 1)", "(_date(until_us) - first).days)")),
    wrong(DAYS, "days.since_it_moved", "A shop that has moved begins where it moved to", MOVES, ("            first = datetime.date.fromisoformat(min(", "            first = datetime.date.fromisoformat(max(")),
    wrong(DAYS, "days.closed_at_midnight", "The day before is closed at midnight", f"{WALL} {BETWEEN}", ("_at(zones, following), _at(zones, day, hour)", "_at(zones, following), _at(zones, day)")),
    wrong(DAYS, "days.only_the_day_before", "Only the day before is there, and not the one before it", HOUR, ("for step in (-2, -1, 0, 1)", "for step in (-1, 0, 1)")),
    wrong(DAYS, "days.closed_since_it_moved", "For the run a shop that has moved begins where it moved to", MOVES, ("hour, day = datetime.time.fromisoformat(closes_at), datetime.date.fromisoformat(min(", "hour, day = datetime.time.fromisoformat(closes_at), datetime.date.fromisoformat(max(")),
    wrong(DAYS, "days.closed_a_moment_later", "For the run a day closes a moment later", LATE, ("<= until_us:", "< until_us:")),
    wrong(DAYS, "days.booked_a_moment_later", "For the run nothing is late at the moment when a day closes", f"{LATE} {RIGHT}", ("<= received_us:", "< received_us:")),
    # What is published.
    wrong(RUN, "run.publishes_red", "Totals that nobody can vouch for are published", f"{NOBODY} {ENGINES}", ("if closing is not None and not found:", "if closing is not None:")),
    wrong(RUN, "run.any_day", "Nobody asks whether an order is on the day on which it was placed", "00_an_engine_that_has_other_days_publishes_nothing", ('if wrong := sorted(row.place for row in valid if placed[row.place] is None', 'if wrong := sorted(row.place for row in [] if placed[row.place] is None')),
    wrong(DAYS, "days.day_a_moment_later", "For the run a day has not begun at midnight", f"test_days.Days.test_13_the_day_of_a_moment_is_the_day_of_the_rows {CLOCKS}", ("_at(zones, day) <= us:", "_at(zones, day) < us:")),
    wrong(DAYS, "days.day_not_ahead", "For the run no clock is ahead of UTC", "test_days.Days.test_13_the_day_of_a_moment_is_the_day_of_the_rows", ("day = _date(us) + ONE", "day = _date(us)")),
    wrong(RUN, "run.balance", "Nobody asks whether the totals can be right", f"{ENGINES} {LOST}", ('found + unbalanced(came, rows, booked, totals, closing["at_us"], shops, limits["closes_at"], limits["fee_per_mille"]) + differ', "found + differ")),
    wrong(RUN, "run.balance_at_six", "Whoever asks whether the totals can be right has an hour of their own", HOUR, ('closing["at_us"], shops, limits["closes_at"], limits["fee_per_mille"])', 'closing["at_us"], shops, "06:00", limits["fee_per_mille"])')),
    wrong(RUN, "run.balance_fee", "Whoever asks whether the totals can be right has a fee of their own", ANY_FEE, ('shops, limits["closes_at"], limits["fee_per_mille"])', 'shops, limits["closes_at"], 25)')),
    wrong(RUN, "run.any_booked", "Nobody asks whether what is booked is what is valid", f"{RIGHT} {ENGINES}", ("    if sorted(tuple(row[:6]) for row in booked) != [(row.place, row.shop, row.n, row.shop_day, row.cents, prints[row.place]) for row in valid]:\n", "    if len(booked) != len(valid):\n")),
    wrong(RUN, "run.any_cents", "Nobody asks whether the right cents are booked", RIGHT, ("sorted(tuple(row[:6]) for row in booked)", "sorted((*row[:4], row[5]) for row in booked)"), ("row.shop_day, row.cents, prints[row.place]) for row in valid]", "row.shop_day, prints[row.place]) for row in valid]")),
    wrong(RUN, "run.any_line", "Nobody asks whether the right lines are booked", ENGINES, ("sorted(tuple(row[:6]) for row in booked)", "sorted(tuple(row[:5]) for row in booked)"), ("row.cents, prints[row.place]) for row in valid]", "row.cents) for row in valid]")),
    wrong(RUN, "run.any_moment", "Nobody asks when an order is booked", f"{RIGHT} {LOST}", ("    if wrong := sorted(place for place, us in right.items() if moments[place] != us):\n", "    if wrong := []:\n")),
    wrong(RUN, "run.any_made", "Nobody asks when a version is made", RIGHT, ("= (made_us, len(inside), cents, fee, print_of_it)", "= (len(inside), cents, fee, print_of_it)"), ("tuple(row[3:8]) for row in totals}", "tuple(row[4:8]) for row in totals}")),
    wrong(RUN, "run.any_number", "Nobody asks how many orders are in a total", RIGHT, ("= (made_us, len(inside), cents, fee, print_of_it)", "= (made_us, cents, fee, print_of_it)"), ("tuple(row[3:8]) for row in totals}", "(row[3], *row[5:8]) for row in totals}")),
    wrong(RUN, "run.any_sum", "Nobody asks how many cents are in a total", f"{RIGHT} {ENGINES}", ("= (made_us, len(inside), cents, fee, print_of_it)", "= (made_us, len(inside), fee, print_of_it)"), ("tuple(row[3:8]) for row in totals}", "(*row[3:5], *row[6:8]) for row in totals}")),
    wrong(RUN, "run.any_fee", "Nobody asks whether the fee of a total is right", ENGINES, ("= (made_us, len(inside), cents, fee, print_of_it)", "= (made_us, len(inside), cents, print_of_it)"), ("tuple(row[3:8]) for row in totals}", "(*row[3:6], row[7]) for row in totals}")),
    wrong(RUN, "run.any_print", "Nobody asks whether the fingerprint of a total is right", ENGINES, ("= (made_us, len(inside), cents, fee, print_of_it)", "= (made_us, len(inside), cents, fee)"), ("tuple(row[3:8]) for row in totals}", "tuple(row[3:7]) for row in totals}")),
    wrong(RUN, "run.misses_nothing", "A total that is not there is not missed", f"{RIGHT} {ENGINES}", ("in sorted(wanted.keys() | said.keys()):", "in sorted(said):")),
    wrong(RUN, "run.too_many", "A total that is too much is fine", RIGHT, ("in sorted(wanted.keys() | said.keys()):", "in sorted(wanted):")),
    wrong(RUN, "run.twice", "A total may stand twice", RIGHT, ('(["a total stands twice"] if len(said) < len(totals) else [])', "[]")),
    wrong(RUN, "run.limits_of_nothing", "A limit of nothing is none", NO_LIMITS, ('limits["oldest_days"] * days.DAY_US, limits["future_minutes"] *', '(limits["oldest_days"] or 35) * days.DAY_US, (limits["future_minutes"] or 5) *')),
    wrong(RUN, "run.forgets", "Nobody asks what was published before", f"{STAYS} {WITHOUT}", (" + differ(self._published(past), totals))", ")")),
    wrong(RUN, "run.only_there", "What was published has to be there, but may be anything", f"{STAYS} {DIFFERS}", ("if now.get((shop, day, version)) != row]", "if (shop, day, version) not in now]")),
    wrong(RUN, "run.back_dated", "What is new may have been made before the last closing", f"{DIFFERS} {MORE_SHOPS}", ("not in was and row[3] <= at_us]", "not in was and row[3] < 0]")),
    wrong(RUN, "run.at_the_closing", "What is new may have been made at the last closing", DIFFERS, ("not in was and row[3] <= at_us]", "not in was and row[3] < at_us]")),
    wrong(RUN, "run.nothing_new", "Nothing new may be made", f"{DIFFERS} {MORE_SHOPS} {STORM}", ("not in was and row[3] <= at_us]", "not in was]")),
    wrong(RUN, "run.first_published", "Only what was published first has to stay", LAST, ('for _, one in reversed(past) if one.get("totals")), None)', 'for _, one in past if one.get("totals")), None)')),
    wrong(RUN, "run.only_the_last", "After a run that has published nothing what was published is forgotten", f"{LAST} {WITHOUT}", ('for _, one in reversed(past) if one.get("totals")), None)', 'for _, one in past[-1:] if one.get("totals")), None)')),
    wrong(RUN, "run.totals_unseen", "Nobody compares the totals", CHANGED, ('for kind in ("verdicts", "booked", "totals"):', 'for kind in ("verdicts", "booked"):')),
    wrong(RUN, "run.booked_unseen", "Nobody compares what was booked", CHANGED, ('for kind in ("verdicts", "booked", "totals"):', 'for kind in ("verdicts", "totals"):')),
    wrong(RUN, "run.no_verdicts", "A run may have no verdicts", NO_VERDICTS, ('if (one.get(kind) or kind == "verdicts") and not', "if one.get(kind) and not")),
    wrong(RUN, "run.old_lists", "A list of the version before is red, whoever has seen it", OLD_LIST, ('if (one.get(kind) or kind == "verdicts") and not self._was_kept(kind, number, one.get(kind)):', 'if (one[kind] or kind == "verdicts") and not self._was_kept(kind, number, one[kind]):')),
    wrong(RUN, "run.old_lists_published", "What was published is looked for in a list of the version before", OLD_LIST, ('for _, one in reversed(past) if one.get("totals")), None)', 'for _, one in reversed(past) if one["totals"]), None)')),
    wrong(RUN, "run.rows_of_any_form", "A stored row may be anything of the right length", FORM, ("if any(type(row) is not list or len(row) != len(columns) for row in rows):", "if any(len(row) != len(columns) for row in rows):")),
    wrong(RUN, "run.any_last_totals", "The last totals need not come out once more", AGAIN, ('"sha256": _print(table)}\n            fits', '"sha256": last[kind]["sha256"] if kind == "totals" else _print(table)}\n            fits')),
    wrong(RUN, "run.any_last_booked", "What was booked last need not come out once more", BOOKED_AGAIN, ('"sha256": _print(table)}\n            fits', '"sha256": last[kind]["sha256"] if kind == "booked" else _print(table)}\n            fits')),
    wrong(RUN, "run.only_placed", "What is received later than its day closes is booked nowhere", BETWEEN, (" for us in (one.placed_us, one.received_us)}", " for us in (one.placed_us,)}")),
    # The second opinion. A mistake in it must not stay unseen either.
    wrong(SECOND, "second.always_agrees", "The second opinion has none", f"{SEES} {OTHER}", ('    found += [f"{\' \'.join(map(str, row[:3]))}: only the pipeline has', '    return []\n    found += [f"{\' \'.join(map(str, row[:3]))}: only the pipeline has')),
    wrong(SECOND, "second.misses_nothing", "The second opinion does not miss a total", SEES, ("for row in sorted((mine - theirs).elements(), key=str)]", "for row in ()]")),
    wrong(SECOND, "second.any_more", "The second opinion does not ask for totals that are too much", SEES, ("for row in sorted((theirs - mine).elements(), key=str)]", "for row in ()]")),
    wrong(SECOND, "second.twice", "For the second opinion a total may stand twice", SEES, ("for row in sorted((theirs - mine).elements(), key=str)]", "for row in sorted(theirs.keys() - mine.keys(), key=str)]")),
    wrong(SECOND, "second.any_file", "The second opinion reads any file", LISTED, ('if hashlib.sha256(data).hexdigest() != one["sha256"]:', "if False:")),
    wrong(SECOND, "second.first_run", "The second opinion looks at the first run", f"{SEES}", ('for one in reversed(lists) if one.get("totals")', 'for one in lists if one.get("totals")')),
    wrong(SECOND, "second.only_the_last", "The second opinion looks at the last run, whatever it has published", LAST_RUN, ('for one in reversed(lists) if one.get("totals")', 'for one in lists[-1:] if one.get("totals")')),
    wrong(SECOND, "second.other_columns", "The second opinion reads columns by their place", CALLED, ("    if head != names:\n", "    if len(head) != len(names):\n")),
    wrong(SECOND, "second.two_lines", "For the second opinion two lines may have one number", TWO_LINES, ('if mine.setdefault(line["n"], line)["print"] != line["print"]:', 'if not mine.setdefault(line["n"], line):')),
    wrong(SECOND, "second.misses_no_line", "The second opinion does not ask what was announced", MISSES, ('found = announced(lines, published.said["closing"])', "found = []")),
    wrong(SECOND, "second.last_line", "The second opinion does not miss the last line", MISSES, ("there = sum(n <= last for n", "there = sum(n <= last + 1 for n")),
    wrong(SECOND, "second.above", "The second opinion does not ask what was received before the closing", MISSES, ('received < closing["at_us"] for', "received < 0 for")),
    wrong(SECOND, "second.at_the_closing", "For the second opinion what is received at the closing was received before it", MISSES, ('received < closing["at_us"] for', 'received <= closing["at_us"] for')),
    wrong(SECOND, "second.breaks", "The second opinion breaks if a list has another form", NO_FOLDER, ("except (OSError, ValueError, KeyError, TypeError, AttributeError) as problem:", "except (OSError, ValueError, TypeError, AttributeError) as problem:")),
    wrong(SECOND, "second.gone", "The second opinion breaks if a file is gone", NO_FOLDER, ("except (OSError, ValueError, KeyError, TypeError, AttributeError) as problem:", "except (ValueError, KeyError, TypeError, AttributeError) as problem:")),
    wrong(SECOND, "second.fee", "The second opinion has a fee of its own", f"{OTHER} {ANY_FEE}", ('limits["fee_per_mille"]', "25")),
    wrong(SECOND, "second.hour", "The second opinion has an hour of its own", f"{OTHER} {HOUR}", ('datetime.time.fromisoformat(closes_at)', 'datetime.time(6)')),
    wrong(SECOND, "second.half_down", "In the second opinion half a cent is none", f"{SEES} {ANY_FEE}", ("fee + (2 * rest >= 1000)", "fee + (2 * rest > 1000)")),
    wrong(SECOND, "second.id_of_a_shop", "In the second opinion an id is the same on all channels", EACH, ('"event": (feed, event_id)', '"event": (feed.split("-")[0], event_id)')),
    wrong(SECOND, "second.number_of_a_shop", "In the second opinion a number counts for all channels", EACH, ('used = (line["event"][0], number) in orders\n            orders.add((line["event"][0], number))', "used = number in orders\n            orders.add(number)")),
    wrong(SECOND, "second.number_twice", "In the second opinion a number may be used twice", EACH, ("            if used or day is None:\n", "            if day is None:\n")),
    wrong(SECOND, "second.only_fine_numbers", "In the second opinion only what is neither too old nor from the future uses a number", EACH, ('            orders.add((line["event"][0], number))\n', ""), ("            day = shops[shop].day(placed) if shop in shops else None\n", '            orders.add((line["event"][0], number))\n            day = shops[shop].day(placed) if shop in shops else None\n')),
    wrong(SECOND, "second.other_body", "In the second opinion another body under a known id is an order", EACH, ('            if line["event"] in events:\n', '            if (line["event"], line["body"]) in events:\n'), ('            events.add(line["event"])\n', '            events.add((line["event"], line["body"]))\n')),
    wrong(SECOND, "second.old_at_once", "In the second opinion exactly 35 days are too old", EACH, ('> limits["oldest_days"]', '>= limits["oldest_days"]')),
    wrong(SECOND, "second.future_at_once", "In the second opinion exactly 5 minutes ahead are too much", EACH, ('> limits["future_minutes"]', '>= limits["future_minutes"]')),
    wrong(SECOND, "second.late_after", "In the second opinion nothing is late at the moment when a day closes", EACH, ('closes if line["received"] < closes else', 'closes if line["received"] <= closes else')),
    wrong(SECOND, "second.next_at_once", "In the second opinion what is received at the moment when a day closes is booked then", EACH, ("while self.closes(date) <= us:", "while self.closes(date) < us:")),
    wrong(SECOND, "second.first_next", "In the second opinion a shop that is far ahead of UTC has no clock on its first days", MOVES, ("date = max((EPOCH + datetime.timedelta(microseconds=us)).date() - 2 * DAY, self.first)", "date = (EPOCH + datetime.timedelta(microseconds=us)).date() - 2 * DAY")),
    wrong(SECOND, "second.midnight", "In the second opinion midnight belongs to the day before", EACH, ("if self.wall(date, datetime.time()) <= us:", "if self.wall(date, datetime.time()) < us:")),
    wrong(SECOND, "second.before_the_first", "In the second opinion a shop has days before its first one", EACH, ("        while date >= self.first:\n            if self.wall", "        while True:\n            if date < self.first:\n                return self.first\n            if self.wall")),
    wrong(SECOND, "second.closes_after", "In the second opinion a day closes a moment later", EACH, ("while shop.closes(day) <= at:", "while shop.closes(day) < at:")),
    wrong(SECOND, "second.ahead_of_time", "In the second opinion a version is there before it is made", EACH, ("for booked, _, _ in orders if booked <= at}", "for booked, _, _ in orders}")),
    wrong(SECOND, "second.only_new", "In the second opinion a version has only what is new", EACH, ("for booked, cents, line_print in orders if booked <= made]", "for booked, cents, line_print in orders if booked == made]")),
    wrong(SECOND, "second.first_clock", "In the second opinion a shop keeps its first clock", MOVES, ("<= date][-1]", "<= date][0]")),
    wrong(SECOND, "second.names_twice", "The second opinion takes a name that stands twice", BODIES, ("if name in found:", "if False:")),
    wrong(SECOND, "second.deep", "The second opinion takes any depth", BODIES, ('kind, root = Json(body, 8).value', 'kind, root = Json(body, 99).value')),
    wrong(SECOND, "second.behind_it", "The second opinion does not ask what stands behind", BODIES, ("        if self.at < len(data):\n            raise No(NOT_JSON)\n", "")),
    wrong(SECOND, "second.spaces", "The second opinion takes no space in something that is empty", BODIES, ("        self._need(begin)\n        self._space()\n", "        self._need(begin)\n")),
    wrong(SECOND, "second.space_before_a_name", "The second opinion takes no space in front of a name", BODIES, ("            self._space()\n            name = self._name()\n", "            name = self._name()\n")),
    wrong(SECOND, "second.signed_exponent", "The second opinion takes no exponent with a sign", BODIES, ('            if self._peek() in b"+-":\n                self.at += 1\n', "")),
    wrong(SECOND, "second.two_bytes", "The second opinion does not know the first characters that have two bytes", BODIES, ("1 if byte < 0xC2 else", "1 if byte < 0xC3 else")),
    wrong(SECOND, "second.three_bytes", "The second opinion does not know the first characters that have three bytes", BODIES, ("2 if byte < 0xE0 else", "2 if byte < 0xE1 else")),
    wrong(SECOND, "second.half_lost", "The second opinion loses half of each character", BODIES, ("for place in range(0, len(both), 2)", "for place in range(1, len(both), 2)")),
    wrong(SECOND, "second.any_number", "The second opinion takes numbers with a 0 in front", BODIES, ('        if self._peek() == b"0"[0]:\n            self.at += 1\n        else:\n            self._digits()\n', "        self._digits()\n")),
    wrong(SECOND, "second.half_characters", "The second opinion takes half characters", BODIES, ('for half in halves).decode("utf-16-be")', 'for half in halves).decode("utf-16-be", "replace")')),
    wrong(SECOND, "second.any_bytes", "The second opinion takes any bytes as text", BODIES, ("halves.append(0x10000 + byte)", "halves.append(byte)")),
    wrong(SECOND, "second.byte_in_a_name", "The second opinion minds a byte that is not UTF-8 in a name", BODIES, ("half if half < 0x10000 else 0 for", "half for")),
    wrong(SECOND, "second.bytes_alike", "For the second opinion all bytes that are not UTF-8 are the same", BODIES, ("halves.append(0x10000 + byte)", "halves.append(0x10000)")),
    wrong(SECOND, "second.any_date", "The second opinion takes a 30th of February", BODIES, ('    except ValueError:\n        raise No("no moment") from None', "    except ValueError:\n        return EPOCH")),
    wrong(SECOND, "second.any_line", "The second opinion does not compare the fingerprint of a line", f"{LINES} {ANY_LINE}", (" or hashlib.sha256(record[65:]).hexdigest() != record[:64].decode(\"latin-1\")", "")),
    wrong(SECOND, "second.spare_bits", "In the second opinion a body can be written in several ways", LINES, ("base64.b64encode(of_it) != body.encode() or ", "")),
    wrong(SECOND, "second.uses_the_pipeline", "The second opinion reads with the pipeline's reader", f"{SHARES} {PROGRAM}", ("ROOT = pathlib.Path(__file__).resolve().parents[1]\n", "ROOT = pathlib.Path(__file__).resolve().parents[1]\nsys.path.insert(0, str(ROOT))\nfrom pipeline import reader  # noqa\n")),
    wrong(SECOND, "second.cents", "In the second opinion an order costs 10 at most", f"{BODIES} {ANY_BODY}", ('whole_in(root, "cents", 0, 100_000_000)', 'whole_in(root, "cents", 0, 1_000)')),
    wrong(SECOND, "second.imports_quietly", "The second opinion reads with the pipeline's reader, and no word of it says so", PROGRAM, ("ROOT = pathlib.Path(__file__).resolve().parents[1]\n", "ROOT = pathlib.Path(__file__).resolve().parents[1]\nsys.path.insert(0, str(ROOT))\nimportlib.import_module('pipe' + 'line.reader')\n")),
    wrong(SECOND, "second.only_published_lines", "The second opinion reads only the lines of the run that published", TOO_EARLY, ('        self.raw = lists[-1]["raw"]\n', '        self.raw = self.said["raw"]\n')),
    wrong(SECOND, "second.any_last_list", "The last list need not begin with what was published", FOLLOW, ('        if self.raw[: len(self.said["raw"])] != self.said["raw"]:\n', "        if False:\n")),
    wrong(SECOND, "second.exit", "The program says that both say the same, whatever it found", PROGRAM, ("    raise SystemExit(bool(both))\n", "    raise SystemExit(0)\n")),
    wrong(SECOND, "second.says_all", "The program says every difference, however many there are", f"{PROGRAM} {MORE}", ("[*both[:50], *([", "[*both, *([")),
    wrong(SECOND, "second.says_not_all", "The program does not say that there are more", f"{PROGRAM} {MORE}", ('*([f"and {len(both) - 50} more"] if len(both) > 50 else [])] or', "] or")),
    wrong(SECOND, "second.none_more", "The program says that there are 0 more", MORE, ("if len(both) > 50 else [])", "if len(both) >= 50 else [])")),
    wrong(SECOND, "second.other_words", "The program names another total", SEES, ("{' '.join(map(str, row[:3]))}: only the pipeline has {row[3:]}", "{' '.join(map(str, row[:2]))}: only the pipeline has {row[2:]}")),
    wrong(SECOND, "second.no_clock", "A shop without a clock breaks the second opinion", NO_CLOCK, ("shops[shop].day(placed) if shop in shops else None", "shops[shop].day(placed)")),
    wrong(SECOND, "second.one_line", "For the second opinion a shop may have one line that nobody announced", MISSES, ('last = closing["numbers"].get(shop, 0)', 'last = closing["numbers"].get(shop, 1)')),
    wrong(SECOND, "second.largest_number", "In the second opinion a number has 15 digits at most", LINES, ('len(root["n"][1]) > 16', 'len(root["n"][1]) > 15')),
    wrong(SECOND, "second.first_moment", "In the second opinion a line is of 2001 or later", LINES, ("not 2000 <= received.year", "not 2001 <= received.year")),
    wrong(SECOND, "second.last_moment", "In the second opinion a line is of 2198 or earlier", LINES, ("received.year <= 2199", "received.year <= 2198")),
    wrong(SECOND, "second.largest_body", "In the second opinion a body is smaller than the largest one", LINES, ("len(of_it) > 262_144", "len(of_it) >= 262_144")),
    wrong(SECOND, "second.short_names", "In the second opinion a name has two letters at least", LINES, ("any(not 1 <= len(name) <= 40", "any(not 2 <= len(name) <= 40")),
    wrong(SECOND, "second.long_names", "In the second opinion a name has 39 letters at most", LINES, ("any(not 1 <= len(name) <= 40", "any(not 1 <= len(name) <= 39")),
    wrong(SECOND, "second.short_ids", "In the second opinion an id has two letters at least", LINES, ("not 1 <= len(event_id) <= 100", "not 2 <= len(event_id) <= 100")),
    wrong(SECOND, "second.null", "A line that is nothing breaks the second opinion", LINES, ('if kind != "object" or list(root) != ["v",', 'if list(root) != ["v",')),
    # Whoever asks for the lines of a total.
    wrong(SHOW, "show.exit", "The page of a run ends well whatever it found", PAGE, ("raise SystemExit(bool(wrong))", "raise SystemExit(0)")),
    wrong(SHOW, "show.red_has_no_page", "A run that is red has no page", PAGE, ("            return\n", "            pass\n")),
    wrong(SHOW, "show.any_difference", "The page of a run ends well although the second opinion differs", PAGE, ("wrong += [*done.problems, *both]", "wrong += done.problems")),
    wrong(SHOW, "show.any_trace", "The page of a run ends well although a total does not fit", PAGE, ("wrong += [] if good else [words[-1]]", "wrong += []")),
    wrong(TRACE, "trace.always_fits", "Every total fits", FITS, ("if one != other]", "if one is other is None]")),
    wrong(TRACE, "trace.fee_of_the_run", "Whoever asks takes the fee from the run's list", REPO_FEE, ("opinion.fee_of(sums, limits)", 'opinion.fee_of(sums, published.said["limits"])')),
    wrong(TRACE, "trace.any_fee", "Whoever asks does not see another fee", FITS, ("if one != other]", 'if one != other and name != "fee"]')),
    wrong(TRACE, "trace.all_versions", "Every version has all lines", ASKED, (" or booked is None or booked > made:", " or booked is None:")),
    wrong(TRACE, "trace.booked_nowhere", "What is booked nowhere breaks it", FITS, (" or booked is None or booked > made:", " or booked > made:")),
    wrong(TRACE, "trace.spoiled", "A spoiled line breaks it", FITS, ("        if line is None:\n", "        if line == 0:\n")),
    wrong(TRACE, "trace.breaks", "A line that is not there breaks it", FITS, ("except (OSError, ValueError, KeyError, TypeError, IndexError) as problem:", "except (OSError, ValueError, KeyError, TypeError) as problem:")),
    wrong(TRACE, "trace.any_folder", "A folder in which nothing is breaks it", FITS, ("    except opinion.No as reason:\n", "    except ZeroDivisionError as reason:\n")),
    wrong(TRACE, "trace.exit", "The program says it fits, whatever it found", f"{ASKED} {FITS}", ("raise SystemExit(not good)", "raise SystemExit(0)")),
]

ALL = wrong_rules.here(EVERY_ONE, "duck.")

if __name__ == "__main__":
    raise SystemExit(wrong_rules.main(sys.argv[1:], ALL))
