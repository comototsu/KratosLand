set -eu

PID_FILE=".yaci-devnet.pid"
YACI_PID_FILE="$HOME/.yaci-cli/yaci-cli.pid"
API_URL="http://localhost:8080/api/v1/"
DEVNET_PID=""

if ! command -v yaci-devkit >/dev/null 2>&1; then
  echo "yaci-devkit is not installed. Install it with: npm install -g @bloxbean/yaci-devkit"
  exit 1
fi
if ! command -v setsid >/dev/null 2>&1; then
  echo "setsid is required to isolate and safely stop this project's devnet."
  exit 1
fi
if [ -f "$PID_FILE" ]; then
  old_pid="$(sed -n '1p' "$PID_FILE")"
  case "$old_pid" in
    ""|*[!0-9]*) echo "Invalid project devnet PID file: $PID_FILE"; exit 1 ;;
  esac
  if kill -0 "-$old_pid" 2>/dev/null; then
    echo "This project already has a devnet process group (PID $old_pid)."
    exit 1
  fi
  rm -f "$PID_FILE"
fi
if [ -f "$YACI_PID_FILE" ]; then
  echo "Yaci's global PID file already exists; inspect it before starting another instance."
  exit 1
fi
node scripts/check-devnet-ports.mjs

cleanup() {
  status=$?
  trap - EXIT INT TERM
  if [ -n "$DEVNET_PID" ] && kill -0 "-$DEVNET_PID" 2>/dev/null; then
    kill -TERM "-$DEVNET_PID" 2>/dev/null || true
    waited=0
    while kill -0 "-$DEVNET_PID" 2>/dev/null && [ "$waited" -lt 15 ]; do
      sleep 1
      waited=$((waited + 1))
    done
    kill -KILL "-$DEVNET_PID" 2>/dev/null || true
  fi
  if [ -n "$DEVNET_PID" ]; then
    wait "$DEVNET_PID" 2>/dev/null || true
    if [ -f "$PID_FILE" ] && [ "$(sed -n '1p' "$PID_FILE")" = "$DEVNET_PID" ]; then
      rm -f "$PID_FILE"
    fi
  fi
  node scripts/set-env.mjs --clear || echo "Could not clear the Yaci connection values from ../.env."
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "Starting isolated Yaci DevKit devnet (Ctrl-C to stop) ..."
setsid yaci-devkit up --enable-yaci-store &
DEVNET_PID=$!
(umask 077; printf '%s\n' "$DEVNET_PID" > "$PID_FILE")

node -e '
const deadline = Date.now() + 150000;
async function waitForIndexer() {
  try {
    const response = await fetch("'"$API_URL"'blocks/latest", {
      signal: AbortSignal.timeout(3000),
    });
    if (response.ok) return;
  } catch {}
  if (Date.now() >= deadline) {
    console.error("Timed out waiting for the Yaci indexer; connection values were not published.");
    process.exit(1);
  }
  setTimeout(waitForIndexer, 3000);
}
waitForIndexer();
' || exit 1

node scripts/set-env.mjs
echo "Yaci is ready; connection details are available to off-chain consumers."
wait "$DEVNET_PID"