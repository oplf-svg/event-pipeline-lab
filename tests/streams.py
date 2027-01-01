"""A stand-in for the library confluent_kafka, as far as pipe.py uses it: in memory. It loses answers, doubles lines, forgets, and breaks at
random. It knows no groups, so nobody has to wait until somebody is let in, and no part changes hands.

What the settings ask for is what happens. Whoever does not ask for all copies loses lines, whoever lets it mark by itself loses
what was not kept, and whoever does not say where to begin begins at the end.
"""

import collections
import types


class KafkaError:
    def __init__(self, text):
        self.text = text

    def __str__(self):
        return self.text


class KafkaException(Exception):
    pass


class TopicPartition:
    def __init__(self, topic, partition, offset=-1001):
        self.topic, self.partition, self.offset, self.error = topic, partition, offset, None


class Message:
    def __init__(self, partition, offset, value, error=None):
        self._partition, self._offset, self._value, self._error = partition, offset, value, error

    def partition(self):
        return self._partition

    def offset(self):
        return self._offset

    def value(self):
        return self._value

    def error(self):
        return self._error


class Cluster:
    """The topics with their parts, and the marks of the groups."""

    def __init__(self, chance, topics=("lines",), parts=3):
        self.chance, self.parts = chance, {topic: [[] for _ in range(parts)] for topic in topics}
        # The first place that is still there, the first that nobody of a group has marked, and what does not answer as it should.
        self.first, self.marks, self.broken = collections.Counter(), {}, {}
        # How many are there that have not been closed.
        self.open = 0

    def library(self):
        return types.SimpleNamespace(
            Producer=lambda settings: Producer(self, settings), Consumer=lambda settings: Consumer(self, settings),
            TopicPartition=TopicPartition, KafkaException=KafkaException,
        )

    def forget(self, topic, part, before):
        """What is older than it has to keep is gone."""
        self.first[topic, part] = before

    def unread(self, topic, group):
        return sum(len(records) - max(self.marks.get((group, topic, part), 0), self.first[topic, part]) for part, records in enumerate(self.parts[topic]))


class Producer:
    def __init__(self, cluster, settings):
        self.cluster, self.settings, self.waiting = cluster, settings, []

    def produce(self, topic, value=None, *, on_delivery=None):
        if len(self.waiting) >= 50:
            raise BufferError("Local: Queue full")
        if topic not in self.cluster.parts:
            raise KafkaException(KafkaError("Local: Unknown topic"))
        if value is not None and len(value) > 1_000_000:
            raise KafkaException(KafkaError("Broker: Message size too large"))
        self.waiting.append((topic, value, on_delivery))

    def poll(self, timeout):
        for _ in range(min(len(self.waiting), 5 if timeout else 0)):
            self._one(*self.waiting.pop(0))

    def flush(self, timeout):
        while self.waiting:
            self._one(*self.waiting.pop(0))
        return 0

    def _one(self, topic, value, on_delivery):
        chance, careless = self.cluster.chance, self.settings.get("acks", "all") not in ("all", "-1", -1)
        # Whoever does not ask for something else sends to one part for a while.
        parts = self.cluster.parts[topic][: None if self.settings.get("sticky.partitioning.linger.ms") == 0 else 1]
        records, error = chance.choice(parts), None
        if "produce" in self.cluster.broken:
            return on_delivery(self.cluster.broken["produce"], Message(0, 0, value))
        match chance.randrange(12):
            case 0:
                error = KafkaError("Broker: Not enough in-sync replicas")
            case 1:
                records.append(value)
                error = KafkaError("Local: Message timed out")
            case 2:
                records += [value, value]
            case 3:
                # There is no answer at all.
                return
            case 4 if careless:
                # The one that took it died before it told the others.
                pass
            case _:
                records.append(value)
        on_delivery(error, Message(0, 0, value))


class Consumer:
    def __init__(self, cluster, settings):
        self.cluster, self.settings, self.places = cluster, settings, {}
        if not settings.get("group.id"):
            raise ValueError("group.id is needed")
        cluster.open += 1

    def subscribe(self, topics):
        self.topics = topics

    def _begin(self, topic, part, records):
        place = self.cluster.marks.get((self.settings["group.id"], topic, part))
        if place is not None and place >= self.cluster.first[topic, part]:
            return place
        return self.cluster.first[topic, part] if self.settings.get("auto.offset.reset") == "earliest" else len(records)

    def consume(self, at_most, timeout):
        chance, found = self.cluster.chance, []
        for topic in self.topics:
            # Parts of a topic have an order, the parts among each other do not.
            for part in chance.sample(range(len(self.cluster.parts[topic])), len(self.cluster.parts[topic])):
                records = self.cluster.parts[topic][part]
                place = self.places.get((topic, part))
                if place is None or place < self.cluster.first[topic, part]:
                    place = self._begin(topic, part, records)
                until = min(len(records), place + chance.randint(0, max(0, at_most - len(found))))
                found += [Message(part, at, records[at]) for at in range(place, until)]
                self.places[topic, part] = until
        if self.settings.get("enable.auto.commit", True):
            self._mark_all()
        if found and chance.random() < 0.1:
            found.append(Message(0, -1, None, KafkaError("Broker: Group coordinator not available")))
        return found

    def _mark_all(self):
        for (topic, part), place in self.places.items():
            self.cluster.marks[self.settings["group.id"], topic, part] = place

    def commit(self, *, offsets, asynchronous):
        assert asynchronous is False, "whoever does not wait does not know"
        if self.cluster.chance.random() < 0.1:
            raise KafkaException(KafkaError("Broker: Specified group generation id is not valid"))
        for one in offsets:
            if self.cluster.chance.random() < 0.1:
                one.error = KafkaError("Broker: Rebalance in progress")
            else:
                self.cluster.marks[self.settings["group.id"], one.topic, one.partition] = one.offset
        return offsets

    def list_topics(self, topic, timeout):
        parts = self.cluster.parts.get(topic)
        error = KafkaError("Broker: Unknown topic or partition") if parts is None else None
        return types.SimpleNamespace(topics={topic: types.SimpleNamespace(error=error, partitions=dict(enumerate(parts or ())))})

    def committed(self, partitions, timeout):
        for one in partitions:
            one.offset = self.cluster.marks.get((self.settings["group.id"], one.topic, one.partition), -1001)
            one.error = self.cluster.broken.get("committed")
        return partitions

    def get_watermark_offsets(self, one, timeout):
        if "get_watermark_offsets" in self.cluster.broken:
            return None
        return self.cluster.first[one.topic, one.partition], len(self.cluster.parts[one.topic][one.partition])

    def close(self):
        self.cluster.open -= 1
        if self.settings.get("enable.auto.commit", True):
            self._mark_all()
        if self.cluster.chance.random() < 0.1:
            raise KafkaException(KafkaError("Local: Timed out"))
