"""The totals: their versions, the fee, their fingerprints, and that every one of them goes back to raw lines."""

import collections
import hashlib
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile

from lab import LIMITS, ROOT, Lab, count, engine, feed, run

from outside.feed import Story, deliver, moment
from pipeline import store
from second import opinion, trace

SHOPS = {"north": [["2027-03-08", "Europe/London"]], "plaza": [["2027-03-08", "Europe/Madrid"]], "harbour": [["2027-03-08", "America/New_York"]]}
FIRST = {shop: zones[0][0] for shop, zones in SHOPS.items()}
NOTHING = hashlib.sha256(b"").hexdigest()
KINDS = [(engine.Sqlite, store.Plain)] + ([(engine.Duck, store.Parquet)] if len(engine.all_of_them()) > 1 else [])
SIZE = int(os.environ.get("STORM_LINES", 400))


class Totals(Lab):
    def both(self, story, closing, limits=LIMITS, shops=SHOPS):
        """A run that publishes, and what the second opinion says of it."""
        with tempfile.TemporaryDirectory() as folder:
            pipeline = run.Pipeline(folder, shops, limits)
            pipeline.take([sent.line for sent in story.sent])
            done = pipeline.run(closing)
            self.assertEqual((done.problems, opinion.differences(folder, shops, limits)), ([], []))
            return done.totals

    def at(self, story, local, shop="north", deliveries=None):
        """The totals at a closing, by shop, day and version. They have to be what really happened."""
        closing = story.closing(moment(shop, local))
        deliveries = deliver(story) if deliveries is None else deliveries
        said, came = self.books(deliveries, closing, SHOPS), list(run.arrived([delivery.line for delivery in deliveries]))
        self.assertEqual(run.problems(came, said.rows, SHOPS, closing), [])
        self.assertEqual([tuple(row) for row in said.totals], count.totals(story, closing["at_us"], FIRST))
        self.assertEqual(run.unbalanced(came, said.rows, said.booked, said.totals, closing["at_us"], SHOPS, LIMITS["closes_at"], LIMITS["fee_per_mille"]), [])
        self.assertEqual({(row[1], row[2]): row[6] for row in said.booked}, {(sent.shop, sent.n): count.booked(sent) for sent in story.sent if sent.verdict == "valid"})
        return {tuple(row[:3]): tuple(row[4:7]) for row in said.totals}

    def versions(self, totals, day, shop="north"):
        return [value for key, value in sorted(totals.items()) if key[:2] == (shop, day)]

    def test_09_a_late_order_makes_a_new_version_and_the_old_one_stays(self):
        story = Story()
        story.order(placed="2027-03-10T12:00:00", cents=1000)
        story.order(placed="2027-03-10T13:00:00", cents=2000)
        story.order(placed="2027-03-10T14:00:00", received="2027-03-11T06:00:00", cents=4000, late=1)
        for at, wanted in (
            ("2027-03-11T05:59:59.999999", []),
            ("2027-03-11T06:00:00", [(2, 3000, 75)]),
            ("2027-03-12T05:59:59.999999", [(2, 3000, 75)]),
            ("2027-03-12T06:00:00", [(2, 3000, 75), (3, 7000, 175)]),
            ("2027-03-20T06:00:00", [(2, 3000, 75), (3, 7000, 175)]),
        ):
            with self.subTest(at):
                self.assertEqual(self.versions(self.at(story, at), "2027-03-10"), wanted)

    def test_09_what_comes_late_before_one_closing_is_one_version(self):
        story = Story()
        for minute, (received, cents) in enumerate((("2027-03-11T07:00:00", 1), ("2027-03-12T05:59:59.999999", 2), ("2027-03-12T06:00:00", 4), ("2027-03-14T12:00:00", 8), ("2027-03-14T12:00:00", 16))):
            story.order(placed=f"2027-03-10T12:0{minute}:00", received=received, cents=cents, late=1)
        self.assertEqual(self.versions(self.at(story, "2027-03-11T07:00:00"), "2027-03-10"), [(0, 0, 0)])
        wanted = [(0, 0, 0), (2, 3, 0), (3, 7, 0), (5, 31, 1)]
        self.assertEqual(self.versions(self.at(story, "2027-03-20T12:00:00"), "2027-03-10"), wanted)

    def test_09_an_order_that_is_early_belongs_to_its_own_day(self):
        """Placed two minutes after midnight, by a clock that is ahead, and received before midnight."""
        story = Story()
        story.order(placed="2027-03-11T00:02:00", received="2027-03-10T23:59:00", cents=1000)
        totals = self.at(story, "2027-03-20T12:00:00")
        self.assertEqual((self.versions(totals, "2027-03-10"), self.versions(totals, "2027-03-11")), ([(0, 0, 0)], [(1, 1000, 25)]))

    def test_14_the_fee_is_rounded_once_and_half_a_cent_is_a_whole_one(self):
        for cents, fee in (([], 0), ([19], 0), ([20], 1), ([21], 1), ([59], 1), ([60], 2), ([99], 2), ([100], 3), ([101], 3), ([10, 10], 1), ([10] * 4, 1), ([10] * 6, 2), ([5] * 4, 1), ([100_000_000], 2_500_000), ([99_999_999, 1], 2_500_000)):
            story = Story()
            for place, amount in enumerate(cents):
                story.order(placed=f"2027-03-10T12:00:{place:02}", cents=amount)
            story.order("plaza")
            with self.subTest(cents=cents):
                self.assertEqual(self.versions(self.at(story, "2027-03-11T07:00:00"), "2027-03-10"), [(len(cents), sum(cents), fee)])

    def test_14_another_fee(self):
        story = Story()
        # 22181 cents in all. Half of it is exactly half a cent more, and 279 per mille are a thousandth less than that.
        for place in range(41):
            story.order(placed=f"2027-03-10T12:00:{place:02}", cents=place * place + 1)
            story.order("plaza", f"2027-03-{9 + place % 5:02}T12:00:00", cents=place)
        closing = story.closing(moment("north", "2027-03-20T07:00:00"))
        for per_mille, fee in ((0, "0"), (1, "0.001"), (7, "0.007"), (24, "0.024"), (279, "0.279"), (333, "0.333"), (500, "0.5"), (999, "0.999"), (1000, "1")):
            with self.subTest(per_mille=per_mille):
                self.assertEqual([tuple(row) for row in self.both(story, closing, LIMITS | {"fee_per_mille": per_mille})], count.totals(story, closing["at_us"], FIRST, fee))

    def test_11_limits_of_nothing(self):
        """Not a day old, and not a minute ahead: only what was received when it was placed."""
        story, placed_us = Story(), moment("north", "2027-03-10T12:00:00")
        for step in (-1, 0, 1):
            story.placed("north", placed_us, placed_us + step)
        totals = self.both(story, story.closing(moment("north", "2027-03-12T07:00:00")), LIMITS | {"oldest_days": 0, "future_minutes": 0})
        self.assertEqual([row[4:6] for row in totals if row[:2] == ("north", "2027-03-10")], [(1, 1250)])

    def test_09_another_hour(self):
        """What is received late in the evening is booked when the day before closes, also on New York's clock, hours behind UTC."""
        for closes_at in ("00:00", "00:01", "12:00", "23:59"):
            for shop in SHOPS:
                story, placed_us = Story(), moment(shop, "2027-03-10T12:00:00")
                # Some close together, and some days apart, where nothing else needs the days around them.
                for hour in (*range(0, 60, 5), *range(150, 24 * 35, 101)):
                    story.placed(shop, placed_us, placed_us + hour * 3_600_000_000)
                for at in ("2027-03-11T01:00:00", "2027-03-15T12:00:00"):
                    with self.subTest(closes_at=closes_at, shop=shop, at=at):
                        closing = story.closing(moment(shop, at))
                        came = list(run.arrived([sent.line for sent in story.sent]))
                        said = run.judge(came, SHOPS, LIMITS | {"closes_at": closes_at}, closing=closing)
                        self.assertEqual(run.unbalanced(came, said.rows, said.booked, said.totals, closing["at_us"], SHOPS, closes_at, LIMITS["fee_per_mille"]), [])
                        self.assertTrue(all(row[6] is not None for row in said.booked))
                self.both(story, story.closing(moment(shop, "2027-04-15T12:00:00")), LIMITS | {"closes_at": closes_at})

    def test_14_large_sums_stay_whole(self):
        """Larger than anything that can come, and so that a division with a comma would be rounded up to the next cent."""
        rows = [("north", "2027-03-10", number, 1, 1_600_000_000_000_000 + 19 * (number == 1), "x") for number in range(1, 121)]
        for one in engine.all_of_them():
            db = one()
            db.table("booked", [("shop", "text"), ("shop_day", "text"), ("place", "whole"), ("booked_us", "whole"), ("cents", "whole"), ("line_print", "text")], rows)
            db.table("versions", [("shop", "text"), ("shop_day", "text"), ("version", "whole"), ("made_us", "whole")], [("north", "2027-03-10", 1, 1)])
            db.table("limits", [("fee_per_mille", "whole"), ("other", "whole")], [(25, 0)])
            db.rule("totals", (run.ROOT / "rules" / "totals.sql").read_text(encoding="utf-8"))
            total = 120 * 1_600_000_000_000_000 + 19
            self.assertEqual(db.ask("select cents, fee_cents from totals"), [(total, (total * 25 + 500) // 1000)], one.name)

    def test_19_a_day_without_orders_has_a_total_that_says_so(self):
        story = Story()
        story.order(placed="2027-03-10T12:00:00")
        closing = story.closing(moment("north", "2027-03-13T07:00:00"))
        said = self.books(deliver(story), closing, SHOPS)
        north = [row for row in said.totals if row[0] == "north"]
        nothing = (1, 0, 0, 0)
        self.assertEqual([(row[1], row[2], *row[4:7]) for row in north], [("2027-03-08", *nothing), ("2027-03-09", *nothing), ("2027-03-10", 1, 1, 1250, 31), ("2027-03-11", *nothing), ("2027-03-12", *nothing)])
        self.assertEqual({row[7] for row in north if row[4] == 0}, {NOTHING})
        # A shop of which nothing ever came has them as well.
        self.assertEqual({row[0] for row in said.totals}, set(SHOPS))

    def test_19_a_day_without_orders_wherever_the_shop_is(self):
        """At 6 in the morning its day is closed, whatever day it is in UTC."""
        story = Story()
        for zone, utc in (("Pacific/Kiritimati", "2027-03-09T16:00"), ("Asia/Tokyo", "2027-03-09T21:00"), ("Europe/London", "2027-03-10T06:00"), ("Pacific/Honolulu", "2027-03-10T16:00"), ("Pacific/Pago_Pago", "2027-03-10T17:00")):
            for before, days in ((1, ["2027-03-08"]), (0, ["2027-03-08", "2027-03-09"])):
                said = self.books(deliver(story), story.closing(feed.micros(utc) - before), {"island": [["2027-03-08", zone]]})
                with self.subTest(zone=zone, before=before):
                    self.assertEqual([row[1] for row in said.totals], days)

    def test_the_days_on_which_clocks_are_changed(self):
        story = Story()
        for shop, days in (("north", ("2027-03-27", "2027-03-28", "2027-03-29")), ("harbour", ("2027-03-13", "2027-03-14", "2027-03-15")), ("plaza", ("2027-03-27", "2027-03-28"))):
            for day in days:
                for time in ("00:00:00", "00:59:59", "04:00:00", "23:59:59"):
                    story.order(shop, f"{day}T{time}")
        story.order("north", "2027-03-28T12:00:00", received="2027-03-29T06:00:00", late=1)
        story.order("harbour", "2027-03-14T12:00:00", received="2027-03-15T06:00:00", late=1)
        totals = self.at(story, "2027-04-02T12:00:00")
        self.assertEqual([value[0] for value in self.versions(totals, "2027-03-28")], [4, 5])
        self.assertEqual([value[0] for value in self.versions(totals, "2027-03-14", "harbour")], [4, 5])

    def test_only_what_is_valid_counts(self):
        story = Story()
        first = story.order(number="N-1", cents=1000)
        story.again(first)
        story.contradicted(first, feed.body("N-2", first.placed_us, 5))
        story.order(number="N-1", cents=7, verdict="bad", reason="number used")
        story.unreadable("north", "not an object", b"[]")
        arrived = deliver(story, doubled=0.5, broken=0.5, shuffled=True)
        self.assertEqual(self.versions(self.at(story, "2027-03-11T07:00:00", deliveries=arrived), "2027-03-10"), [(1, 1000, 25)])

    def test_a_fingerprint_is_of_exactly_these_lines(self):
        def prints(orders, shuffled=False):
            story = Story()
            for place, cents in enumerate(orders):
                story.order(placed=f"2027-03-10T12:00:{place:02}", cents=cents, number=f"N-{place}")
            said = self.books(deliver(story, shuffled=shuffled), story.closing(moment("north", "2027-03-11T07:00:00")), SHOPS)
            return next(row[7] for row in said.totals if row[:2] == ("north", "2027-03-10")), story

        one, story = prints([1, 2, 3])
        self.assertEqual(one, hashlib.sha256("\n".join(sorted(sent.line[:64].decode() for sent in story.sent)).encode()).hexdigest())
        self.assertEqual(one, prints([1, 2, 3], shuffled=True)[0])
        # The same sum and the same number of orders, and other lines.
        self.assertEqual(len({one, *(prints(orders)[0] for orders in ([1, 2], [1, 2, 4], [3, 2, 1], [2, 2, 2], [1, 2, 3, 0], []))}), 7)

    @staticmethod
    def whole(db, a, b):
        """An engine that breaks says so instead of an answer."""
        try:
            return db.ask(f"select whole({a}, {b})")[0][0]
        except Exception:
            return "broke"

    def test_the_same_function_in_every_engine(self):
        for one in engine.all_of_them():
            db = one()
            db.table("texts", [("shop", "text"), ("said", "text")], [("a", "y"), ("a", "x"), ("a", "y"), ("b", None), ("c", ""), ("c", None)])
            found = dict(db.ask("select shop, fingerprint(said) from texts group by shop"))
            self.assertEqual(found, {shop: hashlib.sha256(text).hexdigest() for shop, text in (("a", b"x\ny\ny"), ("b", b""), ("c", b""))}, one.name)
            # Rounded down, also below zero, and nothing if there is nothing to divide by.
            asked = [(0, 1000), (999, 1000), (1000, 1000), (2**53 + 1, 1), ("null", 1000), (-1, 1000), (-1999, 1000), (-1000, 1000), (7, -2), (-7, -2), (5, 0), (5, "null")]
            self.assertEqual([self.whole(db, a, b) for a, b in asked], [0, 0, 1, 2**53 + 1, None, -1, -2, -1, -4, 3, None, None], one.name)

    def test_00_totals_that_cannot_be_right(self):
        """Whatever the rules say, the totals have to be what is valid."""
        story = Story()
        for cents in (1000, 2000):
            story.order(placed="2027-03-10T12:00:00", cents=cents)
        story.order(placed="2027-03-10T14:00:00", received="2027-03-11T06:00:00", cents=4000, late=1)
        story.order(placed="2027-03-11T14:00:00", cents=8000)
        story.unreadable("north", "not an object", b"[]")
        at_us = moment("north", "2027-03-12T07:00:00")
        shops = {"north": SHOPS["north"]}
        came = list(run.arrived([delivery.line for delivery in deliver(story)]))
        rows, booked, totals = self.books(deliver(story), story.closing(at_us), shops)
        self.assertEqual(run.unbalanced(came, rows, booked, totals, at_us, shops, "06:00", 25), [])
        self.assertEqual([row[1:6] for row in totals[2:]], [("2027-03-10", 1, moment("north", "2027-03-11T06:00"), 2, 3000), ("2027-03-10", 2, moment("north", "2027-03-12T06:00"), 3, 7000), ("2027-03-11", 1, moment("north", "2027-03-12T06:00"), 1, 8000)])

        def other(rows_of, place, column, value):
            changed = [list(row) for row in rows_of]
            changed[place][column] = value
            return changed

        for what, (changed_booked, changed_totals) in {
            "an order is not booked": (booked[1:], totals),
            "an order is booked twice": ([*booked, booked[0]], totals),
            "something else is booked": (other(booked, 0, 0, 5), totals),
            "for another shop": (other(booked, 0, 1, "plaza"), totals),
            "under another number": (other(booked, 0, 2, 9), totals),
            "for another day": (other(booked, 0, 3, "2027-03-11"), totals),
            "with other cents": (other(booked, 0, 4, 1001), totals),
            "with the fingerprint of another line": (other(booked, 0, 5, "b" * 64), totals),
            "after the closing": (other(booked, 3, 6, at_us + 1), totals),
            "a moment too early": (other(booked, 0, 6, booked[0][6] - 1), totals),
            "a moment too late": (other(booked, 0, 6, booked[0][6] + 1), totals),
            "when its own day closed, although it was late": (other(booked, 2, 6, booked[0][6]), totals),
            "never": (other(booked, 0, 6, None), totals),
            "an order less": (booked, other(totals, 3, 4, 2)),
            "a cent more": (booked, other(totals, 3, 5, 7001)),
            "a cent more of fee": (booked, other(totals, 3, 6, totals[3][6] + 1)),
            "the fingerprint of nothing": (booked, other(totals, 3, 7, NOTHING)),
            "the newest version is gone": (booked, totals[:3] + totals[4:]),
            "the first version is gone": (booked, totals[:2] + totals[3:]),
            "a day is gone": (booked, totals[:4]),
            "a day without orders is gone": (booked, totals[1:]),
            "a day without orders has one": (booked, other(totals, 0, 4, 1)),
            "a day more": (booked, [*totals, ("north", "2027-03-12", 1, at_us, 0, 0, 0, NOTHING)]),
            "a day before the first one": (booked, [("north", "2027-03-07", 1, moment("north", "2027-03-08T06:00"), 0, 0, 0, NOTHING), *totals]),
            "another shop": (booked, other(totals, 0, 0, "plaza")),
            "made a moment later": (booked, other(totals, 2, 3, totals[2][3] + 1)),
            "a version twice": (booked, [*totals[:4], totals[3], *totals[4:]]),
            "a version ahead of time": (booked, other(totals, 4, 3, at_us + 1)),
            "two versions of one moment": (booked, other(totals, 3, 3, totals[2][3])),
        }.items():
            with self.subTest(what):
                self.assertTrue(run.unbalanced(came, rows, changed_booked, changed_totals, at_us, shops, "06:00", 25))

    def test_00_an_engine_that_is_wrong_publishes_nothing(self):
        """Whatever becomes of the rules in an engine, the run does not believe it."""
        def a_cent_more(table, rows):
            return [(*row[:5], row[5] + 1, *row[6:]) if table == "totals" and row[4] else row for row in rows]

        def one_less(table, rows):
            return rows[1:] if table == "booked" else rows

        def without_empty_days(table, rows):
            return [row for row in rows if table != "totals" or row[4]]

        def never_booked(table, rows):
            return [(*row[:6], None) if table == "booked" else row for row in rows]

        def another_day(table, rows):
            return [(*row[:3], "2027-03-11", *row[4:]) if table == "booked" else row for row in rows]

        def a_fee_more(table, rows):
            return [(*row[:6], row[6] + 1, row[7]) if table == "totals" else row for row in rows]

        def the_print_of_nothing(table, rows):
            return [(*row[:7], hashlib.sha256(b"").hexdigest()) if table == "totals" and row[4] else row for row in rows]

        def another_line(table, rows):
            return [(*row[:5], "b" * 64, row[6]) if table == "booked" else row for row in rows]

        for wrong in (a_cent_more, one_less, without_empty_days, never_booked, another_day, a_fee_more, the_print_of_nothing, another_line, None):
            class Engine(engine.Sqlite):
                def ask(self, question, wrong=wrong):
                    rows = super().ask(question)
                    return wrong(question.split(" from ")[1].split()[0], rows) if wrong else rows

            with self.subTest(wrong and wrong.__name__), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS, Engine)
                pipeline.take([story.order().line, story.order("plaza").line])
                done = pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
                self.assertEqual((bool(done.problems), done.totals is None, (pipeline.folder / "totals").exists(), (pipeline.folder / "booked").exists()), (True, True, False, False) if wrong else (False, False, True, True))

    def test_00_days_that_an_engine_has_lost(self):
        """Without a row of days an order has no moment at which it is booked, and is in no total."""
        class Engine(engine.Sqlite):
            def table(self, name, columns, rows):
                rows = list(rows)
                super().table(name, columns, [row for row in rows if row[:2] != ("north", "2027-03-11")] if name == "shop_days" else rows)

        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS, Engine)
            pipeline.take([story.order().line, story.order(received="2027-03-11T07:00:00", late=1).line])
            done = pipeline.run(story.closing(moment("north", "2027-03-13T07:00:00")))
            self.assertIn("1 orders are booked at a wrong moment, the first is at place 2", done.problems)
            self.assertIsNone(done.totals)

    def test_00_an_engine_that_has_other_days_publishes_nothing(self):
        """Its verdicts, what it books and its totals all fit each other. Only the day is not the one in which the order was placed."""
        midnight = moment("north", "2027-03-10T11:00:00")

        class Engine(engine.Sqlite):
            def table(self, name, columns, rows):
                rows = list(rows)
                if name == "shop_days":
                    # For this engine 10 March ends at 11 in the morning, and 11 March begins then.
                    rows = [(*row[:3], midnight, *row[4:]) if row[:2] == ("north", "2027-03-10") else (*row[:2], midnight, *row[3:]) if row[:2] == ("north", "2027-03-11") else row for row in rows]
                super().table(name, columns, rows)

        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS, Engine)
            pipeline.take([story.order(placed="2027-03-10T10:00:00").line, story.order(placed="2027-03-10T12:00:00").line])
            done = pipeline.run(story.closing(moment("north", "2027-03-13T07:00:00")))
            self.assertIn("1 orders are on a wrong day, the first is at place 2", done.problems)
            self.assertEqual((done.totals, (pipeline.folder / "totals").exists()), (None, False))

    def test_the_page_of_a_run_ends_red_when_something_does_not_fit(self):
        """It ends with 1 if the second opinion differs or a total cannot be traced."""
        for what, patch, code, said in (
            ("all is well", "", 0, "says the same of every total"),
            ("a run that is red", "from pipeline import run; run.problems = lambda *_: ['it is red']", 1, "it is red"),
            ("a difference", "opinion.differences = lambda *_: ['one differs']", 1, "one differs"),
            ("a total that does not fit", "trace.trace = lambda *_: (False, ['IT DOES NOT FIT: cents'])", 1, "IT DOES NOT FIT: cents"),
        ):
            with self.subTest(what):
                program = f"import runpy, sys\nsys.path[:0] = ['.', 'tests']\nfrom second import opinion, trace\n{patch}\nrunpy.run_path('tests/show.py', run_name='__main__')\n"
                done = subprocess.run([sys.executable, "-B", "-c", program], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual((done.returncode, done.stderr, said in done.stdout), (code, "", True))

    def test_25_what_differs_from_what_was_published(self):
        rows = [["north", "2027-03-10", 1, 1000, 2, 300, 8, "a" * 64], ["plaza", "2027-03-10", 1, 1001, 0, 0, 0, NOTHING]]
        self.assertEqual((run.differ((rows, 2000), rows), run.differ(None, rows)), ([], []))
        for place in (0, 1):
            for column, value in enumerate(("harbour", "2027-03-11", 2, 5, 9, 9, 9, "b" * 64)):
                changed = [list(row) for row in rows]
                changed[place][column] = value
                with self.subTest(place=place, column=column):
                    self.assertIn(f"{rows[place][0]} 2027-03-10: version 1 was published, and has changed or is gone", run.differ((rows, 2000), changed))
            self.assertEqual(len(run.differ((rows, 2000), rows[:place] + rows[place + 1 :])), 1)
        for made, said in ((1999, 1), (2000, 1), (2001, 0)):
            with self.subTest(made=made):
                found = run.differ((rows, 2000), [*rows, ["north", "2027-03-10", 2, made, 3, 400, 10, "c" * 64]])
                self.assertEqual(found, ["north 2027-03-10: version 2 would have been made before the last closing"] * said)

    def test_25_a_shop_with_days_that_have_closed_is_red(self):
        """Its totals would have had to be there at the last closing. From a day on that has not closed yet it is fine."""
        for first, red in (("2027-03-10", True), ("2027-03-11", False)):
            with self.subTest(first), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                pipeline.take([story.order().line])
                self.assertEqual(pipeline.run(story.closing(moment("north", "2027-03-12T05:00:00"))).problems, [])
                pipeline.shops = SHOPS | {"island": [[first, "Europe/London"]]}
                closing = story.closing(moment("north", "2027-03-12T07:00:00"))
                closing["numbers"]["island"] = 0
                done = pipeline.run(closing)
                self.assertEqual((bool(done.problems), done.totals is None), (red, red), done.problems)
                self.assertTrue(all("would have been made before the last closing" in problem for problem in done.problems))

    def test_25_runs_without_a_closing_make_nothing_forgotten(self):
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, dict(LIMITS))
            pipeline.take([story.order().line])
            pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
            for _ in range(4):
                self.assertEqual(pipeline.run().problems, [])
            pipeline.limits["fee_per_mille"] = 26
            # Without a closing there are no totals, so nothing is said.
            self.assertEqual(pipeline.run().problems, [])
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-03-13T07:00:00"))).problems, ["north 2027-03-10: version 1 was published, and has changed or is gone"])

    def test_the_same_totals_are_the_same_file(self):
        rows = [[shop, f"2027-03-{day:02}", version, 5, day, 100 * version, 0, "x"] for shop in SHOPS for day in range(1, 29) for version in (1, 2, 3)]
        mixed = random.Random(1).sample(rows, len(rows))
        for _, store_of in KINDS[1:]:
            self.assertEqual(store_of.of_rows(run.TOTALS, mixed), store_of.of_rows(run.TOTALS, rows))
            self.assertEqual(store_of.rows(store_of.of_rows(run.TOTALS, mixed)), sorted(rows))

    def test_every_total_goes_back_to_raw_lines(self):
        for engine_of, store_of in KINDS:
            with self.subTest(engine_of.name), tempfile.TemporaryDirectory() as folder:
                story = feed.everything(7, SIZE, opened="2027-03-08")
                arrived = deliver(story, doubled=0.2, broken=0.1, shuffled=True)
                pipeline = run.Pipeline(folder, SHOPS, LIMITS, engine_of, store_of)
                for begin in range(0, len(arrived), 50):
                    pipeline.take([delivery.line for delivery in arrived[begin : begin + 50]])
                done = pipeline.run(story.closing(moment("north", "2027-05-01T12:00:00")))
                self.assertEqual(done.problems, [])
                raw = [line for path in sorted((pipeline.folder / "raw").iterdir()) for line in store_of.lines(path.read_bytes())]
                booked = store_of.rows(next((pipeline.folder / "booked").iterdir()).read_bytes())
                self.assertGreater(sum(row[2] > 1 for row in done.totals), 5)
                published = opinion.Published(folder)
                for shop, day, version, made, orders, cents, fee, lines_print in done.totals:
                    self.assertTrue(trace.trace(published, shop, day, version, LIMITS)[0])
                    places = [row[0] for row in booked if row[1] == shop and row[3] == day and row[6] <= made]
                    lines = [opinion.line_of(raw[place - 1]) for place in places]
                    self.assertEqual({line["shop"] for line in lines} - {shop}, set())
                    sums = sum(opinion.order_of(line["body"])[1] for line in lines)
                    self.assertEqual((len(lines), sums, (sums * 25 + 500) // 1000), (orders, cents, fee))
                    self.assertEqual(hashlib.sha256("\n".join(sorted(line["print"] for line in lines)).encode()).hexdigest(), lines_print)

    def test_closing_after_closing_everything_at_once(self):
        """Lines come in any order, doubled and spoiled, and each morning the totals are made. They are what really happened, a program
        that shares nothing with the pipeline says the same, and what was published once never changes."""
        for engine_of, store_of in KINDS:
            seed = int.from_bytes(os.urandom(4))
            with self.subTest(seed=seed, engine=engine_of.name), tempfile.TemporaryDirectory() as folder:
                # Two of them at the moment when the days of a shop close.
                asked = [moment(shop, local) for shop, local in (("plaza", "2027-03-12T08:00:00"), ("north", "2027-03-15T06:00:00"), ("plaza", "2027-03-18T23:59:59"), ("harbour", "2027-03-24T06:00:00"), ("plaza", "2027-03-29T08:00:00"), ("plaza", "2027-05-10T08:00:00"))]
                story = feed.everything(seed, SIZE, opened="2027-03-08", asked=asked)
                pipeline = run.Pipeline(folder, SHOPS, LIMITS, engine_of, store_of)
                waiting, published = deliver(story, doubled=0.15, broken=0.08, shuffled=True), {}
                for at_us in asked:
                    closing = story.closing(at_us)
                    # What was announced has to be there. Some of the rest is there as well.
                    now = [one for one in waiting if story.sent[one.place_in_story].n <= closing["numbers"].get(story.sent[one.place_in_story].shop, 0) or story.chance.random() < 0.1]
                    waiting = [one for one in waiting if one not in now]
                    pipeline.take([one.line for one in now])
                    done = pipeline.run(closing)
                    self.assertEqual(done.problems, [])
                    self.assertEqual([tuple(row) for row in done.totals], count.totals(story, closing["at_us"], FIRST))
                    self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])
                    for row in done.totals:
                        self.assertEqual(published.setdefault(tuple(row[:3]), row), row)
                    self.assertLessEqual(published.keys(), {tuple(row[:3]) for row in done.totals})
                self.assertGreater(max(collections.Counter(key[:2] for key in published).values()), 1)

    def test_22_nothing_is_published_that_nobody_can_vouch_for(self):
        for what, closing in (("a number is missing", {"north": 3}), ("a number is too much", {"north": 1})):
            with self.subTest(what), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                pipeline.take([story.order().line, story.order().line])
                done = pipeline.run({"at_us": moment("north", "2027-03-12T07:00:00"), "numbers": dict.fromkeys(SHOPS, 0) | closing})
                self.assertEqual((len(done.problems), done.totals, (pipeline.folder / "totals").exists()), (1, None, False))
                self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), ["no run has published totals"])
                # And the next one, with the right numbers, is fine: four days each in London and Madrid. In New York it is still night.
                self.assertEqual(len(pipeline.run({"at_us": moment("north", "2027-03-12T07:00:00"), "numbers": dict.fromkeys(SHOPS, 0) | {"north": 2}}).totals), 4 + 4 + 3)

    def test_25_what_was_published_stays(self):
        def first_run(folder):
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
            pipeline.take([story.order(cents=1000).line, story.order("plaza", cents=10).line])
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00"))).problems, [])
            return story, pipeline

        later = {"2027-03-13T07:00:00": 0, "2027-03-12T07:00:00": 0}
        for what, change in {
            "another hour": lambda pipeline: pipeline.limits.update(closes_at="07:00"),
            "another fee": lambda pipeline: pipeline.limits.update(fee_per_mille=26),
            "another clock": lambda pipeline: pipeline.shops.update(plaza=[["2027-03-08", "Europe/London"]]),
            "a shop is gone": lambda pipeline: pipeline.shops.pop("harbour"),
            "a shop begins later": lambda pipeline: pipeline.shops.update(north=[["2027-03-09", "Europe/London"]]),
            "nothing": lambda pipeline: None,
        }.items():
            for at in later:
                with self.subTest(f"{what}, {at}"), tempfile.TemporaryDirectory() as folder:
                    story, pipeline = first_run(folder)
                    pipeline.limits, pipeline.shops = dict(LIMITS), dict(SHOPS)
                    change(pipeline)
                    done = pipeline.run(story.closing(moment("north", at)))
                    self.assertEqual((bool(done.problems), done.totals is None), (what != "nothing", what != "nothing"), done.problems)
                    # Another hour or clock can change a verdict as well. All else is seen in the totals alone.
                    self.assertTrue(any("was published" in problem for problem in done.problems) or what == "nothing")
                    self.assertTrue(all("was published" in problem or "verdicts are not what they were" in problem for problem in done.problems))

    def test_25_what_was_published_last_stays_as_well(self):
        """Only the second version has an order that is 20 days old. Then 10 days are the limit."""
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, dict(LIMITS))
            pipeline.take([story.order().line])
            first = pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
            pipeline.take([story.order(received="2027-03-30T12:00:00", late=1).line])
            second = pipeline.run(story.closing(moment("north", "2027-03-31T07:00:00")))
            self.assertEqual((first.problems, second.problems, len(self.versions_of(first)), len(self.versions_of(second))), ([], [], 1, 2))
            pipeline.limits["oldest_days"] = 10
            gone = ["1 verdicts are not what they were, the first is at place 2", "north 2027-03-10: version 2 was published, and has changed or is gone"]
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-04-01T07:00:00"))).problems, gone)
            # A red run in between does not make it forgotten.
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-04-01T07:00:00"))).problems, gone)
            pipeline.limits["oldest_days"] = 35
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-04-01T07:00:00"))).problems, [])

    @staticmethod
    def versions_of(result, shop="north", day="2027-03-10"):
        return [row for row in result.totals if row[:2] == (shop, day)]

    def forged(self, pipeline, change, rows=None, names=None, kind="totals"):
        """The last list says something else, and names another file that fits it, under the name that its run would have given it."""
        path = max((pipeline.folder / "runs").iterdir())
        said = json.loads(path.read_text())
        if rows is not None:
            data = store.Plain.of_rows(names or (run.TOTALS if kind == "totals" else run.BOOKED), rows)
            name = f"{path.stem}-{run._print(data)[:16]}.txt"
            (pipeline.folder / kind / name).write_bytes(data)
            said[kind] = {"file": name, "sha256": run._print(data)}
        change(said)
        path.unlink()
        path.write_bytes(run._written(said))

    def test_18_the_last_totals_come_out_once_more_or_are_red(self):
        """Whoever can change the last totals can also change the last list. Nobody else has seen it, so it is made once more."""
        exchanged = [run.TOTALS[at] for at in (0, 1, 2, 3, 5, 4, 6, 7)]

        def nothing(said):
            pass

        def none(said):
            said.update(closing=None, booked=None, totals=None)

        def hidden(said):
            said.update(booked=None, totals=None, problems=["north 2027-03-10: version 1 was published, and has changed or is gone"])

        def column(at, value):
            return lambda rows: [[*row[:at], value if row[4] else row[at], *row[at + 1 :]] for row in rows]

        # Each is red for a reason of its own. Otherwise another check could hide that this one is gone.
        no_totals = "cannot be worked out once more: TypeError"
        why = {"the totals are hidden": no_totals, "the totals are left out": no_totals, "an endless closing": "has a closing that is none, or whose moment has not come by the clock of this machine"}
        cases = {
            "nothing is published": (none, None, None), "the totals are hidden": (hidden, None, None), "the totals are left out": (lambda said: said.update(totals=None), None, None),
            "another closing": (lambda said: said["closing"].update(at_us=said["closing"]["at_us"] + 86_400_000_000), None, None),
            "an endless closing": (lambda said: said["closing"].update(at_us=10**30), None, None), "another fee": (lambda said: said["limits"].update(fee_per_mille=26), None, None),
            "a shop less": (lambda said: said["shops"].pop("plaza"), None, None), "other names": (nothing, lambda rows: rows, exchanged),
            "without the days that have no orders": (nothing, lambda rows: [row for row in rows if row[4]], None), "a day less": (nothing, lambda rows: [row for row in rows if row[1] != "2027-03-10"], None),
            "a total twice": (nothing, lambda rows: [*rows, rows[0]], None), "another order of rows": (nothing, lambda rows: rows[::-1], None),
            **{f"another {run.TOTALS[at][0]}": (nothing, column(at, value), None) for at, value in ((0, "harbour"), (1, "2027-03-11"), (2, 2), (3, 5), (4, 9), (5, 9), (6, 9), (7, "b" * 64))},
        }
        for what, (change, of_rows, names) in cases.items():
            for closing in (None, "2027-03-13T07:00:00"):
                with self.subTest(what, closing=closing), tempfile.TemporaryDirectory() as folder:
                    story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                    pipeline.take([story.order().line])
                    last = pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
                    rows = store.Plain.rows(next((pipeline.folder / "totals").iterdir()).read_bytes())
                    self.forged(pipeline, change, of_rows and of_rows(rows), names)
                    # A run without a closing could have been the last one. Only whoever has seen the list knows better.
                    for witness in (last.witness,) if change is none else (None, "", last.witness):
                        reason = "is not the one that the witness has seen" if witness else why.get(what, "is not what comes out of the same lines once more")
                        with self.assertRaisesRegex(run.Red, f"^the last list {reason}$"):
                            pipeline.run(closing and story.closing(moment("north", closing)), witness)

    def test_18_the_last_booked_orders_come_out_once_more_or_are_red(self):
        for what, of_rows in (("one less", lambda rows: rows[1:]), ("another moment", lambda rows: [[*row[:6], row[6] + 1] for row in rows]), ("another fingerprint", lambda rows: [[*row[:5], "b" * 64, row[6]] for row in rows])):
            with self.subTest(what), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                pipeline.take([story.order().line])
                pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
                rows = store.Plain.rows(next((pipeline.folder / "booked").iterdir()).read_bytes())
                self.forged(pipeline, lambda said: None, of_rows(rows), kind="booked")
                with self.assertRaisesRegex(run.Red, "^the last list is not what comes out of the same lines once more$"):
                    pipeline.run()

    def test_18_a_run_without_verdicts_is_red(self):
        """Also if somebody has seen its list."""
        with tempfile.TemporaryDirectory() as folder:
            pipeline = run.Pipeline(folder, SHOPS, LIMITS)
            pipeline.take([Story().order().line])
            pipeline.run()
            self.forged(pipeline, lambda said: said.update(verdicts=None))
            seen = run._print((pipeline.folder / "runs" / "000001.json").read_bytes())
            with self.assertRaisesRegex(run.Red, "^runs/'000001.json' cannot be read, or a file that it names is gone$"):
                pipeline.run(witness=seen)

    def test_18_a_list_of_the_version_before_that_somebody_has_seen_goes_on(self):
        """It was written before there were totals, and names none. Unseen it is red, as any list of another version."""
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
            pipeline.take([story.order().line])
            pipeline.run()
            path = pipeline.folder / "runs" / "000001.json"
            said = json.loads(path.read_text())
            del said["booked"], said["totals"]
            path.unlink()
            path.write_bytes(run._written(said | {"program": "the one before"}))
            closing = story.closing(moment("north", "2027-03-12T07:00:00"))
            with self.assertRaisesRegex(run.Red, "^the last list was written by another version of the program"):
                pipeline.run(closing)
            done = pipeline.run(closing, run._print(path.read_bytes()))
            self.assertEqual((done.problems, bool(done.totals)), ([], True))

    def test_18_rows_of_another_form_are_red(self):
        """Somebody has seen the list, and the verdicts that it names are no rows. That is red, and nothing breaks."""
        for row in (7, "x" * len(run.VERDICTS)):
            with self.subTest(row=row), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                pipeline.take([story.order().line])
                pipeline.run()
                path = pipeline.folder / "runs" / "000001.json"
                data = store.Plain.of_rows(run.VERDICTS, [row])
                name = f"000001-{run._print(data)[:16]}.txt"
                (pipeline.folder / "verdicts" / name).write_bytes(data)
                said = json.loads(path.read_text()) | {"verdicts": {"file": name, "sha256": run._print(data)}}
                path.unlink()
                path.write_bytes(run._written(said))
                with self.assertRaisesRegex(run.Red, "^the verdicts of run 1 have another form$"):
                    pipeline.run(witness=run._print(path.read_bytes()))

    def test_whoever_asks_has_the_settings_of_the_second_opinion(self):
        """A run with another fee than the one in the repository: both programs say so."""
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS | {"fee_per_mille": 30})
            pipeline.take([story.order(cents=1000).line])
            self.assertEqual(pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00"))).problems, [])
            code, words = self.asked(folder, "north", "2027-03-10", "1")
            self.assertEqual((code, words[-1]), (1, "IT DOES NOT FIT: fee"))
            self.assertTrue(opinion.differences(folder, SHOPS, LIMITS))

    def asked(self, folder, *words, name="trace.py"):
        """What a program of the second opinion says. It never breaks."""
        done = subprocess.run([sys.executable, "-B", str(ROOT / "second" / name), str(folder), *words], capture_output=True, text=True)
        self.assertEqual(done.stderr, "")
        return done.returncode, done.stdout.strip().split("\n")

    def test_whoever_asks_gets_the_lines(self):
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
            pipeline.take([story.order(number="N-1", cents=1000).line, story.order("plaza", number="P-1", cents=3).line])
            pipeline.take([story.order(number="N-2", cents=500, received="2027-03-11T09:00:00", late=1).line, b"spoiled"])
            pipeline.run(story.closing(moment("north", "2027-03-13T07:00:00")))
            code, said = self.asked(folder, "north", "2027-03-10", "1")
            self.assertEqual((code, len(said)), (0, 4))
            self.assertRegex(said[1], "^raw/000001-[0-9a-f]{16}.txt, line 1: north number 1, order N-1, 1000 cents, [0-9a-f]{64}$")
            code, said = self.asked(folder, "north", "2027-03-10", "2")
            self.assertEqual((code, len(said)), (0, 5))
            self.assertRegex(said[0], "^north 2027-03-10, version 2: 2 orders, 1500 cents, 38 of them fee, [0-9a-f]{64}$")
            self.assertRegex(said[2], "^raw/000002-[0-9a-f]{16}.txt, line 1: north number 2, order N-2, 500 cents, [0-9a-f]{64}$")
            self.assertRegex(said[3], "^2 lines, 1500 cents, 38 of them fee, [0-9a-f]{64}$")
            self.assertEqual(said[4], "It fits.")
            self.assertEqual(self.asked(folder, "north", "2027-03-09", "1"), (0, [f"north 2027-03-09, version 1: 0 orders, 0 cents, 0 of them fee, {NOTHING}", f"0 lines, 0 cents, 0 of them fee, {NOTHING}", "It fits."]))
            self.assertEqual(self.asked(folder, "north", "2027-03-10", "3"), (1, ["there is no version 3 of north 2027-03-10"]))
            # A run without a closing, and a red one, publish nothing. What was published before is still there.
            pipeline.run()
            self.assertEqual(self.asked(folder, "north", "2027-03-10", "2")[0], 0)

    def test_whoever_asks_sees_what_does_not_fit(self):
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
            pipeline.take([story.order(cents=1000).line, story.order(cents=1000, placed="2027-03-11T12:00:00").line, story.order(cents=500).line, b"spoiled"])
            pipeline.run(story.closing(moment("north", "2027-03-13T07:00:00")))
            lists = (pipeline.folder / "runs" / "000001.json").read_bytes()
            booked = store.Plain.rows(next((pipeline.folder / "booked").iterdir()).read_bytes())
            totals = store.Plain.rows(next((pipeline.folder / "totals").iterdir()).read_bytes())
            mine = next(at for at, row in enumerate(totals) if row[:3] == ["north", "2027-03-10", 1])

            def total(column, value):
                return [*totals[:mine], [*totals[mine][:column], value, *totals[mine][column + 1 :]], *totals[mine + 1 :]]

            first = next(at for at, row in enumerate(booked) if row[0] == 1)
            for what, kind, rows, said in (
                ("an order less", "booked", [row for row in booked if row[0] != 1], "IT DOES NOT FIT: orders, cents, fee, fingerprint"),
                ("an order twice", "booked", [*booked, booked[first]], "IT DOES NOT FIT: orders, cents, fee, fingerprint"),
                ("another line with the same cents", "booked", [[2, *row[1:]] if row[0] == 1 else row for row in booked], "IT DOES NOT FIT: fingerprint"),
                ("a line that is spoiled", "booked", [[4, *row[1:]] if row[0] == 1 else row for row in booked], "line 4 is spoiled"),
                ("an order that is booked nowhere", "booked", [[*row[:6], None] if row[0] == 1 else row for row in booked], "IT DOES NOT FIT: orders, cents, fee, fingerprint"),
                ("a line that is not there", "booked", [[99, *row[1:]] if row[0] == 1 else row for row in booked], "what was published cannot be read: IndexError"),
                ("an order more", "totals", total(4, 3), "IT DOES NOT FIT: orders"), ("a cent more", "totals", total(5, 1501), "IT DOES NOT FIT: cents"),
                ("another fee", "totals", total(6, 777), "IT DOES NOT FIT: fee"), ("another fingerprint", "totals", total(7, "b" * 64), "IT DOES NOT FIT: fingerprint"),
            ):
                with self.subTest(what):
                    (pipeline.folder / "runs" / "000001.json").write_bytes(lists)
                    self.forged(pipeline, lambda said: None, rows, kind=kind)
                    code, words = self.asked(folder, "north", "2027-03-10", "1")
                    self.assertEqual((code, words[-1].endswith(said)), (1, True), words[-1])
            # A file that is not the one that was listed, and a folder that is none.
            (pipeline.folder / "runs" / "000001.json").write_bytes(lists)
            path = next((pipeline.folder / "raw").iterdir())
            path.write_bytes(path.read_bytes().replace(b"A", b"B", 1))
            code, words = self.asked(folder, "north", "2027-03-10", "1")
            self.assertEqual((code, words[-1].endswith("is not the file that was listed")), (1, True))
            self.assertEqual(self.asked(folder, "north", "2027-03-10", "x"), (1, ["what was published cannot be read: ValueError"]))
            self.assertEqual(self.asked(pathlib.Path(folder, "nowhere"), "north", "2027-03-10", "1"), (1, ["no run has published totals"]))

    def test_18_totals_that_were_changed_are_red(self):
        for kind in ("totals", "booked"):
            for what in ("changed", "gone"):
                with self.subTest(f"{kind} {what}"), tempfile.TemporaryDirectory() as folder:
                    story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
                    pipeline.take([story.order().line])
                    pipeline.run(story.closing(moment("north", "2027-03-12T07:00:00")))
                    path = next((pipeline.folder / kind).iterdir())
                    data = path.read_bytes()
                    path.unlink()
                    if what == "changed":
                        # The sums still fit, but it is no longer said which lines are in them.
                        path.write_bytes(re.sub(rb'"[0-9a-f]{64}"', b'"' + b"0" * 64 + b'"', data, count=1))
                        self.assertNotEqual(path.read_bytes(), data)
                    reason = f"the {kind} of run 1 were changed" if what == "changed" else "runs/'000001.json' cannot be read, or a file that it names is gone"
                    with self.assertRaisesRegex(run.Red, f"^{re.escape(reason)}$"):
                        pipeline.run()


if __name__ == "__main__":
    import unittest

    unittest.main()
