#!/bin/zsh
set -euo pipefail

PROJECT_DIR="/Users/macmini-dofu/git/x-digest"
PYTHON="/usr/bin/python3"

cd "$PROJECT_DIR"
exec "$PYTHON" "$PROJECT_DIR/scripts/collect_x_digest.py" --min-interval-hours 36
