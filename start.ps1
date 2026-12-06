param([string]$EnvFile = ".env", [string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    & $Python -X utf8 scripts/validate_env.py $EnvFile
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    docker info --format '{{.ServerVersion}}'
    if ($LASTEXITCODE -ne 0) { throw "Docker 引擎不可用" }
    docker compose --env-file $EnvFile up --build -d --wait --wait-timeout 180
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "服务已就绪；访问地址见配置 APP_ORIGIN。此入口不清库。"
} finally { Pop-Location }
