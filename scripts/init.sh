#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
config_file="${CG_CONFIG_FILE:-.env}"
project_name="${CG_PROJECT_NAME:-chenguang}"
case "$project_name" in cg-*|chenguang) ;; *) echo "项目名必须为 chenguang 或 cg- 开头" >&2; exit 1 ;; esac
if [ ! -f "$config_file" ]; then
  cp .env.example "$config_file"
  echo "已创建配置文件，请填写模型、向量化 API Key 和管理员密码后重新运行。"
  exit 1
fi
config_path="$(cd "$(dirname "$config_file")" && pwd -P)/$(basename "$config_file")"
case "$config_path" in "$PWD/"*) ;; *) echo "配置文件必须位于项目目录中" >&2; exit 1 ;; esac
config_file="${config_path#"$PWD/"}"
export CG_ENV_FILE="$config_path"
docker run --rm --name "cg-$project_name-init-config" -v "$PWD:/workspace" -w /workspace python:3.12-slim python scripts/prepare_env.py --env-file "$config_file"
docker compose -p "$project_name" --env-file "$config_file" -f docker/docker-compose.prod.yaml up -d --build --wait
docker compose -p "$project_name" --env-file "$config_file" -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_admin
printf "是否创建演示数据？这会调用已配置的模型和向量化服务。[y/N] "
if [ "${CG_SKIP_DEMO:-false}" = true ]; then answer=N; else read -r answer; fi
case "$answer" in
  y|Y) docker compose -p "$project_name" --env-file "$config_file" -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_demo ;;
  *) echo "已跳过演示数据。" ;;
esac
published_port="$(docker compose -p "$project_name" --env-file "$config_file" -f docker/docker-compose.prod.yaml port cg-frontend 80 | head -n 1)"
echo "平台已启动：http://localhost:${published_port##*:}"
