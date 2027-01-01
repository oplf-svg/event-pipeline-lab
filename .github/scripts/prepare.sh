#!/usr/bin/env bash
# Puts the packages into build/venv, each checked against its fingerprint.
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -x build/venv/bin/python ] || "${PYTHON:-python3}" -m venv build/venv
build/venv/bin/python -m pip install --quiet --disable-pip-version-check --require-hashes --only-binary :all: --no-deps --requirement requirements.txt
# So that everybody can see what it was.
build/venv/bin/python -VV
build/venv/bin/python -m pip list --disable-pip-version-check
