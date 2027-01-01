"""Proves that the tests of the stream can fail: one mistake at a time, in a copy. See wrong_rules.py.

    python wrong_pipe.py           all of them
    python wrong_pipe.py 2/4       the second of four parts
    python wrong_pipe.py NAME...   only these
"""

import sys

import wrong_rules

CLASSES = {"pipe": "test_pipe.Pipes"}
PIPE, TAKE = "pipeline/pipe.py", "pipeline/take.py"
DIES, FORGETS, EMPTY = "27_whoever_dies_at_any_moment_loses_nothing", "28_what_the_stream_forgets_is_missed_and_sent_again", "29_a_stream_that_lost_everything_looks_healthy"
FULL, WAIT, NOBODY = "30_what_is_forgotten_before_anybody_has_read_it", "31_how_many_wait_is_said", "nobody_says_how_many_wait"
NEVER, NOTHING, SPOILED = "what_is_never_accepted_is_said", "nothing_is_nothing", "a_record_without_a_value_is_spoiled"
QUIET, SILENT, HIDES, PROGRAM = "it_takes_until_nothing_has_come_for_some_time", "a_stream_that_never_answers_is_an_end_as_well", "a_reader_that_cannot_be_closed_hides_nothing", "the_program_takes_what_it_is_told_to"
CLOSES = "        # What was read and not kept has to be read again. Whoever goes on from where the reader stands passes over it.\n        pipe.close()\n"


def wrong(name, what, noticed_by, *changes, file=PIPE):
    return wrong_rules.Wrong(name, what, tuple(f"test_pipe.Pipes.test_{test}" for test in noticed_by.split()), file, changes)


EVERY_ONE = [
    wrong("pipe.marks_first", "It is marked as read before it is kept", f"{DIES} {FORGETS}", ("            pipeline.take(lines)\n            pipe.mark()\n", "            pipe.mark()\n            pipeline.take(lines)\n")),
    wrong("pipe.never_marks", "Nothing is ever marked as read", f"{DIES} {SPOILED}", ("            pipe.mark()\n", "")),
    wrong("pipe.goes_on", "After an error it goes on behind what was lost", DIES, (CLOSES, "        pass\n")),
    wrong("pipe.empty_files", "Nothing is kept as well", NOTHING, ("        if lines:\n            pipeline.take(lines)\n            pipe.mark()\n", "        pipeline.take(lines)\n        pipe.mark()\n")),
    wrong("pipe.sends_once", "What was not accepted is not sent again", f"{DIES} {EMPTY}", ("        if not lines:\n            return\n        wait", "        return\n        wait")),
    wrong("pipe.gives_up", "Nobody says that something was never accepted", NEVER, ('    raise NotSent(f"{len(lines)} lines were not accepted, and the last that was said of one is: {pipe.why}")\n', "    return\n")),
    wrong("pipe.no_patience", "It waits a little less each time", NEVER, ("wait(min(0.1 * 2**number, 5))", "wait(min(0.1 * 2**-number, 5))")),
    wrong("pipe.any_answer", "Any answer is a good one", DIES, ("        if error:\n            self.why = str(error)\n        else:\n            accepted.add(place)\n", "        accepted.add(place)\n")),
    wrong("pipe.no_answer", "No answer is a good one", DIES, ("            accepted.add(place)\n\n    def _asker", "            pass\n\n    def _asker"), ("            self.why = str(error)\n        else:", "            accepted.discard(place)\n        else:"), ("            sender.poll(0)\n        sender.flush(60)\n", "            accepted.add(place)\n        sender.flush(60)\n")),
    wrong("pipe.one_copy", "One copy is enough", DIES, ('{"acks": "all", ', '{"acks": "1", ')),
    wrong("pipe.full", "A sender that has too much to do breaks", f"{DIES} {FORGETS}", ("                except BufferError:\n                    sender.poll(1)\n", "")),
    wrong("pipe.no_topic", "A topic that is not there breaks the sender", NEVER, ("                except self.problem as problem:\n                    self.why = str(problem)\n                    break\n", "")),
    wrong("pipe.by_itself", "What was read is marked by itself", DIES, ('"enable.auto.commit": False', '"enable.auto.commit": True')),
    wrong("pipe.from_the_end", "Without a mark it begins at the end", f"{DIES} {FORGETS}", ('"auto.offset.reset": "earliest"', '"auto.offset.reset": "latest"')),
    wrong("pipe.too_far", "One more is marked than was read", DIES, ("message.offset() + 1", "message.offset() + 2")),
    wrong("pipe.not_far_enough", "One less is marked than was read", f"{DIES} {SPOILED}", ("message.offset() + 1", "message.offset()")),
    wrong("pipe.errors_are_lines", "An error is a line", DIES, ("            if message.error():\n                raise self.problem(message.error())\n", "")),
    wrong("pipe.no_value", "A record without a value stops everything behind it", SPOILED, ('message.value() or b""', "message.value()")),
    wrong("pipe.unmarked", "Nobody asks whether each part was marked", DIES, ("            if one.error:\n                raise self.problem(one.error)\n", "            pass\n")),
    wrong("pipe.does_not_wait", "Nobody waits until something is marked", DIES, ("asynchronous=False)", "asynchronous=True)")),
    wrong("pipe.ends_early", "What has come does not matter for when it is quiet", QUIET, ("                last = clock()\n        except", "                pass\n        except")),
    wrong("pipe.ends_at_once", "It ends when nothing has come once", QUIET, ("                last = clock()\n        except", "                last = clock()\n            else:\n                break\n        except")),
    wrong("pipe.problem_is_the_end", "A problem of the stream is the end", QUIET, ("    while clock() - last < quiet:\n        try:", "    while clock() - last < quiet:\n        if True:"), ('        except pipe.problem as problem:\n            print(f"again: {problem}", file=sys.stderr)\n            wait(1)\n    pipe.close()', "    pipe.close()")),
    wrong("pipe.at_once_again", "After a problem it does not wait", f"{QUIET} {SILENT}", ("            wait(1)\n", "")),
    wrong("pipe.never_ends", "A problem is something that has come", SILENT, ("            wait(1)\n", "            wait(1)\n            last = clock()\n")),
    wrong("pipe.says_nothing", "Nobody says that there was a problem", QUIET, ('            print(f"again: {problem}", file=sys.stderr)\n', "")),
    wrong("pipe.stays", "Who has ended stays in the group", QUIET, ("            wait(1)\n    pipe.close()\n", "            wait(1)\n")),
    wrong("pipe.hides", "Who cannot be closed hides why", HIDES, ("        except self.problem as problem:\n            # Kafka", "        except ZeroDivisionError as problem:\n            # Kafka")),
    wrong("pipe.still_open", "Who cannot be closed stays open", HIDES, ("            reader, self.reader, self.up_to = self.reader, None, {}\n", "            reader = self.reader\n"), ("            reader.close()\n", "            reader.close()\n            self.reader, self.up_to = None, {}\n")),
    wrong("pipe.only_once", "What is closed cannot be closed", HIDES, ("        if self.reader is not None:\n", "        if True:\n")),
    wrong("pipe.closed_silently", "Nobody says that something could not be closed", HIDES, ('            print(f"not closed: {problem}", file=sys.stderr)\n', "            pass\n")),
    wrong("behind.forgotten_wait", "What is forgotten waits", FULL, ("end - max(marked, first)", "end - marked")),
    wrong("behind.nothing_forgotten", "What is forgotten is passed over", FULL, ("max(first - marked, 0))", "0)")),
    wrong("behind.less_than_none", "Less than nothing is forgotten", f"{FULL} {WAIT}", ("max(first - marked, 0))", "first - marked)")),
    wrong("behind.no_mark", "Without a mark it begins before the beginning", f"{FULL} {WAIT}", ("max(one.offset, 0)", "one.offset")),
    wrong("behind.all", "What is marked as read waits as well", f"{FULL} {WAIT}", ("(first, end), marked = places, max(one.offset, 0)", "(first, end), marked = places, 0")),
    wrong("behind.one_group", "All groups are one", WAIT, ("        asks = self._asker()\n", "        asks = self._asker(**{\"group.id\": \"pipeline\"})\n")),
    wrong("behind.no_topic", "In a topic that is not there nobody waits", NOBODY, ("            if topic.error:\n                raise self.problem(topic.error)\n", "")),
    wrong("behind.no_marks", "Who cannot say what is marked says that nothing is", NOBODY, ("if one.error or places is None:", "if places is None:")),
    wrong("behind.no_places", "Nobody says where a part begins, and it begins at the beginning", NOBODY, ("if one.error or places is None:", "if one.error:"), ("(first, end), marked = places, max", "(first, end), marked = places or (0, 0), max")),
    wrong("behind.beyond", "What a part does not have any more makes up for what waits", NOBODY, ("                if marked > end:\n                    raise self.problem(\"a part ends before what is marked as read\")\n", "")),
    wrong("pipe.one_part", "Lines without a key go to one part for a while", WAIT, (', "sticky.partitioning.linger.ms": 0}', "}")),
    wrong("behind.silence", "If nobody answers, nobody waits", NOBODY, ("            return found\n        finally:\n", "            return found\n        except self.problem:\n            return {}\n        finally:\n")),
    wrong("behind.hides", "Who cannot be closed hides how many wait", WAIT, ("            self._end(asks)\n", "            asks.close()\n")),
    wrong("behind.stays", "Who has asked stays", NOBODY, ("            self._end(asks)\n", "            pass\n")),
    wrong("pipe.too_large", "A line that is too large breaks the sender", NEVER, ("                    self.why = str(problem)\n", "                    self.why = str(problem)\n                    if \"large\" in str(problem):\n                        raise\n")),
    wrong("pipe.no_reason", "Nobody says why a line was not accepted", NEVER, ("                    self.why = str(problem)\n", "")),
    wrong("pipe.no_report", "Nobody says what the stream has said of a line", NEVER, ("            self.why = str(error)\n", "            pass\n")),
    wrong("pipe.no_group", "Whoever reads needs no group", "whoever_reads_needs_a_group", ("        if not self.group:\n            raise ValueError(\"whoever reads needs a group\")\n", "")),
    wrong("take.always_fine", "It is fine however many lines wait", PROGRAM, ("raise SystemExit(waiting > 0)", "raise SystemExit(0)"), file=TAKE),
    wrong("take.forgotten_wait", "What was forgotten waits", PROGRAM, ("waiting, forgotten = map", "forgotten, waiting = map"), file=TAKE),
    wrong("take.order", "The topic is the group", PROGRAM, ("folder, topic, group, seconds", "folder, group, topic, seconds"), file=TAKE),
]

ALL = EVERY_ONE

if __name__ == "__main__":
    raise SystemExit(wrong_rules.main(sys.argv[1:], ALL))
