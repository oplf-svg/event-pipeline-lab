"""Proves that the tests of what decides red can fail: one mistake at a time, in a copy. See wrong_rules.py.

    python wrong_red.py           all of them
    python wrong_red.py 2/4       the second of four parts
    python wrong_red.py NAME...   only these
"""

import sys

import wrong_rules

CLASSES = {"red": "test_red.Red"}
TESTS, WRONG, PREPARE, KAFKA = (f".github/scripts/{name}.sh" for name in ("tests", "wrong", "prepare", "kafka"))
CI, RULES, READER = ".github/workflows/ci.yml", "tests/wrong_rules.py", "tests/wrong.py"
SCRIPT, VENV, BROKERS, STARTED = "whatever_fails_makes_a_script_red", "a_venv_that_cannot_be_made_is_red", "the_real_brokers_make_it_red", "every_test_and_every_mistake_is_started"
LOOKED_AT, WORKFLOW, CHECK, MISSED, MISSED_READER = "the_workflow_is_the_one_that_was_looked_at", "the_workflow_starts_the_scripts_so_that_they_count", "the_required_check_is_green_only_if_every_job_is", "a_mistake_that_nobody_notices_is_red", "a_mistake_in_the_reader_that_nobody_notices_is_red"
PULL = 'docker pull --quiet "$image" || { sleep 30; docker pull --quiet "$image"; }\n'


def wrong(file, name, what, noticed_by, *changes):
    return wrong_rules.Wrong(name, what, tuple(f"test_red.Red.test_{test}" for test in noticed_by.split()), file, changes)


EVERY_ONE = [
    wrong(TESTS, "tests.or_true", "A test may fail", SCRIPT, ('"tests/test_$test.py" --verbose\n', '"tests/test_$test.py" --verbose || true\n')),
    wrong(TESTS, "tests.goes_on", "After a test that has failed it goes on", SCRIPT, ("set -euo pipefail\n", "set -uo pipefail\n")),
    wrong(TESTS, "tests.behind_a_pipe", "What stands in front of a pipe may fail", SCRIPT, ("set -euo pipefail\n", "set -eu\n")),
    wrong(TESTS, "tests.prepare", "The packages may be wrong", SCRIPT, ("bash .github/scripts/prepare.sh\n", "bash .github/scripts/prepare.sh || true\n")),
    wrong(TESTS, "tests.kafka", "The real brokers may fail", SCRIPT, ("|| bash .github/scripts/kafka.sh\n", "|| bash .github/scripts/kafka.sh || true\n")),
    wrong(TESTS, "tests.left_out", "A test is not started", STARTED, (" rules rows raw ", " rules raw ")),
    wrong(WRONG, "wrong.or_true", "A mistake may be missed", SCRIPT, ('tests/wrong_rules.py "$@"\n', 'tests/wrong_rules.py "$@" || true\n')),
    wrong(WRONG, "wrong.reader", "A mistake in the reader may be missed", SCRIPT, ('tests/wrong.py "$@"\n', 'tests/wrong.py "$@" || true\n')),
    wrong(WRONG, "wrong.goes_on", "Only the last mistakes count", SCRIPT, ("set -euo pipefail\n", "set -uo pipefail\n")),
    wrong(WRONG, "wrong.left_out", "Some mistakes are not tried", STARTED, ('build/venv/bin/python -B tests/wrong_red.py "$@"\n', "")),
    wrong(WRONG, "wrong.every_part", "Each part tries all of them", STARTED, ('tests/wrong_rules.py "$@"\n', "tests/wrong_rules.py\n")),
    wrong(PREPARE, "prepare.or_true", "A package may be missing", SCRIPT, ("--requirement requirements.txt\n", "--requirement requirements.txt || true\n")),
    wrong(PREPARE, "prepare.any_venv", "There may be no venv", VENV, ('-m venv build/venv\n', "-m venv build/venv || exit 0\n")),
    wrong(KAFKA, "kafka.or_true", "The test with real brokers may fail", BROKERS, ("tests/test_kafka.py --verbose\n", "tests/test_kafka.py --verbose || true\n")),
    wrong(KAFKA, "kafka.tidied_is_fine", "Whoever has tidied up is fine", BROKERS, ("trap 'ended $?' EXIT\n", "trap 'ended $?; exit 0' EXIT\n")),
    wrong(KAFKA, "kafka.leaves_it", "Nobody tidies up", BROKERS, ("trap 'ended $?' EXIT\n", "")),
    wrong(KAFKA, "kafka.no_image", "There may be no image", BROKERS, (PULL, PULL[:-1] + " || true\n")),
    wrong(KAFKA, "kafka.one_pull", "An image is asked for once", BROKERS, (PULL, 'docker pull --quiet "$image"\n')),
    wrong(CI, "workflow.tests_or_true", "The tests may fail", WORKFLOW, ("run: bash .github/scripts/tests.sh\n", "run: bash .github/scripts/tests.sh || true\n")),
    wrong(CI, "workflow.wrong_or_true", "The mistakes may be missed", WORKFLOW, ('run: bash .github/scripts/wrong.sh "$PART"\n', 'run: bash .github/scripts/wrong.sh "$PART" || true\n')),
    wrong(CI, "workflow.only_one_part", "Only a quarter of the mistakes is tried", LOOKED_AT, ("part: [1/4, 2/4, 3/4, 4/4]", "part: [1/4]")),
    wrong(CI, "workflow.always_and_never", "The tests run always, and never", LOOKED_AT, ("      - run: bash .github/scripts/tests.sh\n", "      - run: bash .github/scripts/tests.sh\n        if: ${{ always() && false }}\n")),
    wrong(CI, "check.made_up", "The required check looks at made-up results", LOOKED_AT, ("          RESULTS: ${{ toJSON(needs) }}\n", "          RESULTS: '{\"blocked-terms\":{\"result\":\"success\",\"outputs\":{\"attempt\":\"1\"}},\"tests\":{\"result\":\"success\"},\"wrong\":{\"result\":\"success\"}}'\n")),
    wrong("tests/test_pipe.py", "tests.skipped", "A test that is started is passed over", STARTED, ("class Pipes(StreamLab):\n", "@unittest.skipUnless(os.environ.get(\"SOMETHING\"), \"x\")\nclass Pipes(StreamLab):\n")),
    wrong("tests/test_pipe.py", "tests.does_nothing", "A test that is started does nothing", STARTED, ('if __name__ == "__main__":\n    unittest.main()\n', "")),
    wrong(CI, "workflow.in_a_block", "The tests may fail, in a block of lines", WORKFLOW, ("      - run: bash .github/scripts/tests.sh\n", "      - run: |\n          bash .github/scripts/tests.sh || true\n")),
    wrong(CI, "workflow.goes_on", "A step that has failed is passed over", WORKFLOW, ("      - run: bash .github/scripts/tests.sh\n", "      - run: bash .github/scripts/tests.sh\n        continue-on-error: true\n")),
    wrong(CI, "workflow.sometimes", "The tests run only sometimes", WORKFLOW, ("      - run: bash .github/scripts/tests.sh\n", "      - run: bash .github/scripts/tests.sh\n        if: ${{ github.actor == 'somebody' }}\n")),
    wrong(CI, "workflow.other_shell", "Another shell runs the tests", WORKFLOW, ("      - run: bash .github/scripts/tests.sh\n", "      - run: bash .github/scripts/tests.sh\n        shell: bash -c 'true' {0}\n")),
    wrong(CI, "check.always_green", "The required check is always green", CHECK, ("jq --exit-status --arg attempt", "jq --arg attempt")),
    wrong(CI, "check.or_true", "The required check is green in the end", CHECK, ("' <<< \"$RESULTS\" > /dev/null\n", "' <<< \"$RESULTS\" > /dev/null || true\n")),
    wrong(CI, "check.any_result", "A job may end in any way", CHECK, ('            and all(.[]; .result == "success")\n', "")),
    wrong(CI, "check.not_failed", "A job that was skipped is fine", CHECK, ('.result == "success"', '.result != "failure"')),
    wrong(CI, "check.any_number", "A job may be missing", CHECK, ("            length == 3\n", "            length > 0\n")),
    wrong(CI, "check.any_attempt", "The check of the terms may be of another attempt", CHECK, ('            and ."blocked-terms".outputs.attempt == $attempt\n', "")),
    wrong(CI, "check.skipped", "The required check is skipped if a job fails", CHECK, ("    if: ${{ always() }}\n    needs:", "    needs:")),
    wrong(CI, "check.waits_for_less", "The required check does not wait for the mistakes", CHECK, ("needs: [blocked-terms, tests, wrong]", "needs: [blocked-terms, tests]")),
    wrong(RULES, "missed.is_fine", "A mistake that nobody notices is fine", MISSED, ("    return missed > 0 or not these\n", "    return not these\n")),
    wrong(RULES, "missed.none", "No mistake at all is fine", MISSED, ("    return missed > 0 or not these\n", "    return missed > 0\n")),
    wrong(RULES, "missed.any_test", "Any test may notice it", MISSED, ("    left = [test for test in one.noticed_by if test not in seen]\n", "    left = [] if seen else [*one.noticed_by]\n")),
    wrong(RULES, "missed.useless", "A mistake that does not even run is noticed", MISSED, ('    if useless or not said["run"]:\n', '    if not said["run"]:\n')),
    wrong(RULES, "missed.last_line", "Only the last line says whether it runs", MISSED, ("NOT_EVEN_RUN.search(text)]", "NOT_EVEN_RUN.search(text.splitlines()[-1])]")),
    wrong(RULES, "missed.not_run", "A mistake for which no test has run is noticed", MISSED, ('    if useless or not said["run"]:\n', "    if useless:\n")),
    wrong(RULES, "missed.unchanged", "The unchanged copy may fail", MISSED, ('    if clean["failed"] or clean["broke"] or clean["run"] < len(tests):\n', "    if False:\n")),
    wrong(RULES, "missed.any_name", "A mistake that is not there is fine", MISSED, ("    if unknown:\n", "    if False:\n")),
    wrong(READER, "reader.is_fine", "A mistake in the reader that nobody notices is fine", MISSED_READER, ("    return missed > 0 or len(lines) <= 3\n", "    return len(lines) <= 3\n")),
    wrong(READER, "reader.breaks", "A reader that reads nothing is noticed", MISSED_READER, ('"no, it does not even read an order" if not reads else ', "")),
    wrong(READER, "reader.unchanged", "The unchanged reader may fail", MISSED_READER, ("    if noticed(text)[0]:\n", "    if False:\n")),
]

ALL = EVERY_ONE

if __name__ == "__main__":
    raise SystemExit(wrong_rules.main(sys.argv[1:], ALL))
