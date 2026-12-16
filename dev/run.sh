#!/usr/bin/env bash
# Start a local Home Assistant with this integration and a fake UpSnap server.
# The first run also creates the owner (dev/dev), adds UpSnap and a dashboard.
#
#   dev/run.sh            # start (Ctrl+C stops both)
#   dev/run.sh --reset    # forget the Home Assistant state and start over
set -euo pipefail
cd "$(dirname "$0")/.."

HA_PORT=8123
UPSNAP_PORT=18090
CONFIG=dev/config

[[ -x .venv/bin/hass ]] || {
  echo "Create the venv first (see README, Development)." >&2
  exit 1
}
if [[ "${1:-}" == "--reset" ]]; then
  find "$CONFIG" -mindepth 1 -maxdepth 1 \
    ! -name configuration.yaml ! -name custom_components -exec rm -rf {} +
  rm -f dev/token.txt
fi

.venv/bin/python dev/fake_upsnap.py --port "$UPSNAP_PORT" --delay 20 &
FAKE=$!
.venv/bin/hass -c "$CONFIG" &
HASS=$!
trap 'kill $FAKE $HASS 2>/dev/null; wait' EXIT INT TERM

echo "Waiting for Home Assistant on port $HA_PORT..."
until curl -sf "http://localhost:$HA_PORT/api/onboarding" >/dev/null; do sleep 2; done
if [[ ! -f dev/token.txt ]]; then
  .venv/bin/python dev/bootstrap_ha.py --ha "http://localhost:$HA_PORT" \
    --upsnap "http://127.0.0.1:$UPSNAP_PORT"
fi
echo "Open http://localhost:$HA_PORT/upsnap-dev (user dev, password dev)."
wait
