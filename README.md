# event-pipeline-lab

Part of the public portfolio of Luis Orozco. The other repositories stand at [github.com/oplf-svg](https://github.com/oplf-svg).

Turns orders into totals, and shows for every total which orders are in it. They are to come from
[webhook-platform](https://github.com/oplf-svg/webhook-platform), which cannot send them yet: so far the tests make them. The company
behind it is made up: no shop, customer or order in here is real.

## The claim, not proven yet

> Every total goes back to raw events.

Records are flipped, dropped, doubled, delayed and spoiled. What is spoiled or doubled has to be set aside and counted, what is dropped has
to be missed, what is delayed may change nothing but the version of a day, and every total has to be exactly what is left. That is here,
with three brokers of Kafka in between that are killed, forget, and are emptied.

## What is here so far

| | |
|---|---|
| [The strict reader](pipeline/reader.py) | Says whether the body of an event is an order, and why not. It has to say the same as webhook-platform, which is written in another language |
| [144 bodies](examples/bodies.jsonl) | What both have to say of each, byte for byte. The answers of 38 stand in [a test of webhook-platform](https://github.com/oplf-svg/webhook-platform/blob/main/tests/Platform.Tests/OrderTests.cs). The other 106 were asked there once, by hand, and one answer of this reader was put right by that |
| [What it has to survive](docs/contract.md) | 32 things that can happen, and what must be true afterwards |
| [The rules](rules) | Four files of SQL give each line one verdict, and three make the totals: when an order is booked, which versions a day has, what is in each. In the tests SQLite and DuckDB run the same text, and have to say the same |
| [The second opinion](second/opinion.py) | Makes all totals once more from the raw lines. It reads every raw line that the last list names, with a reader of its own and none of the rules, and shares with the pipeline only the files, the settings and the list of clock rules. DuckDB opens Parquet for it |
| [Which lines are in a total](second/trace.py) | Names each of them, by file and place, and adds them up. Which ones they are it takes from what the pipeline has booked. The second opinion works that out on its own |
| [The stream](pipeline/pipe.py) | Send with an answer for each line, read, mark as read, and ask how many wait: nothing else is needed of it. Tested with a [stand-in](tests/streams.py) that loses answers, doubles lines and breaks at random, and on GitHub with [real brokers](tests/test_kafka.py). The summary of each run says what was done to them, and what came of it |
| [One at a time](tests/test_rows.py) and [everything at once](tests/test_storm.py) | Lines arrive in any order, doubled, spoiled or not at all, over several runs. Every storm is different |
| [Counted from outside](outside/count.py) | A program that knows what really happened, and uses nothing of the pipeline |
| Tests that can fail | [73 mistakes](tests/wrong.py) in the reader, [306](tests/wrong_rules.py) in the rules, the days, the lines and the files, [52](tests/wrong_pipe.py) in the stream, [48](tests/wrong_red.py) in what decides whether something is red, and [174](tests/wrong_totals.py) in the totals and the second opinion, one at a time. Each names what has to notice it |

Why so strict: Python's own reader takes `NaN`, a name that stands twice, UTF-16 and a BOM, and for Python `true` is the whole
number 1. A pipeline that takes more than the platform would count what the platform cannot read.

## Run the tests

They need Python 3.12 and jq. Three packages are put into `build/venv`, each checked against its fingerprint. The third line also needs Linux and
Docker.

```bash
bash .github/scripts/tests.sh
bash .github/scripts/wrong.sh
bash .github/scripts/kafka.sh
```

## Who made this

Directed and approved by Luis Orozco. Code, tests and texts are written by Claude, an AI agent that proposes its changes under an
identity of its own. Since 28 December 2026 Claude also approves and merges them, on the owner's instruction. When an order is late
or too old, whose clock counts, and how the made-up fee is rounded, was proposed by Claude, and the owner left the choice to it.

Licensed under the [Apache License 2.0](LICENSE), see also [NOTICE](NOTICE).
