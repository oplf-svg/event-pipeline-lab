"""What decides whether something is red. The scripts, and what the workflow starts, run for real. All that they start is a stand-in, and
one of those fails."""

import contextlib
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

import wrong
import wrong_rules

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS, CI = ROOT / ".github" / "scripts", ROOT / ".github" / "workflows" / "ci.yml"
LOOKED_AT = "05497c785345546161607905f608e35f15077e36483d4e554088262d9ce768a9"
# It writes down its words, and ends with 1 if it is the one that has to fail, or one that always does.
STAND_IN = """#!/bin/sh
echo "$(basename "$0") $*" >> "$CALLS"
[ "$(basename "$0") $1" != "${ALWAYS:-}" ] && [ "$(($(wc -l < "$CALLS")))" -ne "$FAILS" ]
"""


def jobs_of(workflow):
    """Of each job its lines, without those that are only a remark."""
    found = {}
    for line in workflow.split("\njobs:\n")[1].splitlines():
        if name := re.fullmatch(r"  ([a-z-]+):", line):
            found[name[1]] = []
        elif line.strip() and not line.strip().startswith("#"):
            found[list(found)[-1]].append(line)
    return found


def steps_of(lines):
    """What the steps of a job run, each as one text."""
    found, depth = [], None
    for line in lines:
        here = len(line) - len(line.lstrip())
        if depth is not None and here > depth:
            found[-1] += line.strip() + "\n"
        elif run := re.fullmatch(r"( +)(?:- )?run: (.+)", line):
            depth = len(line) - len(line.lstrip(" -")) if run[2] == "|" else None
            found.append("" if run[2] == "|" else run[2] + "\n")
        else:
            depth = None
    return found


class Red(unittest.TestCase):
    def go(self, command, real=(), fails=0, left_out=(), **env):
        """Runs something in a folder in which only the scripts that are named are real. How it ended, and what it has started."""
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            for name in ("bin/docker", "bin/timeout", "bin/xargs", "bin/sleep", "bin/python3", "build/venv/bin/python", *(f".github/scripts/{path.name}" for path in SCRIPTS.glob("*.sh"))):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(STAND_IN)
                path.chmod(0o755)
            for name in real:
                shutil.copy(SCRIPTS / name, root / ".github" / "scripts" / name)
            for name in left_out:
                (root / name).unlink()
            calls = root / "calls"
            calls.touch()
            env = {"PATH": f"{root / 'bin'}:{os.environ['PATH']}", "CALLS": str(calls), "FAILS": str(fails)} | env
            # As GitHub starts it.
            (root / "step.sh").write_text(command)
            done = subprocess.run(["bash", "-e", "step.sh"], cwd=root, env=env, capture_output=True, text=True, timeout=60)
            return done.returncode, calls.read_text().splitlines()

    def test_whatever_fails_makes_a_script_red(self):
        for script, words, env in (("tests.sh", "", {"GITHUB_ACTIONS": "true"}), ("wrong.sh", "1/4", {}), ("prepare.sh", "", {})):
            command = f"bash .github/scripts/{script} {words}\n"
            ended, calls = self.go(command, [script], **env)
            self.assertEqual(ended, 0)
            self.assertGreater(len(calls), 0)
            for fails, call in enumerate(calls, 1):
                with self.subTest(script, fails=call):
                    ended, these = self.go(command, [script], fails, **env)
                    self.assertEqual((ended, these), (1, calls[:fails]))

    def test_a_venv_that_cannot_be_made_is_red(self):
        for fails in (0, 1):
            ended, calls = self.go("bash .github/scripts/prepare.sh\n", ["prepare.sh"], fails, ["build/venv/bin/python"])
            self.assertEqual(calls, ["python3 -m venv build/venv"])
            # Nobody has made it, also if it was said.
            self.assertNotEqual(ended, 0)

    def test_the_real_brokers_make_it_red(self):
        command, real = "bash .github/scripts/kafka.sh\n", ["kafka.sh"]
        ended, calls = self.go(command, real)
        self.assertEqual(ended, 0)
        at = {what: next(number for number, call in enumerate(calls, 1) if call.startswith(what)) for what in ("prepare.sh", "python", "docker pull", "timeout")}
        for what in ("prepare.sh", "python", "timeout"):
            with self.subTest(what):
                ended, these = self.go(command, real, at[what])
                self.assertEqual(ended, 1)
                # It is tidied up all the same, as soon as there can be something.
                self.assertEqual(any(call.startswith("docker network prune") for call in these), what != "prepare.sh")
        # A pull may fail once, and not twice.
        for how, wanted in (({"fails": at["docker pull"]}, (0, 2, 1)), ({"ALWAYS": "docker pull"}, (1, 2, 0))):
            with self.subTest(how):
                ended, these = self.go(command, real, **how)
                self.assertEqual((ended, *(sum(call.startswith(what) for call in these) for what in ("docker pull", "timeout"))), wanted)

    def test_every_test_and_every_mistake_is_started(self):
        _, calls = self.go("bash .github/scripts/tests.sh\n", ["tests.sh"])
        _, others = self.go("bash .github/scripts/kafka.sh\n", ["kafka.sh"])
        started = set(re.findall(r"tests/(test_[a-z]+)\.py", "\n".join(calls + others)))
        self.assertEqual(started, {path.stem for path in (ROOT / "tests").glob("test_*.py")})
        # And whoever is started does something.
        for path in (ROOT / "tests").glob("test_*.py"):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"@unittest\.skip.*\n(@.*\n)*class ", path.name)
            self.assertRegex(path.read_text(encoding="utf-8"), r'\nif __name__ == "__main__":\n(    .*\n|\n)*    unittest\.main\(\)\n$', path.name)
        for path in (ROOT / "tests").glob("wrong*.py"):
            self.assertRegex(path.read_text(encoding="utf-8"), r'\nif __name__ == "__main__":\n    raise SystemExit\(.*main\(sys\.argv\[1:\].*\)\n$', path.name)
        _, calls = self.go("bash .github/scripts/wrong.sh 2/4\n", ["wrong.sh"])
        self.assertEqual({call for call in calls if "wrong" in call}, {f"python -B tests/{path.name} 2/4" for path in (ROOT / "tests").glob("wrong*.py")})

    def test_the_workflow_is_the_one_that_was_looked_at(self):
        """There are more ways to start nothing than the tests below can see. Whoever changes it has to change this, too."""
        self.assertEqual(hashlib.sha256(CI.read_bytes()).hexdigest(), LOOKED_AT)

    def test_the_workflow_starts_the_scripts_so_that_they_count(self):
        workflow = CI.read_text(encoding="utf-8")
        jobs = jobs_of(workflow)
        started = {job: [step for step in steps_of(lines) if ".github/scripts/" in step and "blocked_terms" not in step] for job, lines in jobs.items()}
        self.assertEqual({job: len(steps) for job, steps in started.items() if steps}, {"tests": 1, "wrong": 1})
        for job, script in (("tests", "tests.sh"), ("wrong", "wrong.sh")):
            for fails in (0, 1):
                with self.subTest(job, fails=fails):
                    ended, calls = self.go(started[job][0], fails=fails, PART="1/4")
                    self.assertEqual((ended, len(calls), calls[0].split()[0]), (fails, 1, script))
            # Nothing decides whether it starts, and a step that fails is not passed over.
            self.assertEqual([line for line in jobs[job] if re.match(r" +(- )?(if|continue-on-error|shell|defaults):", line) and "always()" not in line], [])
        self.assertNotIn("continue-on-error", workflow)

    @unittest.skipUnless(shutil.which("jq") or os.environ.get("EVERY_ENGINE"), "jq is not here")
    def test_the_required_check_is_green_only_if_every_job_is(self):
        jobs = jobs_of(CI.read_text(encoding="utf-8"))
        others = sorted(jobs.keys() - {"ci"})
        (decides,) = steps_of(jobs["ci"])
        # It runs also if another job has failed, because GitHub counts a check that was skipped as passed. And it waits for all.
        self.assertIn("    if: ${{ always() }}", jobs["ci"])
        (needs,) = (re.fullmatch(r"    needs: \[(.+)\]", line)[1] for line in jobs["ci"] if line.startswith("    needs:"))
        self.assertEqual(sorted(re.split(r",\s*", needs)), others)

        def said(results, attempt="1"):
            with tempfile.TemporaryDirectory() as folder:
                path = pathlib.Path(folder, "step.sh")
                path.write_text(decides)
                return subprocess.run(["bash", "-e", str(path)], env={"PATH": os.environ["PATH"], "RESULTS": json.dumps(results), "ATTEMPT": attempt}, capture_output=True, timeout=60).returncode

        good = {job: {"result": "success", "outputs": {"attempt": "1"} if job == "blocked-terms" else {}} for job in others}
        self.assertEqual(said(good), 0)
        for job in others:
            for result in ("failure", "cancelled", "skipped", "", None):
                with self.subTest(job, result=result):
                    self.assertNotEqual(said(good | {job: good[job] | {"result": result}}), 0)
            with self.subTest(job, what="is not there"):
                self.assertNotEqual(said({name: one for name, one in good.items() if name != job}), 0)
        for what, results, attempt in (("nothing", {}, "1"), ("of another attempt", good, "2"), ("another job", good | {"other": {"result": "success"}}, "1")):
            with self.subTest(what):
                self.assertNotEqual(said(results, attempt), 0)

    def test_a_mistake_that_nobody_notices_is_red(self):
        one = next(one for one in wrong_rules.EVERY_ONE if one.name == "run.any_sum")
        fine, seen = {"run": 1, "failed": [], "broke": []}, [[one.noticed_by[0], "AssertionError: x"]]
        for what, answer, red in (
            ("noticed", fine | {"failed": seen}, False), ("noticed because it breaks", fine | {"broke": seen}, False), ("not noticed", fine, True),
            ("another test is red", fine | {"failed": [["test_rows.Rows.test_x", "x"]]}, True), ("it does not even run", fine | {"broke": [[one.noticed_by[0], "x\nNameError: name 'x'"]]}, True),
            ("DuckDB refuses it", fine | {"broke": [[one.noticed_by[0], "_duckdb.BinderException: x\n\nLINE 1: x\n        ^"]]}, True), ("no test has run", fine | {"run": 0, "broke": seen}, True),
        ):
            with self.subTest(what), unittest.mock.patch.object(wrong_rules, "noticed", lambda text, file, tests, answer=answer: answer if file else fine), contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
                self.assertEqual(bool(wrong_rules.main([one.name])), red)
        # Nothing is not enough, and a copy without a mistake has to pass.
        with contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
            with unittest.mock.patch.object(wrong_rules, "noticed", lambda *_: fine):
                self.assertTrue(wrong_rules.main([], []))
            with unittest.mock.patch.object(wrong_rules, "noticed", lambda *_: fine | {"failed": seen}), self.assertRaises(SystemExit):
                wrong_rules.main([one.name])
            for words in (["0/4"], ["5/4"], ["no.such"]):
                with self.assertRaises(SystemExit):
                    wrong_rules.main(words)

    def test_a_mistake_in_the_reader_that_nobody_notices_is_red(self):
        one = wrong.ALL[0]
        for what, answer, red in (("noticed", ({*one.noticed_by}, True), False), ("not noticed", ({"something else"}, True), True), ("it does not even read an order", ({*one.noticed_by}, False), True)):
            with self.subTest(what), unittest.mock.patch.object(wrong, "noticed", lambda text, answer=answer: (set(), True) if text == wrong.looks.READER.read_text(encoding="utf-8") else answer), contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": ""}):
                self.assertEqual(bool(wrong.main([one.name])), red)
        with contextlib.redirect_stdout(io.StringIO()), unittest.mock.patch.object(wrong, "noticed", lambda _: ({"something"}, True)), self.assertRaises(SystemExit):
            wrong.main([one.name])


if __name__ == "__main__":
    unittest.main()
