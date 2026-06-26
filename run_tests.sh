#!/usr/bin/env bash
# Run the test suite. Use this on any machine with Python 3.9+ and pytest installed.
#
# Note: on this Windows dev box, Hermes's venv python (in PATH) lacks pytest,
# so we invoke the system Python explicitly. On a clean checkout elsewhere, just:
#     pip install -e ".[dev]"
#     pytest -q
cd "$(dirname "$0")"
python -m pytest -q
