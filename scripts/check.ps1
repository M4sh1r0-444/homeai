param([string]$EnvFile = ".env.test", [string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    & $Python -X utf8 scripts/validate_env.py $EnvFile --test
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    # Only the validated test project: prevent a live worker sharing its DB with test workers.
    docker compose --env-file $EnvFile stop backend frontend
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    docker compose --env-file $EnvFile up -d --wait mysql
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    docker compose --env-file $EnvFile build backend frontend
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $ContractsMount = ((Join-Path (Split-Path $PSScriptRoot) 'docs/contracts').Replace('\', '/')) + ':/contracts:ro'
    docker compose --env-file $EnvFile run --rm --no-deps --volume $ContractsMount backend sh -c "ruff check . && python scripts/check_layers.py && python -m scripts.export_contracts --output /contracts --check && python -m scripts.migrate && python -m pytest -q --tb=short"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "lint、层检查、MySQL 后端测试及前端 lint/build 已通过。"
    Write-Host "端到端需重新启动测试服务后运行 npm run test:e2e；第六阶段 E1 专项可运行 npm run test:e2e -- arbitration.spec.js。"
} finally { Pop-Location }
