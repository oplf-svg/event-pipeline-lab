"""The stream between: whatever it does, nothing that was accepted is lost, and what is lost is missed."""

import contextlib
import io
import itertools
import os
import random
import runpy
import sys
import tempfile
import types
import unittest.mock

import streams
from lab import LIMITS, ROOT, feed, run
from stream_lab import SHOPS, Died, StreamLab

from pipeline import pipe


class Dying(run.Pipeline):
    """Dies before or after it has kept something."""

    chance = random.Random()

    def take(self, lines):
        if self.chance.random() < 0.2:
            raise Died("before it was kept")
        super().take(lines)
        if self.chance.random() < 0.2:
            raise Died("after it was kept")


class Pipes(StreamLab):
    def setUp(self):
        self.said = self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def pipe(self, cluster, group="pipeline", topic="lines"):
        with unittest.mock.patch.dict(sys.modules, {"confluent_kafka": cluster.library()}):
            return pipe.Kafka({"bootstrap.servers": "nowhere"}, topic, group)

    def told(self, seed, size, spoiled=()):
        """A story, a stream with all of its lines, and somebody who takes them."""
        story, cluster = feed.everything(seed, size, opened="2027-03-08"), streams.Cluster(random.Random(seed))
        pipe.send(self.pipe(cluster), [*(sent.line for sent in story.sent), *spoiled], wait=lambda _: None)
        return story, cluster, Dying(self.enterContext(tempfile.TemporaryDirectory()), SHOPS, LIMITS)

    def drained(self, cluster, pipeline, seed):
        """Takes until nothing is left. Whoever dies is sometimes another process afterwards, and sometimes goes on."""
        chance, pipeline.chance = random.Random(seed), random.Random(seed)
        reader = self.pipe(cluster)
        for _ in range(2_000):
            if not cluster.unread("lines", "pipeline"):
                return
            try:
                pipe.take(reader, pipeline, at_most=chance.randint(1, 60))
            except (Died, streams.KafkaException):
                if chance.random() < 0.5:
                    reader = self.pipe(cluster)
        self.fail("it never comes to an end")

    def test_27_whoever_dies_at_any_moment_loses_nothing(self):
        more = 0
        for seed in [*range(20), int.from_bytes(os.urandom(4))]:
            with self.subTest(seed=seed):
                # Not an empty one: an error has no value either, and must not be taken for a line.
                spoiled = [b"x" * (1 + seed % 100), feed.Story().order().line[1:]]
                story, cluster, pipeline = self.told(seed, 150, spoiled)
                self.drained(cluster, pipeline, seed)
                more += self.right(story, pipeline.folder, dict.fromkeys(spoiled, 0))[0]
        # It has to have happened, or nothing was proven.
        self.assertGreater(more, 500)

    def test_28_what_the_stream_forgets_is_missed_and_sent_again(self):
        story, cluster, pipeline = self.told(3, 200)
        parts = cluster.parts["lines"]
        gone = set(parts[1][:20]) - {line for part in (parts[0], parts[1][20:], parts[2]) for line in part}
        cluster.forget("lines", 1, 20)
        self.drained(cluster, pipeline, 3)
        self.assertEqual(set(self.missed(story, pipeline.folder)), gone)
        pipe.send(self.pipe(cluster), sorted(gone), wait=lambda _: None)
        self.drained(cluster, pipeline, 4)
        self.right(story, pipeline.folder)

    def test_29_a_stream_that_lost_everything_looks_healthy(self):
        story, _, pipeline = self.told(5, 100)
        # All brokers begin again, without their disks.
        cluster = streams.Cluster(random.Random(5))
        self.assertEqual(pipe.take(self.pipe(cluster), pipeline), 0)
        self.assertEqual(set(self.pipe(cluster).behind().values()), {(0, 0)})
        self.assertEqual(self.missed(story, pipeline.folder), [sent.line for sent in story.sent])
        pipe.send(self.pipe(cluster), [sent.line for sent in story.sent], wait=lambda _: None)
        self.drained(cluster, pipeline, 5)
        self.right(story, pipeline.folder)

    def test_30_what_is_forgotten_before_anybody_has_read_it(self):
        """Nobody took for a while, and there was room for so many lines only. Afterwards nobody is behind, and lines are missing."""
        story, cluster, pipeline = self.told(7, 200)
        parts = cluster.parts["lines"]
        # Of the first part some lines had been read before that.
        run.Pipeline.take(pipeline, parts[0][:10])
        cluster.marks["pipeline", "lines", 0] = 10
        for part, first in ((0, 25), (1, 15), (2, 0)):
            cluster.forget("lines", part, first)
        self.assertEqual(self.pipe(cluster).behind(), {0: (len(parts[0]) - 25, 15), 1: (len(parts[1]) - 15, 15), 2: (len(parts[2]), 0)})
        self.drained(cluster, pipeline, 7)
        self.assertEqual(self.pipe(cluster).behind(), {0: (0, 0), 1: (0, 0), 2: (0, 0)})
        gone = self.missed(story, pipeline.folder)
        self.assertLessEqual(set(gone), {*parts[0][10:25], *parts[1][:15]})
        pipe.send(self.pipe(cluster), gone, wait=lambda _: None)
        self.drained(cluster, pipeline, 8)
        self.right(story, pipeline.folder)

    def test_31_how_many_wait_is_said(self):
        _, cluster, pipeline = self.told(6, 300)
        parts, chance = cluster.parts["lines"], random.Random(6)
        # Lines have no key, and are in each part.
        self.assertGreater(min(map(len, parts)), 0)
        # Nobody has marked anything yet.
        self.assertEqual(self.pipe(cluster).behind(), {part: (len(records), 0) for part, records in enumerate(parts)})
        reader, pipeline.chance, seen = self.pipe(cluster), chance, set()
        for _ in range(200):
            with contextlib.suppress(Died, streams.KafkaException):
                pipe.take(reader, pipeline, at_most=20)
            said = self.pipe(cluster).behind()
            self.assertEqual(said, {part: (len(records) - cluster.marks.get(("pipeline", "lines", part), 0), 0) for part, records in enumerate(parts)})
            seen.add(sum(waiting for waiting, _ in said.values()))
        self.assertGreater(len(seen), 10)
        self.assertEqual(min(seen), 0)
        # Another group has read nothing.
        self.assertEqual(self.pipe(cluster, group="other").behind(), {part: (len(records), 0) for part, records in enumerate(parts)})

    def test_nobody_says_how_many_wait(self):
        """Then it is not none."""
        for topic, broken, says in (
            ("no-such-topic", {}, "Unknown topic"), ("lines", {"committed": streams.KafkaError("Broker: Not coordinator")}, "Not coordinator"),
            ("lines", {"get_watermark_offsets": None}, "nobody says where a part begins"),
        ):
            with self.subTest(says):
                cluster = streams.Cluster(random.Random(1))
                cluster.broken = broken
                with self.assertRaisesRegex(streams.KafkaException, says):
                    self.pipe(cluster, topic=topic).behind()
                self.assertEqual(cluster.open, 0)
        # Of one part something is marked as read that it does not have any more. The other parts must not hide that.
        cluster = streams.Cluster(random.Random(1))
        cluster.parts["lines"] = [[b"x"] * 5, [b"x"] * 7, []]
        cluster.marks["pipeline", "lines", 0] = 6
        with self.assertRaisesRegex(streams.KafkaException, "a part ends before what is marked as read"):
            self.pipe(cluster).behind()

    def test_it_takes_until_nothing_has_come_for_some_time(self):
        for seed in range(4):
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as folder:
                story, cluster, _ = self.told(seed, 200)
                waited, ticks = [], itertools.count()
                reader, pipeline = self.pipe(cluster), run.Pipeline(folder, SHOPS, LIMITS)
                pipe.until_quiet(reader, pipeline, 12, at_most=4, clock=lambda ticks=ticks: next(ticks), wait=waited.append)
                # It took much longer than it may be quiet, and there were problems.
                self.assertGreater(next(ticks), 100)
                self.assertEqual((cluster.unread("lines", "pipeline"), reader.reader, set(waited)), (0, None, {1}))
                self.assertEqual(self.said.getvalue().count("again: "), len(waited))
                self.said.seek(0)
                self.said.truncate()
                self.right(story, folder)

    def test_a_stream_that_never_answers_is_an_end_as_well(self):
        waited, ticks = [], itertools.count()

        def wait(seconds):
            waited.append(seconds)
            self.assertLess(len(waited), 100, "it never ends")

        def breaks(*_):
            raise streams.KafkaException("no answer")

        pipe.until_quiet(types.SimpleNamespace(read=breaks, close=lambda: None, problem=streams.KafkaException), None, 12, clock=lambda: next(ticks), wait=wait)
        self.assertEqual(waited, [1] * 11)

    def test_a_reader_that_cannot_be_closed_hides_nothing(self):
        def breaks():
            raise streams.KafkaException("Local: Timed out")

        def dies(_):
            raise Died("before it was kept")

        reader = self.pipe(streams.Cluster(random.Random(1)))
        reader.reader = types.SimpleNamespace(consume=lambda *_: [streams.Message(0, 0, b"x")], close=breaks)
        with self.assertRaises(Died):
            pipe.take(reader, types.SimpleNamespace(take=dies))
        self.assertEqual((self.said.getvalue(), reader.reader, reader.up_to), ("not closed: Local: Timed out\n", None, {}))
        # What is closed may be closed.
        reader.close()

    def test_the_program_takes_what_it_is_told_to(self):
        cluster = streams.Cluster(random.Random(1))
        for waiting, forgotten, in_parts in ((0, 0, [0, 0, 0]), (0, 2, [2, 0, 0]), (7, 3, [4, 1, 5])):
            cluster.parts["lines"] = [[b"x"] * many for many in in_parts]
            for part, first in enumerate((2, 1, 0) if forgotten else (0, 0, 0)):
                cluster.forget("lines", part, min(first, in_parts[part]))
            with (
                self.subTest(waiting), tempfile.TemporaryDirectory() as folder, unittest.mock.patch.object(pipe, "until_quiet") as asked,
                unittest.mock.patch.dict(sys.modules, {"confluent_kafka": cluster.library()}), contextlib.redirect_stdout(io.StringIO()) as said,
                unittest.mock.patch.dict(os.environ, {"KAFKA": '{"bootstrap.servers": "nowhere"}'}), unittest.mock.patch.object(sys, "argv", ["take.py", folder, "lines", "pipeline", "7"]),
            ):
                with self.assertRaises(SystemExit) as ended:
                    runpy.run_path(str(ROOT / "pipeline" / "take.py"), run_name="__main__")
                reader, pipeline, quiet = asked.call_args.args
                self.assertEqual((reader.topic, reader.group, reader.settings["bootstrap.servers"], str(pipeline.folder), quiet), ("lines", "pipeline", "nowhere", folder, 7))
                self.assertEqual((said.getvalue(), ended.exception.code), (f"{waiting} lines wait, and {forgotten} were forgotten before they were read\n", waiting > 0))

    def test_what_is_never_accepted_is_said(self):
        lines, waited = [sent.line for sent in feed.everything(1, 20, opened="2027-03-08").sent][:20], []
        with self.assertRaisesRegex(pipe.NotSent, "20 lines were not accepted, .*: Local: Unknown topic"):
            pipe.send(self.pipe(streams.Cluster(random.Random(1)), topic="no-such-topic"), lines, wait=waited.append)
        self.assertEqual((len(waited), max(waited)), (20, 5))
        # A topic that takes nothing says why.
        cluster = streams.Cluster(random.Random(1))
        cluster.broken = {"produce": streams.KafkaError("Broker: Topic authorization failed")}
        with self.assertRaisesRegex(pipe.NotSent, "20 lines were not accepted, .*: Broker: Topic authorization failed"):
            pipe.send(self.pipe(cluster), lines, wait=lambda _: None)
        # What is too large for Kafka is not accepted, and the others are.
        cluster = streams.Cluster(random.Random(1))
        with self.assertRaisesRegex(pipe.NotSent, "1 lines were not accepted, .*: Broker: Message size too large"):
            pipe.send(self.pipe(cluster), [*lines, b"x" * 1_000_001], wait=lambda _: None)
        self.assertEqual({line for part in cluster.parts["lines"] for line in part}, set(lines))

    def test_whoever_reads_needs_a_group(self):
        one = self.pipe(streams.Cluster(random.Random(1)), group=None)
        for asked in (lambda: one.read(1, 1), one.behind):
            with self.assertRaisesRegex(ValueError, "whoever reads needs a group"):
                asked()

    def test_nothing_is_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            pipeline = run.Pipeline(folder, SHOPS, LIMITS)
            self.assertEqual(pipe.take(self.pipe(streams.Cluster(random.Random(1))), pipeline), 0)
            self.assertFalse((pipeline.folder / "raw").exists())

    def test_a_record_without_a_value_is_spoiled(self):
        with tempfile.TemporaryDirectory() as folder:
            cluster = streams.Cluster(random.Random(2), parts=1)
            cluster.parts["lines"][0] += [None, b""]
            pipeline = Dying(folder, SHOPS, LIMITS)
            self.drained(cluster, pipeline, 2)
            self.assertEqual({row.reason for row in pipeline.run().rows}, {"spoiled"})


if __name__ == "__main__":
    unittest.main()
