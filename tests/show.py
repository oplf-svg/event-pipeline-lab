"""Shows what one run says: of a made-up story, always the same one. It ends with 1 if something in it does not fit."""

import collections
import tempfile

from lab import LIMITS, feed, run

from outside.feed import moment
from second import opinion, trace

SHOPS = {"north": [["2027-03-08", "Europe/London"]], "plaza": [["2027-03-08", "Europe/Madrid"]], "harbour": [["2027-03-08", "America/New_York"]]}


def shown(wrong):
    """What there is to read, piece by piece. Whatever does not fit is also put into "wrong"."""
    story = feed.everything(7, 400, opened="2027-03-08")
    arrived = feed.deliver(story, doubled=0.2, broken=0.1, shuffled=True)
    with tempfile.TemporaryDirectory() as folder:
        pipeline = run.Pipeline(folder, SHOPS, LIMITS)
        pipeline.take([delivery.line for delivery in arrived])
        done = pipeline.run(story.closing(moment("north", "2027-05-01T12:00:00")))
        both = opinion.differences(folder, SHOPS, LIMITS)
        wrong += [*done.problems, *both]
        counted = done.counts["all"]
        yield "## What one run says\n"
        yield "A made-up story over three weeks, with late, early, old, unreadable and repeated orders, delivered in any order, doubled and spoiled.\n"
        yield "| | |\n|---|---|"
        yield f"| Lines that arrived | {counted['raw']} |"
        yield f"| valid + duplicate + bad + waiting | {counted['valid']} + {counted['duplicate']} + {counted['bad']} + {counted['waiting']} |"
        yield f"| What is wrong with the run | {'; '.join(done.problems) or 'nothing'} |"
        if not done.totals:
            # A red run has none. What is wrong with it is said above.
            return
        newest = {}
        for row in done.totals:
            newest[row[:2]] = row
        yield f"| Totals, of them newer versions of a day | {len(done.totals)}, {sum(row[2] > 1 for row in done.totals)} |"
        yield f"| Orders in the newest totals, cents | {sum(row[4] for row in newest.values())}, {sum(row[5] for row in newest.values())} |"
        yield f"| Valid orders, cents | {counted['valid']}, {counted['cents']} |"
        yield f"| The second opinion | {'; '.join(both[:3]) or 'says the same of every total'} |"
        most = collections.Counter(row[:2] for row in done.totals).most_common(1)[0][0]
        for row in [row for row in done.totals if row[:2] == most]:
            good, words = trace.trace(opinion.Published(folder), *row[:3], LIMITS)
            wrong += [] if good else [words[-1]]
            yield "\n```text\n" + "\n".join(words) + "\n```"


if __name__ == "__main__":
    wrong = []
    print("\n".join(shown(wrong)))
    raise SystemExit(bool(wrong))
