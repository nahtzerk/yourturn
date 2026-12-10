#!/bin/sh
# Runs a hook script with the first working Python. No Python -> exit 0: the hooks fail open.
# The `-c ''` probe skips the Windows Store python3 stub, which is on PATH but cannot run.
script="$1"
shift
for py in python3 python; do
  if "$py" -c '' >/dev/null 2>&1; then
    exec "$py" "$(dirname "$0")/$script" "$@"
  fi
done
exit 0
