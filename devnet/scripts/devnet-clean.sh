set -eu

PID_FILE=".yaci-devnet.pid"

if [ ! -f "$PID_FILE" ]; then
  node scripts/set-env.mjs --clear
  echo "No project-owned Yaci process was recorded."
  exit 0
fi

pid="$(sed -n '1p' "$PID_FILE")"
case "$pid" in
  ""|*[!0-9]*) echo "Invalid project devnet PID file: $PID_FILE"; exit 1 ;;
esac

if ! kill -0 "$pid" 2>/dev/null; then
  if kill -0 "-$pid" 2>/dev/null; then
    echo "The recorded process group is alive, but its owner PID is gone; refusing to signal it."
    exit 1
  fi
  rm -f "$PID_FILE"
  node scripts/set-env.mjs --clear
  echo "Removed a stale project devnet PID file."
  exit 0
fi

process_group="$(ps -p "$pid" -o pgid= 2>/dev/null | tr -d ' ')"
process_command="$(ps -p "$pid" -o args= 2>/dev/null || true)"
case "$process_command" in
  *yaci-devkit*up*--enable-yaci-store*) ;;
  *) echo "PID $pid does not identify this project's Yaci command; refusing to stop it."; exit 1 ;;
esac
if [ "$process_group" != "$pid" ]; then
  echo "PID $pid is not the expected isolated process group; refusing to stop it."
  exit 1
fi

echo "Stopping the project-owned Yaci process group $pid ..."
kill -TERM "-$pid" 2>/dev/null || true
waited=0
while kill -0 "-$pid" 2>/dev/null && [ "$waited" -lt 15 ]; do
  sleep 1
  waited=$((waited + 1))
done
kill -KILL "-$pid" 2>/dev/null || true

if [ -f "$PID_FILE" ] && [ "$(sed -n '1p' "$PID_FILE")" = "$pid" ]; then
  rm -f "$PID_FILE"
fi
node scripts/set-env.mjs --clear
echo "Cleared Yaci-managed connection values from ../.env."