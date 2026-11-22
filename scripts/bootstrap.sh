#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON_BIN="${PYTHON_BIN:-python3.12}"
"$PYTHON_BIN" -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 required"'
"$PYTHON_BIN" -m venv .venv
.venv/bin/python -c 'import sys; assert sys.version_info[:2] == (3,12), "Existing venv has wrong Python version; recreate it"'
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.lock
if [[ "${1:-}" == "--test" ]]; then
  .venv/bin/python -m pip install --disable-pip-version-check -r requirements-test.lock
fi
.venv/bin/python -m pip check
