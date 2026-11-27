#!/usr/bin/env bash
# Smart, fast zero-touch deploy script for AWS EC2.
# Usage: bash scripts/deploy_ec2.sh [branch] [prev_sha]
#
# Tối ưu tốc độ re-deploy (10-25s thay vì 3-5 phút):
# - Bật DOCKER_BUILDKIT=1 để tái sử dụng 100% layer cache (apt-get + pip install = 0s nếu requirements không đổi).
# - Chỉ rebuild backend khi code backend/Docker/requirements/alembic/data thay đổi.
# - Chỉ chạy `alembic upgrade head` khi thư mục `alembic/` thay đổi.
# - Chỉ chạy `seed_standard_jds` khi `data/standard_jds/` hoặc `scripts/seed_standard_jds.py` thay đổi.
# - Chỉ chạy `npm ci` khi `package-lock.json` thay đổi; chỉ build frontend khi `P-113-frontend/` thay đổi.

set -euo pipefail

BRANCH="${1:-dev}"
PREV_SHA="${2:-}"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WEB_ROOT="${WEB_ROOT:-/var/www/p113}"
CONTAINER_NAME="${CONTAINER_NAME:-p113-backend}"
IMAGE_NAME="${IMAGE_NAME:-p113-backend:latest}"

export DOCKER_BUILDKIT=1

echo "==> [1/6] Syncing git branch '${BRANCH}' in ${APP_DIR}"
cd "${APP_DIR}"
BEFORE_SHA="${PREV_SHA:-$(git rev-parse HEAD)}"
git fetch origin
git checkout "${BRANCH}"
git pull --ff-only origin "${BRANCH}"
AFTER_SHA="$(git rev-parse HEAD)"

if [ ! -f "${APP_DIR}/.env" ]; then
  echo "ERROR: Missing ${APP_DIR}/.env on EC2." >&2
  exit 1
fi

# Xác định các vùng thay đổi (nếu BEFORE_SHA == AFTER_SHA hoặc thiếu container -> chạy full an toàn)
CHANGED_FILES=""
if [ "${BEFORE_SHA}" != "${AFTER_SHA}" ] && docker ps -a --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  CHANGED_FILES="$(git diff --name-only "${BEFORE_SHA}" "${AFTER_SHA}" || true)"
fi

should_run_full=false
if [ -z "${CHANGED_FILES}" ]; then
  should_run_full=true
fi

has_match() {
  local pattern="$1"
  if [ "${should_run_full}" = true ]; then
    return 0
  fi
  echo "${CHANGED_FILES}" | grep -Eq "${pattern}"
}

NEED_BACKEND=false
NEED_MIGRATE=false
NEED_SEED=false
NEED_FRONTEND=false
NEED_NPM_CI=false

has_match '^(src/|prompts/|data/standard_jds/|alembic/|alembic\.ini|Dockerfile|\.dockerignore|requirements.*\.txt|scripts/seed_standard_jds\.py)' && NEED_BACKEND=true
has_match '^(alembic/|alembic\.ini)' && NEED_MIGRATE=true
has_match '^(data/standard_jds/|scripts/seed_standard_jds\.py)' && NEED_SEED=true
has_match '^P-113-frontend/' && NEED_FRONTEND=true
has_match '^P-113-frontend/package(-lock)?\.json' && NEED_NPM_CI=true

echo "==> Change plan: backend=${NEED_BACKEND}, migrate=${NEED_MIGRATE}, seed=${NEED_SEED}, frontend=${NEED_FRONTEND}, npm_ci=${NEED_NPM_CI}"

if [ "${NEED_BACKEND}" = true ]; then
  echo "==> [2/6] Building backend Docker image (${IMAGE_NAME}) with BuildKit cache"
  docker build -t "${IMAGE_NAME}" .

  if [ "${NEED_MIGRATE}" = true ]; then
    echo "==> [3a/6] Running Alembic migrations"
    docker run --rm --env-file .env "${IMAGE_NAME}" alembic upgrade head
  else
    echo "==> [3a/6] Skipping Alembic migrations (no changes in alembic/)"
  fi

  if [ "${NEED_SEED}" = true ]; then
    echo "==> [3b/6] Running Standard JD RAG seed"
    docker run --rm --env-file .env "${IMAGE_NAME}" python -m scripts.seed_standard_jds
  else
    echo "==> [3b/6] Skipping RAG seed (no changes in data/standard_jds/)"
  fi

  echo "==> [4/6] Restarting backend container (${CONTAINER_NAME})"
  docker rm -f "${CONTAINER_NAME}" 2>/dev/null || true
  docker run -d \
    --name "${CONTAINER_NAME}" \
    --restart unless-stopped \
    --env-file .env \
    -p 127.0.0.1:8000:8000 \
    "${IMAGE_NAME}"
else
  echo "==> [2-4/6] Skipping backend rebuild & restart (no backend changes)"
fi

if [ "${NEED_FRONTEND}" = true ]; then
  echo "==> [5/6] Building & publishing frontend to ${WEB_ROOT}"
  cd "${APP_DIR}/P-113-frontend"
  if [ ! -f .env.production ]; then
    printf 'VITE_API_URL=/api\n' > .env.production
  fi
  if [ "${NEED_NPM_CI}" = true ] || [ ! -d node_modules ]; then
    npm ci
  else
    echo "    Skipping npm ci (package-lock.json unchanged)"
  fi
  npm run build
  sudo mkdir -p "${WEB_ROOT}"
  sudo rsync -a --delete dist/ "${WEB_ROOT}/"
else
  echo "==> [5/6] Skipping frontend build (no changes in P-113-frontend/)"
fi

echo "==> [6/6] Verifying /health endpoint"
curl --retry 15 --retry-delay 2 --retry-connrefused -fsS http://127.0.0.1/health
echo ""

echo "==> Deploy completed successfully!"
