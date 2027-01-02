"""What the tests of the stream have in common: what was kept of a story, what is missing, and whether all is as it has to be."""

import collections
import pathlib

from lab import LIMITS, Lab, count, run

from outside.feed import Delivery, moment
from pipeline import store
from second import opinion

SHOPS = {"north": [["2027-03-08", "Europe/London"]], "plaza": [["2027-03-08", "Europe/Madrid"]], "harbour": [["2027-03-08", "America/New_York"]]}


class Died(Exception):
    pass


def kept(folder):
    """All lines that were kept, in the order in which they were."""
    return [line for path in sorted(pathlib.Path(folder, "raw").glob("[0-9]*")) for line in store.Plain.lines(path.read_bytes())]


class StreamLab(Lab):
    def closed(self, story, folder):
        """A run with a closing after everything."""
        return run.Pipeline(folder, SHOPS, LIMITS).run(story.closing(moment("north", "2027-05-01T12:00:00")))

    def gone(self, story, folder):
        there = set(kept(folder))
        return [sent.line for sent in story.sent if sent.line not in there]

    def missed(self, story, folder):
        """Something is missing, and of each shop it is said how many of its lines, and which is the first. What is missing."""
        gone, of_shop = self.gone(story, folder), collections.defaultdict(list)
        missing = set(gone)
        for sent in story.sent:
            if sent.line in missing:
                of_shop[sent.shop].append(sent.n)
        self.assertTrue(gone)
        wanted = [f"{shop}: {len(numbers)} of {story.last[shop]} numbers are missing, the first is {numbers[0]}" for shop, numbers in sorted(of_shop.items())]
        done = self.closed(story, folder)
        self.assertEqual((done.problems, done.totals), (wanted, None))
        return gone

    def right(self, story, folder, spoiled=()):
        """Nothing is missing, nothing is there that nobody has sent, and each line got the verdict that it has to have. "Spoiled" are the
        lines that were sent spoiled, with their places. How many came once more, and how many came after a higher number of their shop."""
        places, spoiled = {sent.line: place for place, sent in enumerate(story.sent)}, dict(spoiled)
        came = [Delivery(places.get(line, spoiled.get(line)), line in places, line) for line in kept(folder)]
        self.assertNotIn(None, {one.place_in_story for one in came})
        intact = [story.sent[one.place_in_story] for one in came if one.intact]
        self.assertEqual({sent.line for sent in intact}, places.keys())
        self.assertEqual({one.line for one in came if not one.intact}, spoiled.keys())
        done = self.closed(story, folder)
        self.assertEqual(count.differences(story, came, done.rows, done.problems), [])
        self.assertEqual(opinion.differences(folder, SHOPS, LIMITS), [])
        seen, highest, later = set(), collections.Counter(), 0
        for sent in intact:
            later += sent.line not in seen and sent.n < highest[sent.shop]
            highest[sent.shop] = max(sent.n, highest[sent.shop])
            seen.add(sent.line)
        return len(intact) - len(seen), later
