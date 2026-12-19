#!/usr/bin/env bash
# ============================================================
# Whimsy V2 — Podman run script
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IMAGE="localhost/whimsy:latest"
CONTAINER="whimsy"
NETWORK="ai-net"
# Container and host use the same number because it is also the page's origin. 7861, the original
# Whimsy's port, since the cutover (WHIMSY_SERVICES_PLAN.md S-13).
PORT="7861"

REBUILD=0
BUILD_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --rebuild|-r) REBUILD=1; shift ;;
    --build-only) BUILD_ONLY=1; REBUILD=1; shift ;;   # build the image, start nothing (stack frontend add|update)
    --port|-p)    PORT="$2"; shift 2 ;;
    --help|-h)
      echo "Usage: $0 [--rebuild] [--build-only] [--port PORT]"
      exit 0 ;;
    *) echo "Unknown flag: $1"; exit 1 ;;
  esac
done

if [[ "$REBUILD" -eq 1 ]] || ! podman image exists "$IMAGE"; then
  echo "==> Building image $IMAGE …"
  # amd64 pinned HERE (the workstation's build), not in the Containerfile: compose installs
  # on other machines — Apple Silicon included — must keep building for their own arch. The
  # pin is what keeps a wrongly-cached base from slipping in: a python:3.12-slim pulled as
  # arm64 once had Iguana's container running under emulation (2026-10-27).
  # Muninn (the shared memory package) from the sibling checkout when there is one, so a
  # change there is in the next rebuild; otherwise the Containerfile's pinned commit.
  MUNINN_CTX=()
  if [[ -f "$SCRIPT_DIR/../muninn/pyproject.toml" ]]; then
    echo "==> Muninn from the local checkout $(cd "$SCRIPT_DIR/../muninn" && pwd)"
    MUNINN_CTX=(--build-context "muninn-src=$SCRIPT_DIR/../muninn")
  fi
  # Bifrost (jp-auth's client package) likewise.
  if [[ -f "$SCRIPT_DIR/../bifrost/pyproject.toml" ]]; then
    echo "==> Bifrost from the local checkout $(cd "$SCRIPT_DIR/../bifrost" && pwd)"
    MUNINN_CTX+=(--build-context "bifrost-src=$SCRIPT_DIR/../bifrost")
  fi
  podman build --format docker --platform linux/amd64 "${MUNINN_CTX[@]}" \
    -t "$IMAGE" -f "$SCRIPT_DIR/Containerfile" "$SCRIPT_DIR"
fi

[[ "$BUILD_ONLY" -eq 1 ]] && { echo "==> Built $IMAGE"; exit 0; }

if podman container exists "$CONTAINER"; then
  echo "==> Removing existing container $CONTAINER …"
  podman rm -f "$CONTAINER"
fi

mkdir -p "$SCRIPT_DIR/data"

if podman network exists "$NETWORK"; then
  NET_ARG="--network=$NETWORK"
  KOBOLD_URL="http://koboldcpp:5001"
  echo "==> Joining network: $NETWORK (backends reachable by container name)"
else
  NET_ARG="--network=host"
  KOBOLD_URL="http://localhost:5001"
  echo "==> Network '$NETWORK' not found; falling back to host networking"
fi

# Accounts are jp-auth's and the library is narrative_engine's, both on $NETWORK by name. With
# WHIMSY_NPC_MAKER=on, characters move to npc_maker and the Studio draws portraits with it (NPC_MAKER_PLAN.md).
SVC_ARG=(-e "JP_AUTH_URL=${JP_AUTH_URL:-http://jp-auth:8080}"
         -e "NARRATIVE_ENGINE_URL=${NARRATIVE_ENGINE_URL:-http://narrative_engine:7860}"
         -e "NPC_MAKER_URL=${NPC_MAKER_URL:-http://npc_maker:7865}"
         -e "WHIMSY_NPC_MAKER=${WHIMSY_NPC_MAKER:-off}")

# Timezone. The container clock is NOT wrong — it shares the host kernel, so the instant
# is identical. But the image ships no TZ and /etc/localtime -> Etc/UTC, so everything the
# app renders as local time came out in UTC: `created_at` on cards/sessions/memories and
# log lines.
# Derived from the host rather than hardcoded, so it follows the machine; override by
# exporting TZ. tzdata is present in the image, so the zone name resolves.
TZ_VAL="${TZ:-$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo UTC)}"
echo "==> Timezone: $TZ_VAL"

echo "==> Starting $CONTAINER on port $PORT …"
podman run -d \
  --name "$CONTAINER" \
  --restart unless-stopped \
  $NET_ARG \
  -p "${PORT}:${PORT}" \
  -e "WHIMSY_PORT=${PORT}" \
  -e "KOBOLD_URL=${KOBOLD_URL}" \
  -e "TZ=${TZ_VAL}" \
  -v "$SCRIPT_DIR/data:/app/data:z" \
  "${SVC_ARG[@]}" \
  "$IMAGE"

echo ""
echo "✓  Whimsy V2 is running."
echo "   Open: http://127.0.0.1:${PORT}/   (other devices: http://$(hostname -s).local:${PORT}/)"
echo "   Logs: podman logs -f $CONTAINER"
echo "   Stop: podman stop $CONTAINER"
