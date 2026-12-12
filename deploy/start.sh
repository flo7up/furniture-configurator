#!/bin/sh
# Container entry point: keep the owner's criteria next to the other quality data on /data, starting
# from the repository's criteria the first time.
set -e
if [ -n "$FC_CRITERIA" ] && [ ! -f "$FC_CRITERIA" ]; then
  cp /app/evals/criteria.yaml "$FC_CRITERIA" 2>/dev/null || true
fi
exec fc serve --host 0.0.0.0 --port "${PORT:-8000}"
