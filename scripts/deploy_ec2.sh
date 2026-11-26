#!/usr/bin/env bash
# Zero-touch deploy script for AWS EC2 (Backend Docker + Alembic + RAG Seed + Frontend Nginx).
# Usage: bash scripts/deploy_ec2.sh [branch]

set -euo pipefail

BRANCH="${1:-dev}"
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WEB_ROOT="${WEB_ROOT:-/var/www/p113}"
CONTAINER_NAME="${CONTAINER_NAME:-p113-backend}"
IMAGE_NAME="${IMAGE_NAME:-p113-backend:latest}"

echo "==> [1/6] Syncing git branch '${BRANCH}' in ${APP_DIR}"
cd "${APP_DIR}"
git fetch origin
git checkout "${BRANCH}"
git pull --ff-only origin "${BRANCH}"

if [ ! -f "${APP_DIR}/.env" ]; then
  echo "ERROR: Missing ${APP_DIR}/.env on EC2." >&2
  exit 1
fi

echo "==> [2/6] Building backend Docker image (${IMAGE_NAME})"
docker build -t "${IMAGE_NAME}" .

echo "==> [3/6] Running Alembic migrations & Standard JD RAG seed"
docker run --rm --env-file .env "${IMAGE_NAME}" alembic upgrade head
docker run --rm --env-file .env "${IMAGE_NAME}" python -m scripts.seed_standard_jds

echo "==> [4/6] Restarting backend container (${CONTAINER_NAME})"
docker rm -f "${CONTAINER_NAME}" 2>/dev/null || true
docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  --env-file .env \
  -p 127.0.0.1:8000:8000 \
  "${IMAGE_NAME}"

echo "==> [5/6] Building & publishing frontend to ${WEB_ROOT}"
cd "${APP_DIR}/P-113-frontend"
if [ ! -f .env.production ]; then
  printf 'VITE_API_URL=/api\n' > .env.production
fi
npm ci
npm run build
sudo mkdir -p "${WEB_ROOT}"
sudo rsync -a --delete dist/ "${WEB_ROOT}/"

echo "==> [6/6] Verifying /health endpoint & pruning dangling images"
curl --retry 15 --retry-delay 2 --retry-connrefused -fsS http://127.0.0.1/health
echo ""
docker image prune -f >/dev/null 2>&1 || true

echo "==> Deploy completed successfully!"
