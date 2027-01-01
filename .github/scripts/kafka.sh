#!/usr/bin/env bash
# The stream for real: three brokers of Kafka on this machine, which are killed, forget, and are emptied. Needs Linux and Docker.
set -euo pipefail
cd "$(dirname "$0")/../.."

bash .github/scripts/prepare.sh
export EVERY_ENGINE=yes
mkdir -p build/public build/kafka
rm -f build/public/kafka.md build/kafka/*.txt
ended() {
  # If something has failed: what the brokers and the takers said in the end.
  if [ "$1" != 0 ]; then
    for id in $(docker ps --all --quiet --filter label=event-pipeline-lab); do docker logs --tail 40 "$id" 2>&1 || true; done
    tail -n 40 build/kafka/*.txt 2> /dev/null || true
  fi
  # Also then: what stands in it has passed.
  if [ -n "${GITHUB_STEP_SUMMARY:-}" ] && [ -f build/public/kafka.md ]; then cat build/public/kafka.md >> "$GITHUB_STEP_SUMMARY"; fi
  # If this fails, it says nothing about the test.
  docker ps --all --quiet --filter label=event-pipeline-lab | xargs --no-run-if-empty docker rm --force --volumes > /dev/null || true
  docker network prune --force --filter label=event-pipeline-lab > /dev/null || true
}
trap 'ended $?' EXIT
image="$(build/venv/bin/python -B -c 'import sys; sys.path.insert(0, "tests"); import brokers; print(brokers.IMAGE)')"
docker pull --quiet "$image" || { sleep 30; docker pull --quiet "$image"; }
timeout 1800 build/venv/bin/python -B tests/test_kafka.py --verbose
