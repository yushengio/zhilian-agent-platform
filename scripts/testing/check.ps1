param([Parameter(Mandatory=$true)][string]$Python, [string]$Task = '11')
$ErrorActionPreference = 'Stop'
$repoRoot = Resolve-Path (Join-Path $PSScriptRoot '../..')
Set-Location $repoRoot
$env:SETTINGS_ENV_FILE = 'none'
$env:DB_NAME = 'chenguang_test'
$env:REDIS_DB = '15'
$env:DB_PASSWORD = '123456'
$env:REDIS_PASSWORD = '123456'
$env:MINIO_SECRET_KEY = 'minioadmin123'
$checks = @(
    @{Name='pytest'; Exe=$Python; Args=@('-m','pytest','-q')},
    @{Name='ruff'; Exe=$Python; Args=@('-m','ruff','check','.')},
    @{Name='diff'; Exe='git'; Args=@('diff','--check')},
    @{Name='tsc'; Exe='npx.cmd'; Args=@('tsc','-b'); Front=$true},
    @{Name='lint'; Exe='npm.cmd'; Args=@('run','lint'); Front=$true},
    @{Name='format'; Exe='npm.cmd'; Args=@('run','format:check'); Front=$true},
    @{Name='vitest'; Exe='npm.cmd'; Args=@('test'); Front=$true},
    @{Name='build'; Exe='npm.cmd'; Args=@('run','build'); Front=$true}
)
$results = @()
foreach ($check in $checks) {
    Set-Location $(if ($check.Front) { Join-Path $repoRoot 'app' } else { $repoRoot })
    $log = Join-Path $repoRoot ".cache/$Task-$($check.Name).txt"
    & $check.Exe @($check.Args) *> $log
    $code = $LASTEXITCODE
    $results += @{command="$($check.Exe) $($check.Args -join ' ')"; exit_code=$code; log=$log}
    Write-Output "$($check.Name): exit $code"
    Get-Content -LiteralPath $log -Tail 5
    if ($code -ne 0) { break }
}
Set-Location $repoRoot
$results | ConvertTo-Json | Set-Content -Encoding utf8 ".cache/$Task-checks.json"
if ($results[-1].exit_code -ne 0) { exit $results[-1].exit_code }
