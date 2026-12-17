param([Parameter(Mandatory)][ValidateSet("full", "blank")][string]$Profile,
      [string]$EnvFile = ".env.demo", [string]$Python = "python")
$ErrorActionPreference = "Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    & $Python -X utf8 scripts/demo.py $Profile --env-file $EnvFile
    exit $LASTEXITCODE
} finally { Pop-Location }
