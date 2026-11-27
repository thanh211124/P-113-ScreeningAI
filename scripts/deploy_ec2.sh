#!/usr/bin/env bash
# Smart, fast zero-touch deploy script for AWS EC2.
# Usage: bash scripts/deploy_ec2.sh [branch] [prev_sha]
#
# Tối ưu tốc độ re-deploy (10-25s thay vì 3-5 phút) & đảm bảo an toàn khi retry:
# - Lưu SHA đã deploy thành công vào `.last_deployed_sha` CHỈ SAU KHI `/health` trả 200 OK
#   (nếu lần deploy trước gãy giữa chừng, lần chạy tiếp theo sẽ tự chạy lại đầy đủ không bị skip nhầm).
# - Bật DOCKER_BUILDKIT=1 để tái sử dụng 100% layer cache (apt-get + pip install = 0s nếu requirements không đổi).
# - Chỉ chạy `alembic upgrade head`, `seed_standard_jds`, `npm ci` và frontend build khi vùng tương ứng thay đổi.
# - Chạy `docker image prune -f` dọn các dangling image `<none>` cũ tránh đầy ổ cứng EC2 (vẫn giữ BuildKit cache).

set -euo pipefail

BRANCH="${1:-dev}"
PREV_SHA="${2:-}"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATE_FILE="${APP_DIR}/.last_deployed_sha"
WEB_ROOT="${WEB_ROOT:-/var/www/p113}"
CONTAINER_NAME="${CONTAINER_NAME:-p113-backend}"
IMAGE_NAME="${IMAGE_NAME:-p113-backend:latest}"

export DOCKER_BUILDKIT=1

echo "==> [1/6] Syncing git branch '${BRANCH}' in ${APP_DIR}"
cd "${APP_DIR}"

LAST_SUCCESS_SHA=""
if [ -f "${STATE_FILE}" ]; then
  LAST_SUCCESS_SHA="$(tr -d '[:space:]' < "${STATE_FILE}" || true)"
elif [ -n "${PREV_SHA}" ]; then
  LAST_SUCCESS_SHA="${PREV_SHA}"
fi

git fetch origin
git checkout "${BRANCH}"
git pull --ff-only origin "${BRANCH}"
AFTER_SHA="$(git rev-parse HEAD)"

if [ ! -f "${APP_DIR}/.env" ]; then
  echo "ERROR: Missing ${APP_DIR}/.env on EC2." >&2
  exit 1
fi

# Chỉ dùng incremental diff khi:
# 1. Có LAST_SUCCESS_SHA hợp lệ từ lần deploy thành công trước đó (khác AFTER_SHA), VÀ
# 2. Container backend đang thực sự RUNNING (dùng `docker ps`, không dùng `docker ps -a`).
CHANGED_FILES=""
if [ -n "${LAST_SUCCESS_SHA}" ] \
  && [ "${LAST_SUCCESS_SHA}" != "${AFTER_SHA}" ] \
  && git cat-file -e "${LAST_SUCCESS_SHA}^{commit}" 2>/dev/null \
  && docker ps --format '{{.Names}}' | grep -qx "${CONTAINER_NAME}"; then
  CHANGED_FILES="$(git diff --name-only "${LAST_SUCCESS_SHA}" "${AFTER_SHA}" || true)"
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

echo "==> Change plan (full=${should_run_full}): backend=${NEED_BACKEND}, migrate=${NEED_MIGRATE}, seed=${NEED_SEED}, frontend=${NEED_FRONTEND}, npm_ci=${NEED_NPM_CI}"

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

echo "==> [6/6] Verifying /health endpoint & pruning dangling images"
curl --retry 15 --retry-delay 2 --retry-connrefused -fsS http://127.0.0.1/health
echo ""

if [ "${NEED_BACKEND}" = true ]; then
  docker image prune -f >/dev/null 2>&1 || true
fi

# Chỉ ghi nhận SHA thành công sau khi /health đã trả 200 OK
printf '%s\n' "${AFTER_SHA}" > "${STATE_FILE}"

echo "==> Deploy completed successfully (${AFTER_SHA})!"
