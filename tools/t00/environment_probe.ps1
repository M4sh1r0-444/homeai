param(
    [string]$Python312 = 'C:\Users\21279\AppData\Local\Programs\Python\Python312\python.exe'
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$checks = [System.Collections.Generic.List[object]]::new()
function Invoke-Probe {
    param([string]$Name, [string]$Executable, [string[]]$Arguments)
    try {
        $resolved = (Get-Command $Executable -ErrorAction Stop).Source
        $output = @(& $Executable @Arguments 2>&1 | ForEach-Object { "$_" })
        $exitCode = $LASTEXITCODE
        $checks.Add([ordered]@{ name=$Name; executable=$resolved; arguments=$Arguments; exitCode=$exitCode; output=($output -join "`n") })
    } catch {
        $checks.Add([ordered]@{ name=$Name; executable=$Executable; arguments=$Arguments; exitCode=$null; error=$_.Exception.Message })
    }
}
Invoke-Probe -Name node -Executable node -Arguments @('--version')
Invoke-Probe -Name npm -Executable npm.cmd -Arguments @('--version')
Invoke-Probe -Name defaultPython -Executable python -Arguments @('--version')
Invoke-Probe -Name projectPython -Executable $Python312 -Arguments @('--version')
Invoke-Probe -Name dockerClient -Executable docker -Arguments @('--version')
Invoke-Probe -Name compose -Executable docker -Arguments @('compose','version')
Invoke-Probe -Name dockerEngine -Executable docker -Arguments @('info','--format','{{json .ServerVersion}}')
Invoke-Probe -Name mysqlClient -Executable mysql -Arguments @('--version')
Invoke-Probe -Name git -Executable git -Arguments @('--version')
Invoke-Probe -Name gitWorkspace -Executable git -Arguments @('-C',$root,'rev-parse','--is-inside-work-tree')
$system = [ordered]@{ os=[Environment]::OSVersion.VersionString; processor=$env:PROCESSOR_IDENTIFIER }
try {
    $system.osDetails = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,OSArchitecture
    $system.cpu = (Get-CimInstance Win32_Processor).Name
    $system.memoryBytes = (Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory
    $system.services = @(Get-Service '*docker*','*mysql*' | ForEach-Object { @{name=$_.Name;status=$_.Status.ToString()} })
} catch { $system.detailsError = $_.Exception.Message }
$browsers = @(
    'C:\Program Files\Google\Chrome\Application\chrome.exe',
    'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
) | Where-Object { Test-Path -LiteralPath $_ } | ForEach-Object { @{path=$_; version=(Get-Item -LiteralPath $_).VersionInfo.ProductVersion} }
$entries = @('docker-compose.yml','start.ps1','start.sh','scripts/check.ps1','scripts/check.sh','backend/scripts/check_layers.py','frontend/package.json','backend/app')
$entryStatus = [ordered]@{}
foreach($entry in $entries){$entryStatus[$entry] = Test-Path -LiteralPath (Join-Path $root $entry)}
$configured = [ordered]@{}
foreach($key in @('DATABASE_URL','TEST_DATABASE_URL','MYSQL_HOST','MYSQL_DATABASE')) {
    $configured[$key] = -not [string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($key))
}
$result = [ordered]@{
    checkedAt=[DateTime]::UtcNow.ToString('o'); system=$system; checks=$checks;
    browsers=@($browsers); futureT01Entries=$entryStatus;
    databaseEnvironmentKeysPresent=$configured; authenticatedDatabaseConnectionAttempted=$false
}
$target = Join-Path $root 'docs/test-reports/evidence/t00-environment.json'
New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
$json = $result | ConvertTo-Json -Depth 8
Set-Content -LiteralPath $target -Value $json -Encoding utf8
Write-Output $json
# Inspection succeeds even when it documents a missing prerequisite; inspect each check's exitCode.
