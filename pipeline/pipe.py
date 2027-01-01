"""Between whoever sends lines and whoever keeps them is a stream. It may change their order, bring a line twice, and forget. What
decides stands in the lines, so this is all that is needed of a stream: send with an answer for each line, read, mark as read, and ask how
many wait.
"""

import sys
import time


class NotSent(Exception):
    """Some lines were never accepted."""


def send(pipe, lines, tries=20, wait=time.sleep):
    """Sends until each line was accepted. If only the answer got lost, a line is there twice."""
    for number in range(tries):
        lines = pipe.send(lines)
        if not lines:
            return
        wait(min(0.1 * 2**number, 5))
    raise NotSent(f"{len(lines)} lines were not accepted, and the last that was said of one is: {pipe.why}")


def take(pipe, pipeline, at_most=500, seconds=5):
    """Keeps what is there, and only then marks it as read. Whoever dies in between reads it again, and then it is there twice."""
    try:
        lines = pipe.read(at_most, seconds)
        if lines:
            pipeline.take(lines)
            pipe.mark()
        return len(lines)
    except BaseException:
        # What was read and not kept has to be read again. Whoever goes on from where the reader stands passes over it.
        pipe.close()
        raise


def until_quiet(pipe, pipeline, quiet, at_most=100, seconds=1, clock=time.monotonic, wait=time.sleep):
    """Takes until nothing has come for some time. A problem of the stream is not the end: the next reader begins after the last mark."""
    last = clock()
    while clock() - last < quiet:
        try:
            if take(pipe, pipeline, at_most, seconds):
                last = clock()
        except pipe.problem as problem:
            print(f"again: {problem}", file=sys.stderr)
            wait(1)
    pipe.close()


class Kafka:
    """A topic of any Kafka. Which one, and how to sign in, are settings."""

    def __init__(self, settings, topic, group=None):
        import confluent_kafka

        self.kafka, self.problem = confluent_kafka, confluent_kafka.KafkaException
        self.settings = settings | {"error_cb": lambda error: print(f"Kafka: {error}", file=sys.stderr)}
        self.topic, self.group, self.reader, self.up_to, self.why = topic, group, None, {}, None

    def send(self, lines):
        """The lines that were not accepted. A line is accepted when every copy that is in step has it."""
        accepted, self.why = set(), "nothing"
        # A line has no key and goes to any part: what decides about its order stands in it.
        sender = self.kafka.Producer(self.settings | {"acks": "all", "delivery.timeout.ms": 20_000, "sticky.partitioning.linger.ms": 0})
        for place, line in enumerate(lines):
            while True:
                try:
                    sender.produce(self.topic, line, on_delivery=lambda error, _, place=place: self._told(error, place, accepted))
                    break
                except BufferError:
                    sender.poll(1)
                except self.problem as problem:
                    self.why = str(problem)
                    break
            sender.poll(0)
        sender.flush(60)
        return [line for place, line in enumerate(lines) if place not in accepted]

    def _told(self, error, place, accepted):
        if error:
            self.why = str(error)
        else:
            accepted.add(place)

    def _asker(self, **settings):
        """Without a group the library ends the whole process."""
        if not self.group:
            raise ValueError("whoever reads needs a group")
        return self.kafka.Consumer(self.settings | {"group.id": self.group} | settings)

    def read(self, at_most, seconds):
        """Lines that nobody of the group has marked as read, as far as this reader knows."""
        if self.reader is None:
            # Nothing is marked by itself. Without a mark it begins at the beginning: the other way it would pass over what is there.
            self.reader = self._asker(**{
                "enable.auto.commit": False, "enable.auto.offset.store": False, "auto.offset.reset": "earliest", "allow.auto.create.topics": False,
                "session.timeout.ms": 10_000, "max.poll.interval.ms": 60_000,
            })
            self.reader.subscribe([self.topic])
        lines, self.up_to = [], {}
        for message in self.reader.consume(at_most, seconds):
            if message.error():
                raise self.problem(message.error())
            # A record without a value is a line that is spoiled, and not nothing.
            lines.append(message.value() or b"")
            self.up_to[message.partition()] = message.offset() + 1
        return lines

    def mark(self):
        """Waits until it is marked. A part can fail alone, and it is read again."""
        for one in self.reader.commit(offsets=[self.kafka.TopicPartition(self.topic, part, place) for part, place in self.up_to.items()], asynchronous=False):
            if one.error:
                raise self.problem(one.error)

    def behind(self):
        """Of each part: how many lines wait that nobody of the group has marked as read, and how many the stream has forgotten before
        that. Both can be 0 although lines are lost: somebody has gone on behind them. If the stream has forgotten the marks, what was read counts
        as well. Whoever asks this does not join the group."""
        asks = self._asker()
        try:
            topic, found = asks.list_topics(self.topic, timeout=30).topics[self.topic], {}
            if topic.error:
                raise self.problem(topic.error)
            for one in asks.committed([self.kafka.TopicPartition(self.topic, part) for part in topic.partitions], timeout=30):
                places = asks.get_watermark_offsets(one, timeout=30)
                if one.error or places is None:
                    raise self.problem(one.error or "nobody says where a part begins and ends")
                # Without a mark it begins at the beginning.
                (first, end), marked = places, max(one.offset, 0)
                if marked > end:
                    raise self.problem("a part ends before what is marked as read")
                found[one.partition] = (end - max(marked, first), max(first - marked, 0))
            return found
        finally:
            self._end(asks)

    def close(self):
        """Forgets how far it has read. Whoever reads next begins after the last mark."""
        if self.reader is not None:
            reader, self.reader, self.up_to = self.reader, None, {}
            self._end(reader)

    def _end(self, reader):
        try:
            reader.close()
        except self.problem as problem:
            # Kafka notices by itself that it is gone. Why it was closed must not be hidden by this.
            print(f"not closed: {problem}", file=sys.stderr)
