"""Takes lines from a topic into the raw files, until nothing has come for some time. If lines wait then, it ends with 1.

    KAFKA='{"bootstrap.servers": "localhost:29092"}' python pipeline/take.py FOLDER TOPIC GROUP SECONDS
"""

import json
import os
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pipeline import pipe, run  # noqa: E402

if __name__ == "__main__":
    folder, topic, group, seconds = sys.argv[1:]
    stream = pipe.Kafka(json.loads(os.environ["KAFKA"]), topic, group)
    pipe.until_quiet(stream, run.Pipeline(folder, *run.settings()), float(seconds))
    # It can be quiet because nothing gets through.
    waiting, forgotten = map(sum, zip(*stream.behind().values()))
    print(f"{waiting} lines wait, and {forgotten} were forgotten before they were read")
    raise SystemExit(waiting > 0)
