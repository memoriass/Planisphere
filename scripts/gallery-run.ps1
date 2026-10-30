param([ValidateSet('web','worker')][string]$Mode = 'web', [int]$Port = 8787, [string]$InstanceRoot = '', [string]$PythonPath = '',
      [ValidateSet('all','general','analysis','metadata','local-tags','import','thumbnail','background-removal')][string]$Queue = 'all')
$ErrorActionPreference = 'Stop'
$previousPythonPath = $env:PYTHONPATH
$previousInstanceRoot = $env:GALLERY_INSTANCE_ROOT
try {
$projectRoot = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
if (-not $InstanceRoot) { $InstanceRoot = Join-Path $projectRoot '.runtime' }
elseif (-not [IO.Path]::IsPathRooted($InstanceRoot)) { $InstanceRoot = Join-Path $projectRoot $InstanceRoot }
$InstanceRoot = [IO.Path]::GetFullPath($InstanceRoot)
$configFile = Join-Path $InstanceRoot 'config/gallery.yaml'
$legacy = -not $PSBoundParameters.ContainsKey('InstanceRoot') -and
          -not (Test-Path -LiteralPath $configFile) -and
          (Test-Path -LiteralPath (Join-Path $projectRoot 'server/config.yaml'))
if (-not (Test-Path -LiteralPath $configFile) -and -not $legacy) { throw 'Run scripts/gallery-setup.ps1 -Initialize first.' }
if (-not $legacy) { $env:GALLERY_INSTANCE_ROOT = $InstanceRoot }
else { Remove-Item Env:GALLERY_INSTANCE_ROOT -ErrorAction SilentlyContinue }
$runtimeDir = if ($legacy) { Join-Path $projectRoot '.runtime' } else { $InstanceRoot }
$python = if ($PythonPath) { [IO.Path]::GetFullPath($PythonPath) } else { Join-Path $runtimeDir 'venv/Scripts/python.exe' }
if (-not (Test-Path -LiteralPath $python)) { throw 'Instance Python environment is missing; rerun setup.' }
$databaseMode = if ($legacy) { 'Local' } else { (Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json).database_mode }
if ($databaseMode -eq 'Local') {
    $pgBin = Join-Path $runtimeDir 'postgres/pgsql/bin'
    if (-not (Test-Path -LiteralPath (Join-Path $pgBin 'pg_ctl.exe'))) { $pgBin = Join-Path $projectRoot '.runtime/postgres/pgsql/bin' }
    $pgData = Join-Path $runtimeDir 'pgdata'
    & (Join-Path $pgBin 'pg_ctl.exe') -D $pgData status *> $null
    if ($LASTEXITCODE -eq 0 -and -not $legacy) {
        $runningPort = (Get-Content -LiteralPath (Join-Path $pgData 'postmaster.pid') -TotalCount 4)[3].Trim()
        $configuredPort = (Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json).database_port
        if ([int]$runningPort -ne [int]$configuredPort) { throw 'Local PostgreSQL is running on a different port than instance config.' }
    }
    if ($LASTEXITCODE -ne 0) {
        $log = if ($legacy) { Join-Path $runtimeDir 'postgres.log' } else { Join-Path $runtimeDir 'logs/postgres.log' }
        $portOption = if ($legacy) { '' } else { "-h 127.0.0.1 -p $((Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json).database_port)" }
        $pgArgs = @('-D', ('"' + $pgData + '"'), '-l', ('"' + $log + '"'),
                    '-o', ('"' + $portOption + '"'), '-w', 'start')
        $pgStart = Start-Process -FilePath (Join-Path $pgBin 'pg_ctl.exe') -ArgumentList $pgArgs `
            -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $runtimeDir 'pg_ctl.out.log') `
            -RedirectStandardError (Join-Path $runtimeDir 'pg_ctl.err.log')
        if (-not $pgStart.WaitForExit(60000)) {
            Stop-Process -Id $pgStart.Id -Force
            throw 'Database startup timed out; inspect the instance PostgreSQL log.'
        }
        if ($pgStart.ExitCode) { throw 'Database startup failed; inspect the instance PostgreSQL log.' }
    }
}
$env:PYTHONPATH = "$projectRoot;$projectRoot/server"
$command = if ($Mode -eq 'web') { 'serve' } else { 'worker' }
& $python -m app $command --port $Port --queue $Queue
} finally {
    if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $previousPythonPath }
    if ($null -eq $previousInstanceRoot) { Remove-Item Env:GALLERY_INSTANCE_ROOT -ErrorAction SilentlyContinue }
    else { $env:GALLERY_INSTANCE_ROOT = $previousInstanceRoot }
}
