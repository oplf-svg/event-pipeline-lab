"""The stream for real: brokers and takers are killed, a topic forgets, and all is gone. Needs Docker, see .github/scripts/kafka.sh."""

import concurrent.futures
import contextlib
import faulthandler
import json
import os
import random
import secrets
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import brokers
from lab import LIMITS, ROOT, feed, run
from stream_lab import SHOPS, StreamLab, kept

from pipeline import pipe

PARTS = 6
# Kafka forgets in pieces, and none can be smaller than this.
PIECE = {"segment.bytes": str(2**20), "retention.bytes": str(2**20)}
SHOWN = ROOT / "build" / "public" / "kafka.md"
# The program that takes, with another Pipeline.take in front of it.
BEGIN = """
import functools, os, runpy, signal, sys, time
root = sys.argv.pop(1)
sys.path.insert(0, root)
from pipeline import pipe, run
take = run.Pipeline.take
"""
END = """
run.Pipeline.take = other
runpy.run_path(os.path.join(root, "pipeline", "take.py"), run_name="__main__")
"""
# It is killed as soon as it has kept something. So it never marks anything as read.
DIES = f"""{BEGIN}
def other(self, lines):
    take(self, lines)
    os.kill(os.getpid(), signal.SIGKILL)
{END}"""
# It takes five lines at a time, and most of the time it has kept them and not yet marked them as read.
SLOW = f"""{BEGIN}
pipe.until_quiet = functools.partial(pipe.until_quiet, at_most=5)
def other(self, lines):
    take(self, lines)
    time.sleep(0.3)
{END}"""


@contextlib.contextmanager
def at_the_end(does):
    """Also if something fails. The pool waits for the sender afterwards, and he has to know that it is over."""
    try:
        yield
    finally:
        does()


class Kafka(StreamLab):
    told = []

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        brokers.LOGS.mkdir(parents=True, exist_ok=True)
        cls.brokers = brokers.Brokers()
        cls.addClassCleanup(cls.brokers.stop)
        cls.brokers.start()

    def setUp(self):
        self.brokers.heal()
        # A group of its own as well: whoever was killed stays in it for some seconds, and nothing moves as long.
        self.group = f"pipeline-{secrets.token_hex(4)}"
        self.said = self.enterContext(open(brokers.LOGS / f"said-by-takers-{self.id().rpartition('.')[2]}.txt", "w+", encoding="utf-8"))
        self.make_topic()

    def make_topic(self, parts=PARTS, settings=(), name=None):
        from confluent_kafka.admin import NewTopic

        self.topic = name or f"lines-{secrets.token_hex(4)}"
        wanted = NewTopic(self.topic, num_partitions=parts, replication_factor=3, config={"min.insync.replicas": "2"} | dict(settings))
        for made in self.brokers.admin().create_topics([wanted], operation_timeout=60).values():
            made.result(timeout=90)
        return self.topic

    def pipe(self, topic=None):
        return pipe.Kafka(self.brokers.settings, topic or self.topic, self.group)

    def taker(self, folder, program):
        """A process of its own that takes lines. It ends at the latest when the test does."""
        words = [sys.executable, "-B", "-c", program, str(ROOT), folder, self.topic, self.group, "600"]
        one = subprocess.Popen(words, env=os.environ | {"KAFKA": json.dumps(self.brokers.settings)}, stdout=subprocess.DEVNULL, stderr=self.said)
        self.addCleanup(self.killed, one)
        return one

    @staticmethod
    def killed(taker):
        taker.kill()
        return taker.wait()

    def until(self, holds, otherwise, seconds=240):
        end = time.monotonic() + seconds
        while not holds():
            if time.monotonic() > end:
                self.fail(otherwise())
            time.sleep(0.3)

    def waiting(self):
        """How many lines wait. Nobody may know it while a broker is gone."""
        one = self.pipe()
        try:
            return sum(waiting for waiting, _ in one.behind().values())
        except one.problem:
            return None

    def records(self):
        """Of each part, how many lines it has ever got."""
        return {part: self.brokers.records(self.topic, part)[1] for part in self.brokers.leaders(self.topic)}

    def takes_all(self, folder):
        pipe.until_quiet(self.pipe(), run.Pipeline(folder, SHOPS, LIMITS), quiet=30)
        self.assertEqual(set(self.pipe().behind().values()), {(0, 0)})

    def tell(self, what, came):
        """What a visitor is shown. Each row is written at the end of a test, when all that it says has been looked at."""
        self.told.append(f"| {what} | {came} |")
        if SHOWN.parent.is_dir():
            SHOWN.write_text("\n".join(["## Three brokers of Kafka, on one machine", "", "| What happened | What came of it |", "|---|---|", *self.told, ""]), encoding="utf-8")

    def test_27_a_taker_dies_after_it_has_kept_and_before_it_has_marked(self):
        story = feed.everything(27, 300, opened="2027-03-08")
        # The largest that webhook-platform takes.
        story.unreadable("north", "not JSON, or a name in it stands twice", b" " * 2**18, "2027-04-02T12:00:00")
        pipe.send(self.pipe(), [sent.line for sent in story.sent])
        # Lines have no key, and are in each part.
        records = self.records()
        self.assertGreater(min(records.values()), 0)
        with tempfile.TemporaryDirectory() as folder:
            for _ in range(2):
                self.assertEqual(self.taker(folder, DIES).wait(timeout=180), -signal.SIGKILL)
            unmarked = len(kept(folder))
            self.assertGreater(unmarked, 1)
            # They have kept something, and nobody knows.
            self.until(lambda: self.waiting() is not None, lambda: "nobody answers for the group")
            self.assertEqual(self.waiting(), sum(records.values()))
            self.takes_all(folder)
            # All that was kept came once more.
            self.assertGreaterEqual(len(kept(folder)), unmarked + sum(records.values()))
            again, _ = self.right(story, folder)
        self.tell(
            f"Two takers were killed right after they had kept {unmarked} lines and before they could mark one as read",
            f"All of them came again. {len(story.sent)} lines were sent, all are there, {again} copies are duplicates",
        )

    def test_27_takers_and_a_broker_are_killed_while_lines_are_sent(self):
        seed = int.from_bytes(os.urandom(4))
        story = feed.everything(seed, 3000, opened="2027-03-08")
        # The sender brings some lines twice and some spoiled, as well.
        arriving = feed.deliver(story, doubled=0.02, broken=0.02)
        spoiled = {one.line: one.place_in_story for one in arriving if not one.intact}
        doubled = sum(one.intact for one in arriving) - len(story.sent)
        lines, chance, pauses = [one.line for one in arriving], random.Random(seed), random.Random(seed + 1)
        gone, stop, while_gone, waited, killed, taken = threading.Event(), threading.Event(), [], [], [], []

        def send():
            for begin in range(0, len(lines), 30):
                if stop.is_set():
                    return
                before = gone.is_set()
                pipe.send(self.pipe(), lines[begin : begin + 30])
                if before and gone.is_set():
                    while_gone.append(len(lines[begin : begin + 30]))
                time.sleep(pauses.random() * 2)

        with self.subTest(seed=seed), tempfile.TemporaryDirectory() as folder, concurrent.futures.ThreadPoolExecutor(1) as pool, at_the_end(stop.set):
            takers, sending = [self.taker(folder, SLOW) for _ in range(3)], pool.submit(send)
            for number in range(8):
                # The group notices after 10 seconds that somebody is gone, and stands still as long. Then there is work for all of them.
                time.sleep(12)
                before = len(kept(folder))
                self.until(lambda before=before: len(kept(folder)) > before, lambda: "nobody goes on")
                waited.append(self.waiting())
                taken.append(len(kept(folder)))
                if number == 2:
                    led = {part for part, leader in self.brokers.leaders(self.topic).items() if leader == 2}
                    self.assertFalse(sending.done())
                    self.brokers.kill(2)
                    gone.set()
                if number == 4:
                    self.assertNotIn(2, self.brokers.leaders(self.topic).values())
                if number == 5:
                    gone.clear()
                    self.brokers.again(2)
                victim = chance.randrange(3)
                killed.append(self.killed(takers[victim]))
                takers[victim] = self.taker(folder, SLOW)
            sending.result(timeout=300)
            self.until(lambda: not self.gone(story, folder), lambda: f"{len(self.gone(story, folder))} of {len(story.sent)} lines never came")
            self.until(lambda: self.waiting() == 0, lambda: f"{self.waiting()} lines wait, and nobody takes them")
            for one in takers:
                self.killed(one)
            again, later = self.right(story, folder, spoiled)
            # It has to have happened, or nothing was proven: the takers were killed in the middle of their work, a part that the broker led
            # was led by another one, and lines were accepted meanwhile.
            at_work = sum(bool(one) for one in waited)
            self.assertEqual(set(killed), {-signal.SIGKILL})
            self.assertGreater(at_work, 4)
            self.assertEqual(sorted(set(taken)), taken)
            self.assertGreater(len(led), 0)
            self.assertGreater(sum(while_gone), 0)
            # More lines were taken than the topic ever had, so some were taken twice.
            twice = len(kept(folder)) - sum(self.records().values())
            self.assertGreater(twice, 0)
            self.assertGreater(later, 0)
            self.brokers.wait()
            self.tell(
                f"{len(lines)} lines were sent, {sum(not one.intact for one in arriving)} of them spoiled and {doubled} twice. {len(killed)} takers were killed, {at_work} of them while lines waited. A broker was killed that led {len(led)} of {PARTS} parts, and {sum(while_gone)} lines were accepted while it was gone (seed {seed})",
                f"All {len(story.sent)} are there, {twice} were taken twice, {again} copies in all are duplicates, {later} came after a higher number of their shop, the spoiled ones are set aside. Of {len(waited)} looks the most that waited were {max(one for one in waited if one is not None)}, and in the end none",
            )

    def test_27_what_two_have_is_accepted_and_what_three_have_to_have_is_not(self):
        """Of one topic two copies have to be in step, of the other one all three. A broker is gone."""
        story = feed.everything(36, 100, opened="2027-03-08")
        lines, two, three = [sent.line for sent in story.sent], self.topic, self.make_topic(settings={"min.insync.replicas": "3"})
        self.brokers.kill(3)
        try:
            pipe.send(self.pipe(two), lines)
            with self.assertRaisesRegex(pipe.NotSent, f"^{len(lines)} lines were not accepted"):
                pipe.send(self.pipe(three), lines, tries=1)
            self.assertEqual(self.brokers.running(), {1, 2})
        finally:
            self.brokers.again(3)
        self.brokers.wait()
        pipe.send(self.pipe(three), lines)
        for topic in (two, three):
            self.topic = topic
            with tempfile.TemporaryDirectory() as folder:
                self.takes_all(folder)
                self.right(story, folder)
        self.tell(f"One of three brokers was killed, and {len(lines)} lines were sent to a topic of which two copies have to be in step, and to one of which all three", "The first accepted all of them, the second none, and the sender said so. Sent again when the broker was back: all are there")

    def test_27_without_two_of_three_nothing_is_accepted(self):
        """They are also two of the three that decide. So nobody can decide that they do not matter."""
        story = feed.everything(32, 100, opened="2027-03-08")
        lines = [sent.line for sent in story.sent]
        try:
            self.brokers.kill(2)
            self.brokers.kill(3)
            with self.assertRaisesRegex(pipe.NotSent, f"^{len(lines)} lines were not accepted"):
                pipe.send(self.pipe(), lines, tries=1)
            self.assertEqual(self.brokers.running(), {1})
        finally:
            self.brokers.heal()
        pipe.send(self.pipe(), lines)
        self.until(lambda: self.waiting() is not None, lambda: "nobody answers for the group")
        with tempfile.TemporaryDirectory() as folder:
            self.takes_all(folder)
            again, _ = self.right(story, folder)
        self.tell(f"Two of three brokers were killed, and {len(lines)} lines were sent", f"None was accepted, and the sender said so. Sent again when they were back: all are there, {again} copies are duplicates")

    def test_28_what_kafka_forgets_is_missed_and_sent_again(self):
        from confluent_kafka import TopicPartition

        story = feed.everything(28, 600, opened="2027-03-08")
        pipe.send(self.pipe(), [sent.line for sent in story.sent])
        # The older half of the fullest part. Which part that is, is up to the sender.
        last, part = max((last, part) for part, last in self.records().items())
        for done in self.brokers.admin().delete_records([TopicPartition(self.topic, part, last // 2)]).values():
            done.result(timeout=90)
        with tempfile.TemporaryDirectory() as folder:
            self.takes_all(folder)
            gone = self.missed(story, folder)
            pipe.send(self.pipe(), gone)
            self.takes_all(folder)
            self.right(story, folder)
        self.tell(f"The older half of a part was deleted: {len(gone)} of {len(story.sent)} lines", f"It is said of each shop how many are missing and which is the first, {len(gone)} in all. Sent again: all are there")

    def test_29_three_brokers_that_lost_their_disks_look_healthy(self):
        story = feed.everything(29, 300, opened="2027-03-08")
        lines = [sent.line for sent in story.sent]
        # Every line was accepted by those that had to have it.
        pipe.send(self.pipe(), lines)
        self.brokers.empty()
        # They know nothing of it. It is made again, under the same name.
        self.assertNotIn(self.topic, self.brokers.admin().list_topics(timeout=30).topics)
        self.make_topic(name=self.topic)
        with tempfile.TemporaryDirectory() as folder:
            self.takes_all(folder)
            self.assertEqual(kept(folder), [])
            gone = self.missed(story, folder)
            self.assertEqual(gone, lines)
            pipe.send(self.pipe(), lines)
            self.takes_all(folder)
            self.right(story, folder)
        self.tell(f"All three brokers began again without their disks, after they had accepted {len(lines)} lines, and the topic was made again", "All three answered and nobody was behind. All lines are missed. Sent again: all are there")

    def test_30_a_full_topic_forgets_what_nobody_has_read(self):
        story = feed.everything(30, 8000, opened="2027-03-08")
        lines = [sent.line for sent in story.sent]
        self.make_topic(parts=1, settings=PIECE)
        with tempfile.TemporaryDirectory() as folder:
            # Some are taken and marked. Then each of the others is accepted, and nobody takes one for a while.
            pipe.send(self.pipe(), lines[:100])
            self.takes_all(folder)
            (marked,) = self.records().values()
            pipe.send(self.pipe(), lines[100:])
            self.until(lambda: self.brokers.records(self.topic, 0)[0] > marked, lambda: "Kafka has forgotten nothing")
            # It looks once a second, and now it has nothing more to forget.
            time.sleep(10)
            first, end = self.brokers.records(self.topic, 0)
            self.assertEqual(self.pipe().behind(), {0: (end - first, first - marked)})
            # In the end nobody is behind.
            self.takes_all(folder)
            gone = self.missed(story, folder)
            self.make_topic()
            pipe.send(self.pipe(), gone)
            self.takes_all(folder)
            self.right(story, folder)
        self.tell(
            f"A topic that may forget what is over 1 MiB got {sum(map(len, lines)) / 2**20:.1f} MiB in {len(lines)} lines, and each was accepted",
            f"Kafka deleted {first - marked} that nobody had read. Then nobody was behind, and {len(gone)} lines are missed. Sent again to a topic with room: all are there",
        )

    def test_a_careless_taker_is_seen(self):
        """It marks what it has read, and stops before it has kept it. Nobody is behind then."""
        story = feed.everything(33, 300, opened="2027-03-08")
        pipe.send(self.pipe(), [sent.line for sent in story.sent])
        with tempfile.TemporaryDirectory() as folder:
            reader, lost, end = self.pipe(), [], time.monotonic() + 60
            while not lost and time.monotonic() < end:
                try:
                    if lost := reader.read(50, 5):
                        reader.mark()
                except reader.problem:
                    # Not the problem that is looked for here.
                    lost = reader.close()
            reader.close()
            self.assertTrue(lost)
            self.takes_all(folder)
            gone = self.missed(story, folder)
            self.assertLessEqual(set(gone), set(lost))
        self.tell(f"A careless taker marked {len(lost)} lines as read and stopped before it had kept them", f"Nobody was behind, and {len(gone)} lines are missed")

    def test_a_topic_that_is_not_there(self):
        with self.assertRaises(pipe.NotSent):
            pipe.send(self.pipe(topic="no-such-topic"), [b"x"], tries=1)
        with self.assertRaisesRegex(self.pipe().problem, "Unknown topic"):
            self.pipe(topic="no-such-topic").behind()
        self.assertNotIn("no-such-topic", self.brokers.admin().list_topics(timeout=10).topics)


if __name__ == "__main__":
    # Right before kafka.sh ends it: where it stands then.
    faulthandler.dump_traceback_later(1700)
    unittest.main()
