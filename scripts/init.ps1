$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if (-not (Test-Path -LiteralPath '.env')) {
  Copy-Item -LiteralPath '.env.example' -Destination '.env'
  Write-Host '已从 .env.example 创建 .env，请填写 DeepSeek、向量化 API Key 和管理员密码后重新运行。'
  exit 1
}
docker run --rm --name cg-init-config -v "$((Get-Location).Path):/workspace" -w /workspace python:3.12-slim python scripts/prepare_env.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose --env-file .env -f docker/docker-compose.prod.yaml up -d --build --wait
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose --env-file .env -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_admin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$answer = Read-Host '是否创建演示数据？这会调用已配置的模型和向量化服务 (y/N)'
if ($answer -match '^(y|Y)$') {
  docker compose --env-file .env -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_demo
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host '已跳过演示数据。'
}
$port = if ($env:FRONTEND_PORT) { $env:FRONTEND_PORT } else { '8088' }
Write-Host "平台已启动：http://localhost:$port"
