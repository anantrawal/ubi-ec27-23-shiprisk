#!/bin/bash
# Runs the backend and pipeline unit tests. The stack must be running.
set -eo pipefail
cd "$(dirname "$0")/.."
docker compose exec -T backend python -m pytest tests/ -q --cov=. --cov-report=term | tail -n 25
docker compose run --rm pipeline python -m pytest tests/ -q
