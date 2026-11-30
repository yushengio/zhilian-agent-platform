param(
  [string]$EnvFile = '.env',
  [string]$ProjectName = 'chenguang',
  [switch]$SkipDemo
)
$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
if ($ProjectName -ne 'chenguang' -and $ProjectName -notmatch '^cg-[a-z0-9-]+$') { throw '项目名必须为 chenguang 或 cg- 开头' }
if (-not (Test-Path -LiteralPath $EnvFile)) {
  Copy-Item -LiteralPath '.env.example' -Destination $EnvFile
  Write-Host '已创建配置文件，请填写模型、向量化 API Key 和管理员密码后重新运行。'
  exit 1
}
$resolvedConfig = (Resolve-Path -LiteralPath $EnvFile).Path
$projectRoot = (Get-Location).Path.TrimEnd('\', '/') + [System.IO.Path]::DirectorySeparatorChar
if (-not $resolvedConfig.StartsWith($projectRoot, [System.StringComparison]::OrdinalIgnoreCase)) { throw '配置文件必须位于项目目录中' }
$relativeConfig = $resolvedConfig.Substring($projectRoot.Length).Replace('\', '/')
$env:CG_ENV_FILE = $resolvedConfig
docker run --rm --name "cg-$ProjectName-init-config" -v "$((Get-Location).Path):/workspace" -w /workspace python:3.12-slim python scripts/prepare_env.py --env-file $relativeConfig
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose -p $ProjectName --env-file $EnvFile -f docker/docker-compose.prod.yaml up -d --build --wait
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
docker compose -p $ProjectName --env-file $EnvFile -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_admin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$answer = if ($SkipDemo) { 'N' } else { Read-Host '是否创建演示数据？这会调用已配置的模型和向量化服务 (y/N)' }
if ($answer -match '^(y|Y)$') {
  docker compose -p $ProjectName --env-file $EnvFile -f docker/docker-compose.prod.yaml exec -T cg-backend python -m scripts.seed_demo
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} else {
  Write-Host '已跳过演示数据。'
}
$binding = docker compose -p $ProjectName --env-file $EnvFile -f docker/docker-compose.prod.yaml port cg-frontend 80
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$port = ($binding | Select-Object -First 1).Split(':')[-1]
Write-Host "平台已启动：http://localhost:$port"
