#!/usr/bin/env bash
# Keep local validation and hosted CI on the same frozen dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."
pnpm install --frozen-lockfile
pnpm test
python3 "$(dirname "$0")/version_plan.py" check-base
