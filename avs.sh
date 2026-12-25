#!/usr/bin/env bash
# One-command launcher for Autonomous Video Studio (AVS) on macOS (Docker Desktop) and Linux (Ubuntu/WSL2).
# Keeps Compose defaults safe (STUDIO_NO_SPEND=1, publisher off, long programs off unless enabled).
#
# Usage:
#   ./avs.sh                 # Base stack: db, migrate, api, renderer, worker, web
#   ./avs.sh --with-motion   # Require private runsc motion broker socket + compose.motion.yaml (Linux only)
#   ./avs.sh --with-publisher
#   ./avs.sh --bootstrap     # Create first admin workspace (prompts for name & email)
#   ./avs.sh --check-only    # Validate config & environment without starting services
#   ./avs.sh --logs          # Follow api/worker/renderer logs
#   ./avs.sh --stop          # Stop services (preserves volumes/data)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

WITH_MOTION=0
WITH_PUBLISHER=0
DO_BOOTSTRAP=0
CHECK_ONLY=0
DO_LOGS=0
DO_STOP=0

for arg in "$@"; do
  case "$arg" in
    --with-motion)    WITH_MOTION=1 ;;
    --with-publisher) WITH_PUBLISHER=1 ;;
    --bootstrap)      DO_BOOTSTRAP=1 ;;
    --check-only)     CHECK_ONLY=1 ;;
    --logs)           DO_LOGS=1 ;;
    --stop)           DO_STOP=1 ;;
    -h|--help)
      sed -n '2,12p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

env_val() {
  local name="$1" default="${2:-}"
  if [[ -n "${!name:-}" ]]; then
    printf '%s' "${!name}"
    return
  fi
  if [[ -f "$ROOT/.env" ]]; then
    local line
    line="$(grep -E "^[[:space:]]*${name}=" "$ROOT/.env" | tail -n 1 || true)"
    if [[ -n "$line" ]]; then
      printf '%s' "${line#*=}" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//'
      return
    fi
  fi
  printf '%s' "$default"
}

if [[ ! -f "$ROOT/.env" ]]; then
  echo "ERROR: .env not found in $ROOT. Copy .env.example to .env and fill required secrets first." >&2
  exit 1
fi

command -v docker >/dev/null 2>&1 || { echo "ERROR: docker CLI not found." >&2; exit 1; }

# Never print secret values; verify required keys are non-empty.
for req in STUDIO_DB_PASSWORD STUDIO_ENCRYPTION_KEY; do
  if [[ -z "$(env_val "$req")" ]]; then
    echo "ERROR: $req is empty in .env." >&2
    exit 1
  fi
done

WEB_PORT="$(env_val STUDIO_WEB_PORT 5173)"
NO_SPEND="$(env_val STUDIO_NO_SPEND 1)"
LONG_FLAG="$(env_val STUDIO_ENABLE_LONG_PROGRAMS 0)"
MOTION_DIR="$(env_val AVS_MOTION_SOCKET_DIRECTORY)"
MANIM_IMG="$(env_val STUDIO_MANIM_IMAGE)"
REMOTION_IMG="$(env_val STUDIO_REMOTION_IMAGE)"
REMOTION_LIC="$(env_val STUDIO_REMOTION_LICENSE_DETERMINATION)"

echo "=== AVS Linux Full Stack Preflight (no secrets printed) ==="
echo "  STUDIO_NO_SPEND=$NO_SPEND"
echo "  STUDIO_ENABLE_LONG_PROGRAMS=$LONG_FLAG"
echo "  STUDIO_MANIM_IMAGE=$([[ -n "$MANIM_IMG" ]] && echo "pinned" || echo "unset")"
echo "  STUDIO_REMOTION_IMAGE=$([[ -n "$REMOTION_IMG" ]] && echo "pinned" || echo "unset")"
echo "  STUDIO_REMOTION_LICENSE_DETERMINATION=${REMOTION_LIC:-unset}"

COMPOSE=(docker compose -f compose.yaml)
if [[ "$WITH_MOTION" -eq 1 || ( -n "$MOTION_DIR" && -S "${MOTION_DIR}/render.sock" ) ]]; then
  if [[ -z "$MOTION_DIR" ]]; then
    echo "ERROR: --with-motion requires AVS_MOTION_SOCKET_DIRECTORY in .env." >&2
    exit 1
  fi
  if [[ ! -S "${MOTION_DIR}/render.sock" ]]; then
    echo "ERROR: Motion broker socket not found at ${MOTION_DIR}/render.sock." >&2
    echo "       Start avs-motion first: sudo systemctl enable --now avs-motion" >&2
    echo "       Check logs: sudo journalctl -u avs-motion -n 80" >&2
    exit 1
  fi
  COMPOSE+=(-f infra/compose.motion.yaml)
  echo "  Motion broker: attached (${MOTION_DIR}/render.sock)"
elif [[ -n "$MOTION_DIR" ]]; then
  echo "  WARNING: AVS_MOTION_SOCKET_DIRECTORY is set ($MOTION_DIR) but render.sock is missing." >&2
  echo "           Starting without motion overlay; Manim/Remotion will report unavailable." >&2
  echo "           Pass --with-motion to fail closed until avs-motion is running." >&2
else
  echo "  Motion broker: not configured (standard renderer only; Manim/Remotion disabled)"
fi

"${COMPOSE[@]}" config --quiet
echo "  Compose config: OK"

if [[ "$DO_STOP" -eq 1 ]]; then
  "${COMPOSE[@]}" down
  exit 0
fi

if [[ "$DO_LOGS" -eq 1 ]]; then
  "${COMPOSE[@]}" logs -f api worker renderer
  exit 0
fi

if [[ "$CHECK_ONLY" -eq 1 ]]; then
  echo "Preflight complete (--check-only)."
  exit 0
fi

SERVICES=(db migrate api renderer worker web)
if [[ "$WITH_PUBLISHER" -eq 1 ]]; then
  SERVICES+=(publisher)
else
  echo "  Publisher: omitted (pass --with-publisher when publishing is authorized)"
fi

echo "=== Starting: ${SERVICES[*]} ==="
"${COMPOSE[@]}" up --build -d --wait "${SERVICES[@]}"
"${COMPOSE[@]}" ps --all

if [[ "$DO_BOOTSTRAP" -eq 1 ]]; then
  BS_NAME="${AVS_BOOTSTRAP_NAME:-}"
  BS_EMAIL="${AVS_BOOTSTRAP_EMAIL:-}"
  if [[ -z "$BS_NAME" ]]; then read -r -p "Workspace name [Studio]: " BS_NAME; BS_NAME="${BS_NAME:-Studio}"; fi
  if [[ -z "$BS_EMAIL" ]]; then read -r -p "Admin email: " BS_EMAIL; fi
  "${COMPOSE[@]}" exec api python -m studio bootstrap --name "$BS_NAME" --email "$BS_EMAIL"
fi

echo "=== Verifying API, renderer, and motion runtimes ==="
"${COMPOSE[@]}" exec -T api python -c "import urllib.request as u; print('  api /health/ready:', u.urlopen('http://127.0.0.1:8000/health/ready', timeout=5).read().decode())"
"${COMPOSE[@]}" exec -T worker python -c "
from studio.runtime_adapters import available_runtimes
for k, v in available_runtimes().items():
    print(f'  runtime {k}: available={v.available} ({v.detail})')
"

echo ""
echo "AVS is running at http://127.0.0.1:${WEB_PORT}/"
echo "To forward from another machine over SSH:"
echo "  ssh -N -L ${WEB_PORT}:127.0.0.1:${WEB_PORT} USER@YOUR_VM_IP"
echo "Logs: ./avs.sh --logs   |   Stop: ./avs.sh --stop"
