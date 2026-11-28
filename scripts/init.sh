#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
if [ ! -f .env ]; then
  cp .env.example .env
  echo "已从 .env.example 创建 .env，请填写 DeepSeek、向量化 API Key 和管理员密码后重新运行。"
  exit 1
fi
docker run --rm --name cg-init-config -v "$PWD:/workspace" -w /workspace python:3.12-slim python scripts/prepare_env.py
docker compose --env-file .env -f docker/docker-compose.prod.yaml up -d --build --wait
docker compose --env-file .env -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_admin
printf "是否创建演示数据？这会调用已配置的模型和向量化服务。[y/N] "
read -r answer
case "$answer" in
  y|Y) docker compose --env-file .env -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_demo ;;
  *) echo "已跳过演示数据。" ;;
esac
echo "平台已启动：http://localhost:${FRONTEND_PORT:-8088}"
