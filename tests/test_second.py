"""The second opinion: it reads as strictly as the pipeline by a reader of its own, and it sees whatever is changed in a total."""

import importlib.util
import json
import os
import pathlib
import random
import shutil
import subprocess
import sys
import tempfile

import looks
import test_line
from lab import LIMITS, ROOT, Lab, count, feed, run

from outside.feed import Story, moment
from pipeline import line, reader, store
from second import opinion

SHOPS = {"north": [["2027-03-08", "Europe/London"]], "plaza": [["2027-03-08", "Europe/Madrid"]], "harbour": [["2027-03-08", "America/New_York"]]}
PIECES = looks.PIECES + [b"\xff", b"\xc0\x80", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82", b"\xef\xbb\xbf", "😀".encode(), b"\\ud83d\\ude00", b"\x00", b"\x0b", b"\x7f", b"e", b"+", b".", b"0"]


def first_says(body):
    try:
        found = reader.read(body)
    except reader.Unreadable as reason:
        return str(reason)
    return found["order"], found["cents"], line.micros(found["placed_at"])


def second_says(body):
    try:
        return opinion.order_of(body)
    except opinion.No as reason:
        return str(reason)


class Second(Lab):
    def test_both_readers_say_the_same_of_every_body(self):
        for example in looks.examples():
            with self.subTest(example.name):
                self.assertEqual(second_says(example.body), first_says(example.body))
        self.assertEqual(second_says(b"[" * looks.LARGEST), looks.NOT_JSON)

    def test_both_readers_say_the_same_of_bodies_that_nobody_thought_of(self):
        seed = int.from_bytes(os.urandom(4))
        chance, good = random.Random(seed), [example.body for example in looks.examples() if example.says == "order"]
        said = set()
        for _ in range(30_000):
            body = bytearray(chance.choice(good))
            for _ in range(chance.randint(1, 4)):
                at = chance.randrange(len(body) + 1)
                match chance.randrange(4):
                    case 0 if at < len(body):
                        body[at] = chance.randrange(256)
                    case 1:
                        del body[at : at + chance.randint(1, 5)]
                    case 2:
                        body[at:at] = chance.choice(PIECES)
                    case _:
                        body[at:at] = body[at : at + chance.randint(1, 29)]
            body = bytes(body)
            first, second = first_says(body), second_says(body)
            self.assertEqual(first, second, f"seed {seed}: {body.hex()}")
            said.add(first if isinstance(first, str) else "order")
        self.assertEqual(said, (looks.REASONS | {"order"}) - {"not an object"}, "not every answer came")

    def test_both_say_the_same_of_every_line(self):
        for what, said in test_line.NO_LINES.items():
            with self.subTest(what):
                self.assertIsNone(opinion.line_of(test_line.signed(said)))
        good = test_line.signed(test_line.GOOD)
        self.assertEqual(opinion.line_of(good), {"shop": "north", "n": 7, "event": ("north-web", "evt_7"), "received": 1_806_274_799_123_456, "body": b"{}", "print": good[:64].decode()})
        for name, value, read in test_line.JUST_ALLOWED:
            with self.subTest(name, value=str(value)[:50]):
                found = opinion.line_of(test_line.signed(test_line.GOOD | {name: value}))
                self.assertEqual((found | {"feed": found["event"][0], "event_id": found["event"][1], "received_at": found["received"]})[name], read)
        for at in range(len(good)):
            with self.subTest(at=at):
                self.assertIsNone(opinion.line_of(good[:at]))
                self.assertIsNone(opinion.line_of(good[:at] + bytes([good[at] ^ 1]) + good[at + 1 :]))

    def test_both_say_the_same_of_lines_that_nobody_thought_of(self):
        seed = int.from_bytes(os.urandom(4))
        chance, good = random.Random(seed), Story().order().line
        for number in range(20_000):
            # Half of them with a fingerprint that fits: a mistake of the sender is another matter than a flipped bit.
            said = bytearray(good[65:])
            for _ in range(chance.randint(0, 3)):
                at = chance.randrange(len(said) + 1)
                said[at : at + chance.randint(0, 3)] = chance.choice(PIECES) if chance.random() < 0.7 else bytes([chance.randrange(256)])
            record = feed.hashlib.sha256(said).hexdigest().encode() + b" " + said if number % 2 else good[:65] + bytes(said)
            try:
                found = line.read(record)
                first = (found.shop, found.n, found.feed, found.event_id, found.received_us, found.body)
            except line.Spoiled:
                first = None
            second = opinion.line_of(record)
            second = second and (second["shop"], second["n"], *second["event"], second["received"], second["body"])
            self.assertEqual(first, second, f"seed {seed}: {record.hex()}")

    def a_run(self, folder, store_of=store.Plain):
        story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS, store_of=store_of)
        pipeline.take([story.order(shop, cents=100 * n).line for shop in SHOPS for n in (1, 2, 3)])
        pipeline.take([story.order("north", "2027-03-10T12:00:00", received="2027-03-11T09:00:00", late=1, cents=20).line])
        for day in (12, 13):
            self.assertEqual(pipeline.run(story.closing(moment("north", f"2027-03-{day}T12:00:00"))).problems, [])
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])
        return pipeline

    def exchanged(self, pipeline, rows, **more):
        """Other totals, with a list that says so. Only somebody who adds up once more can see it."""
        path = pipeline.folder / "runs" / "000002.json"
        said = json.loads(path.read_text()) | more
        data = store.Plain.of_rows(run.TOTALS, rows)
        said["totals"] = {"file": "000002-other.txt", "sha256": run._print(data)}
        (pipeline.folder / "totals" / "000002-other.txt").write_bytes(data)
        path.unlink()
        path.write_text(json.dumps(said))

    def test_32_it_sees_every_change_of_a_total(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = self.a_run(folder)
            rows = store.Plain.rows(max((pipeline.folder / "totals").iterdir()).read_bytes())
            self.assertGreater(len(rows), 12)
            for place in (0, next(at for at, row in enumerate(rows) if row[2] == 2), len(rows) - 1):
                for column, (name, kind) in enumerate(run.TOTALS):
                    for value in ({rows[place][column] + 1, rows[place][column] - 1} if kind == "whole" else {rows[place][column][:-1] + "x"}):
                        changed = [list(row) for row in rows]
                        changed[place][column] = value
                        self.exchanged(pipeline, changed)
                        with self.subTest(place=place, column=name, value=value):
                            self.assertTrue(opinion.differences(folder, SHOPS, LIMITS))
                for what, changed in (("gone", rows[:place] + rows[place + 1 :]), ("more", rows + [[*rows[place][:2], 99, *rows[place][3:]]]), ("twice", rows + [rows[place]])):
                    self.exchanged(pipeline, changed)
                    with self.subTest(place=place, what=what):
                        self.assertTrue(opinion.differences(folder, SHOPS, LIMITS))
            # What it says of a cent more, word for word.
            self.exchanged(pipeline, [*rows[:-1], [*rows[-1][:5], rows[-1][5] + 1, *rows[-1][6:]]])
            shop, day, version, *rest = rows[-1]
            changed = (rest[0], rest[1], rest[2] + 1, *rest[3:])
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [f"{shop} {day} {version}: only the pipeline has {changed}", f"{shop} {day} {version}: only the second opinion has {tuple(rest)}"])
            self.exchanged(pipeline, rows)
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])

    def test_it_says_how_many_more_there_are(self):
        for many, said in ((0, ["Both say the same."]), (1, ["0"]), (50, [*map(str, range(50))]), (51, [*map(str, range(50)), "and 1 more"]), (1301, [*map(str, range(50)), "and 1251 more"])):
            with self.subTest(many):
                self.assertEqual(opinion.words([*map(str, range(many))]), said)

    def test_it_reads_only_what_was_listed(self):
        for kind in ("raw", "totals"):
            with self.subTest(kind), tempfile.TemporaryDirectory() as folder:
                pipeline = self.a_run(folder)
                path = max((pipeline.folder / kind).iterdir())
                data = path.read_bytes()
                path.unlink()
                path.write_bytes(data.replace(b"A", b"B", 1) if kind == "raw" else data.replace(b"600", b"601"))
                self.assertNotEqual(path.read_bytes(), data)
                self.assertIn("is not the file that was listed", opinion.differences(folder, SHOPS, LIMITS)[0])

    def test_other_settings_give_another_opinion(self):
        with tempfile.TemporaryDirectory() as folder:
            self.a_run(folder)
            for what, shops, limits in (
                ("another hour", SHOPS, LIMITS | {"closes_at": "07:00"}),
                ("another fee", SHOPS, LIMITS | {"fee_per_mille": 24}),
                ("a younger limit", SHOPS, LIMITS | {"oldest_days": 0}),
                ("another clock", SHOPS | {"plaza": [["2027-03-08", "Europe/London"]]}, LIMITS),
                ("a shop less", {name: zones for name, zones in SHOPS.items() if name != "plaza"}, LIMITS),
            ):
                with self.subTest(what):
                    self.assertTrue(opinion.differences(folder, shops, limits))

    def same(self, story, local, limits=LIMITS, shops=SHOPS, shop="north"):
        """What the pipeline publishes is what really happened, and the second opinion says the same."""
        with tempfile.TemporaryDirectory() as folder:
            pipeline, closing = run.Pipeline(folder, shops, limits), story.closing(moment(shop, local))
            pipeline.take([sent.line for sent in story.sent])
            done = pipeline.run(closing)
            self.assertEqual((done.problems, [tuple(row) for row in done.totals]), ([], count.totals(story, closing["at_us"], {name: zones[0][0] for name, zones in shops.items()})))
            self.assertEqual(opinion.differences(folder, shops, limits), [])

    def test_both_say_the_same_of_each_case(self):
        stories = {}

        def case(what):
            return stories.setdefault(what, Story())

        for shop in ("north", "plaza"):
            for feed_of_it in ("web", "phone"):
                case("the same id on two feeds, and in two shops").order(shop, feed=f"{shop}-{feed_of_it}", event_id="evt_1")
                case("the same number on two feeds, and in two shops").order(shop, feed=f"{shop}-{feed_of_it}", number="N-1")
        story = case("a number is used twice")
        story.order(number="N-1")
        story.order(number="N-1", verdict="bad", reason="number used")
        story.order(number="n-1")
        for reason, placed, received in (("too old", "2027-02-01T12:00:00", "2027-03-10T12:00:00"), ("from the future", "2027-03-10T13:00:00", "2027-03-10T12:00:00"), ("no day for this shop", "2027-03-07T23:59:59", "2027-03-08T00:00:01")):
            story = case(f"a number that was used by an order that is {reason}")
            story.order(number="N-1", placed=placed, received=received, verdict="bad", reason=reason)
            story.order(number="N-1", verdict="bad", reason="number used")
        story = case("an id that was used by something unreadable, and by another body")
        story.contradicted(story.unreadable("north", "not an object", b"[]"), feed.body("N-1", moment("north", "2027-03-10T12:00:00")))
        first = story.order()
        story.contradicted(first, feed.body("N-9", first.placed_us, 7))
        story.again(first)
        story = case("a number of something that uses none")
        story.contradicted(story.order(number="N-1"), feed.body("N-2", moment("north", "2027-03-10T12:00:00")))
        story.order(number="N-2")
        for step, reason in ((0, "an order"), (1, "too old")):
            placed_us = moment("north", "2027-03-10T12:00:00")
            case("exactly 35 days, and a moment more").placed("north", placed_us, placed_us + 35 * feed.DAY + step, verdict="valid" if not step else "bad", reason=reason, late=1 - step)
        for step, reason in ((0, "an order"), (1, "from the future")):
            placed_us = moment("north", "2027-03-10T12:05:00")
            case("exactly 5 minutes, and a moment more").placed("north", placed_us, placed_us - 300 * feed.SECOND - step, verdict="valid" if not step else "bad", reason=reason)
        story = case("around the first day")
        story.order(placed="2027-03-07T23:59:59", received="2027-03-08T00:00:00", verdict="bad", reason="no day for this shop")
        story.order(placed="2027-03-08T00:00:00", received="2027-03-07T23:59:00")
        story.order(placed="2027-03-08T00:00:00", received="2027-03-09T06:00:00", late=1)
        story = case("around six, and around midnight")
        for received, late in (("2027-03-11T05:59:59.999999", 0), ("2027-03-11T06:00:00", 1), ("2027-03-12T05:59:59.999999", 1), ("2027-03-12T06:00:00", 1), ("2027-03-12T06:00:00.000001", 1)):
            story.order(placed="2027-03-10T23:59:59", received=received, late=late)
            story.order(placed="2027-03-10T00:00:00", received=received, late=late)
        story = case("days on which clocks are changed")
        for shop, day in (("north", "2027-03-28"), ("plaza", "2027-03-28"), ("harbour", "2027-03-14")):
            for time in ("00:00:00", "00:59:59", "03:30:00", "23:59:59"):
                story.order(shop, f"{day}T{time}")
            story.order(shop, f"{day}T23:59:59", received=f"{day[:8]}{int(day[8:]) + 1}T06:00:00", late=1)
        story = case("ahead of time, into the next day")
        story.order(placed="2027-03-11T00:02:00", received="2027-03-10T23:58:00")
        for what, of_it in stories.items():
            for local in ("2027-03-08T06:00:00", "2027-03-11T06:00:00", "2027-03-11T05:59:59.999999", "2027-03-12T06:00:00", "2027-03-29T06:00:00", "2027-04-20T12:00:00"):
                with self.subTest(what, at=local):
                    self.same(of_it, local)

    def test_it_says_that_two_lines_have_one_number(self):
        """The pipeline does not publish then. If it did, the second opinion would say it."""
        story = Story()
        story.order()
        other = feed.line("north", 1, "north-web", "evt_other", story.sent[0].received_us, story.sent[0].body)
        lines = [opinion.line_of(line) for line in (story.sent[0].line, other)]
        with self.assertRaisesRegex(opinion.No, "north: two different lines have the number 1"):
            opinion.totals(lines, {}, LIMITS, moment("north", "2027-03-12T07:00:00"))

    def test_what_has_no_clock_is_in_no_total(self):
        """The run is red then, and publishes nothing."""
        story = Story()
        lines = [opinion.line_of(story.order(shop).line) for shop in ("north", "plaza")]
        clocks, at_us = {"plaza": opinion.Shop(SHOPS["plaza"], "06:00")}, moment("north", "2027-03-12T07:00:00")
        self.assertEqual([(row[0], row[4]) for row in opinion.totals(lines, clocks, LIMITS, at_us) if row[4]], [("plaza", 1)])

    def test_it_misses_what_was_announced(self):
        story = Story()
        lines = [opinion.line_of(story.order().line) for _ in range(3)]
        at_us = lines[2]["received"] + 1
        for what, there, closing, said in (
            ("all of it", lines, {"at_us": at_us, "numbers": {"north": 3}}, []),
            ("one is not there", lines[:1] + lines[2:], {"at_us": at_us, "numbers": {"north": 3}}, ["north: 1 of 3 announced lines are not there"]),
            ("one is not there, and one is too much", lines[:1] + lines[2:], {"at_us": at_us, "numbers": {"north": 2}}, ["north: 1 of 2 announced lines are not there", "north: 1 lines were received before the closing and are not announced"]),
            ("a shop is not there", lines, {"at_us": at_us, "numbers": {"north": 3, "plaza": 2}}, ["plaza: 2 of 2 announced lines are not there"]),
            ("one more than was announced", lines, {"at_us": at_us, "numbers": {"north": 2}}, ["north: 1 lines were received before the closing and are not announced"]),
            ("a shop that is not announced", lines[:1], {"at_us": at_us, "numbers": {}}, ["north: 1 lines were received before the closing and are not announced"]),
            ("one more that came later", lines, {"at_us": lines[2]["received"], "numbers": {"north": 2}}, []),
            ("an endless number", lines, {"at_us": at_us, "numbers": {"north": 2**53 - 1}}, [f"north: {2**53 - 4} of {2**53 - 1} announced lines are not there"]),
        ):
            with self.subTest(what):
                self.assertEqual(opinion.announced(there, closing), said)
        # The same in a folder: the totals fit the lines, but a line was announced that is not there.
        with tempfile.TemporaryDirectory() as folder:
            pipeline = self.a_run(folder)
            rows = store.Plain.rows(max((pipeline.folder / "totals").iterdir()).read_bytes())
            closing = json.loads((pipeline.folder / "runs" / "000002.json").read_text())["closing"]
            for more, said in ((0, []), (1, ["plaza: 1 of 4 announced lines are not there"])):
                self.exchanged(pipeline, rows, closing={"at_us": closing["at_us"], "numbers": closing["numbers"] | {"plaza": 3 + more}})
                self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), said)

    def test_it_reads_tables_only_as_they_are_called(self):
        rows = [["north", "2027-03-10", 1, 1000, 2, 300, 8, "a" * 64]]
        exchanged = [run.TOTALS[at] for at in (0, 1, 2, 3, 5, 4, 6, 7)]
        for store_of in (store.Plain, store.Parquet) if importlib.util.find_spec("duckdb") else (store.Plain,):
            self.assertEqual(opinion.read_rows(store_of.of_rows(run.TOTALS, rows), store_of.ending, opinion.TABLES["totals"]), rows)
            for names in (exchanged, run.TOTALS[:7], [*run.TOTALS, ("more", "whole")]):
                with self.subTest(store=store_of.name, names=len(names)), self.assertRaises(opinion.No):
                    opinion.read_rows(store_of.of_rows(names, [[*row, 1][: len(names)] for row in rows]), store_of.ending, opinion.TABLES["totals"])
        self.assertEqual({kind: [name for name, _ in columns] for kind, columns in (("booked", run.BOOKED), ("totals", run.TOTALS))}, {kind: opinion.TABLES[kind] for kind in ("booked", "totals")})

    def test_it_looks_at_the_last_run_that_has_published_something(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = self.a_run(folder)
            pipeline.run()
            self.assertTrue(pipeline.run({"at_us": moment("north", "2027-03-20T12:00:00"), "numbers": {"north": 99, "plaza": 3, "harbour": 3}}).problems)
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])
            self.assertTrue(opinion.differences(folder, SHOPS, LIMITS | {"fee_per_mille": 26}))

    def test_a_folder_that_is_none(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), ["no run has published totals"])
            pipeline = self.a_run(folder)
            path = max((pipeline.folder / "runs").iterdir())
            data = path.read_bytes()
            for what, changed, said in (("no JSON", b"{", "JSONDecodeError"), ("a list", b"[]", "AttributeError"), ("nothing in it", b"{}", "KeyError"), ("no raw files", data.replace(b'"raw"', b'"row"'), "KeyError")):
                path.write_bytes(changed)
                with self.subTest(what):
                    self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [f"what was published cannot be read: {said}"])
            path.write_bytes(data)
            for file in (pipeline.folder / "totals").iterdir():
                file.unlink()
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), ["what was published cannot be read: FileNotFoundError"])

    def test_a_shop_that_moves_is_the_same_for_both(self):
        for zones in ([["2027-03-01", "Europe/London"], ["2027-03-12", "America/New_York"]], [["2027-03-01", "America/New_York"], ["2027-03-12", "Europe/Madrid"]], [["2027-03-01", "Pacific/Apia"], ["2027-03-12", "Pacific/Pago_Pago"]], [["2027-03-09", "Pacific/Kiritimati"]], [["2027-03-08", "Pacific/Pago_Pago"]]):
            shops = SHOPS | {"north": zones}
            with self.subTest(zones=zones), tempfile.TemporaryDirectory() as folder:
                story, pipeline = Story(), run.Pipeline(folder, shops, LIMITS)
                for hour in range(0, 24 * 7, 3):
                    placed_us = moment("plaza", "2027-03-09T00:00:00") + hour * 3_600_000_000
                    for after in (2, 3600 * 20, 3600 * 40):
                        story.event("north", placed_us + after * 1_000_000, feed.body(f"N-{hour}-{after}", placed_us))
                pipeline.take([sent.line for sent in story.sent])
                done = pipeline.run(story.closing(moment("plaza", "2027-03-25T12:00:00")))
                self.assertEqual((done.problems, opinion.differences(folder, shops, LIMITS)), ([], []))
                self.assertEqual(done.counts["all"]["valid"], len(story.sent))

    def test_as_a_program(self):
        """In a folder in which there is nothing else: no pipeline, no generator and no rules, but their limits."""
        with tempfile.TemporaryDirectory() as place:
            alone, folder = pathlib.Path(place, "alone"), pathlib.Path(place, "folder")
            shutil.copytree(ROOT / "second", alone / "second", ignore=shutil.ignore_patterns("__pycache__"))
            (alone / "rules").mkdir()
            shutil.copy(ROOT / "rules" / "limits.json", alone / "rules")
            shutil.copy(ROOT / "shops.json", alone)
            pipeline, story = run.Pipeline(folder, *run.settings()), Story()
            pipeline.take([story.order().line])
            pipeline.run(story.closing(moment("north", "2027-03-11T07:00:00")))

            def program(name, *words):
                done = subprocess.run([sys.executable, "-I", "-B", str(alone / "second" / name), str(folder), *words], capture_output=True, text=True, cwd=place)
                self.assertEqual(done.stderr, "")
                return done.returncode, done.stdout.strip().split("\n")

            self.assertEqual(program("opinion.py"), (0, ["Both say the same."]))
            self.assertEqual((program("trace.py", "north", "2027-03-10", "1")[0], program("trace.py", "north", "2027-03-10", "1")[1][-1]), (0, "It fits."))
            # All totals of a run are wrong, and not all of them are said.
            path = folder / "runs" / "000001.json"
            said = json.loads(path.read_text())
            rows = [[*row[:5], row[5] + 1, *row[6:]] for row in store.Plain.rows((folder / "totals" / said["totals"]["file"]).read_bytes())]
            data = store.Plain.of_rows(run.TOTALS, rows)
            (folder / "totals" / "other.txt").write_bytes(data)
            path.write_text(json.dumps(said | {"totals": {"file": "other.txt", "sha256": run._print(data)}}))
            code, words = program("opinion.py")
            self.assertEqual((code, len(words), words[-1]), (1, 51, f"and {2 * len(rows) - 50} more"))
            self.assertIn("only the pipeline has", words[0])
            path.write_text(json.dumps(said | {"totals": None}))
            self.assertEqual(program("opinion.py"), (1, ["no run has published totals"]))

    def test_32_it_sees_a_total_that_a_closing_asked_too_early_left_wrong(self):
        """The closing says that north has one line, and a second one of the same day comes after it. What was published stays, the next
        run is red, and the second opinion says what was not announced, and names the total."""
        with tempfile.TemporaryDirectory() as folder:
            story, pipeline = Story(), run.Pipeline(folder, SHOPS, LIMITS)
            first, second = story.order(cents=1000), story.order(cents=2000)
            closing = story.closing(moment("north", "2027-03-11T07:00:00"))
            closing["numbers"]["north"] = 1
            pipeline.take([first.line])
            self.assertEqual(pipeline.run(closing).problems, [])
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])
            pipeline.take([second.line])
            self.assertTrue(pipeline.run().problems)
            found = opinion.differences(folder, SHOPS, LIMITS)
            said = ["north: 1 lines were received before the closing and are not announced", "north 2027-03-10 1: only the pipeline has", "north 2027-03-10 1: only the second opinion has"]
            self.assertEqual([one.split(" (")[0] for one in found], said)
            self.assertIn(", 1, 1000, 25, ", found[1])
            self.assertIn(", 2, 3000, 75, ", found[2])

    def test_it_reads_the_raw_files_of_the_last_list_only_if_they_follow(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = self.a_run(folder)
            pipeline.run()
            path = max((pipeline.folder / "runs").iterdir())
            said = json.loads(path.read_text())
            path.unlink()
            path.write_text(json.dumps(said | {"raw": said["raw"][1:]}))
            self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), ["the last list does not begin with the raw files of the run that published"])

    def test_it_shares_nothing_with_the_pipeline(self):
        for name in ("opinion.py", "trace.py"):
            text = (ROOT / "second" / name).read_text(encoding="utf-8")
            for word in ("import pipeline", "from pipeline", "import outside", "from outside", ".sql", "shop_days"):
                with self.subTest(name, word=word):
                    self.assertNotIn(word, text)


if __name__ == "__main__":
    import unittest

    unittest.main()
