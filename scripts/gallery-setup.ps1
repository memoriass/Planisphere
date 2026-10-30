param(
    [ValidateSet('Local','Existing')][string]$DatabaseMode = 'Local',
    [string]$InstanceRoot = '',
    [string]$DatabaseUrl = '',
    [ValidatePattern('^[a-zA-Z][a-zA-Z0-9_]{0,62}$')][string]$DatabaseName = 'planisphere',
    [int]$DatabasePort = 55439,
    [string]$PostgresBin = '',
    [string]$Python = 'python',
    [switch]$Initialize,
    [switch]$CreateTestDatabase,
    [switch]$SkipFrontendBuild
)
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
if (-not $InstanceRoot) { $InstanceRoot = Join-Path $projectRoot '.runtime' }
elseif (-not [IO.Path]::IsPathRooted($InstanceRoot)) { $InstanceRoot = Join-Path $projectRoot $InstanceRoot }
$InstanceRoot = [IO.Path]::GetFullPath($InstanceRoot)
$configFile = Join-Path $InstanceRoot 'config/gallery.yaml'
$venvPython = Join-Path $InstanceRoot 'venv/Scripts/python.exe'
$previousPythonPath = $env:PYTHONPATH
$previousInstanceRoot = $env:GALLERY_INSTANCE_ROOT
$previousUvEnvironment = $env:UV_PROJECT_ENVIRONMENT
function Restore-GalleryEnvironment {
    if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $previousPythonPath }
    if ($null -eq $previousInstanceRoot) { Remove-Item Env:GALLERY_INSTANCE_ROOT -ErrorAction SilentlyContinue }
    else { $env:GALLERY_INSTANCE_ROOT = $previousInstanceRoot }
    if ($null -eq $previousUvEnvironment) { Remove-Item Env:UV_PROJECT_ENVIRONMENT -ErrorAction SilentlyContinue }
    else { $env:UV_PROJECT_ENVIRONMENT = $previousUvEnvironment }
}
trap { $failure = $_; Restore-GalleryEnvironment; throw $failure }

& $Python -c "import sys; assert (3, 12) <= sys.version_info[:2] < (3, 14), 'Python 3.12 or 3.13 is required'"
if ($LASTEXITCODE) { throw 'Python preflight failed; install Python 3.12 or 3.13.' }
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw 'uv is required for locked Python dependencies.'
}
if (-not $SkipFrontendBuild) {
    $nodeVersion = & node --version
    if ($LASTEXITCODE) { throw 'Node.js is required to build frontend; install Node.js or use -SkipFrontendBuild.' }
    if ([version]($nodeVersion.TrimStart('v')) -lt [version]'22.12') { throw 'Node.js 22.12 or newer is required.' }
    & npm.cmd --version | Out-Null
    if ($LASTEXITCODE) { throw 'npm is required to build frontend.' }
}
if ($DatabaseMode -eq 'Existing' -and -not $DatabaseUrl -and -not (Test-Path -LiteralPath $configFile)) {
    throw 'Existing PostgreSQL mode requires -DatabaseUrl for an existing empty database.'
}
if ($CreateTestDatabase -and $DatabaseMode -ne 'Local') {
    throw 'Automatic test database creation is available only for an explicit local PostgreSQL installation.'
}
$driveRoot = [IO.Path]::GetPathRoot($InstanceRoot)
if (([IO.DriveInfo]::new($driveRoot)).AvailableFreeSpace -lt 512MB) {
    throw "Less than 512 MiB is available for instance root $InstanceRoot."
}
$writableParent = $InstanceRoot
while (-not (Test-Path -LiteralPath $writableParent)) { $writableParent = Split-Path -Parent $writableParent }
$preflightProbe = Join-Path $writableParent "gallery-write-probe-$PID"
try { [IO.File]::WriteAllText($preflightProbe, 'ok') }
catch { throw "Instance root cannot be created or written under $writableParent." }
finally { if (Test-Path -LiteralPath $preflightProbe) { Remove-Item -LiteralPath $preflightProbe } }
if (Test-Path -LiteralPath $configFile) {
    try { $preflightConfig = Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json }
    catch { throw 'Existing instance config cannot be read as installer JSON.' }
    $DatabaseMode = $preflightConfig.database_mode
    $DatabaseUrl = $preflightConfig.database
    $DatabasePort = [int]$preflightConfig.database_port
}
if ($DatabaseMode -eq 'Existing') {
    $checkPython = if (Test-Path -LiteralPath $venvPython) { $venvPython } else {
        $sharedPython = Join-Path $projectRoot '.runtime/venv/Scripts/python.exe'
        if (Test-Path -LiteralPath $sharedPython) { $sharedPython } else { $Python }
    }
    & $checkPython -c 'import sqlalchemy' *> $null
    if ($LASTEXITCODE) {
        if (-not $Initialize) { throw 'PostgreSQL credential preflight needs SQLAlchemy; run -Initialize to install dependencies.' }
    } else {
        $env:GALLERY_PREFLIGHT_URL = $DatabaseUrl
        try {
            & $checkPython -c "import os,sys,sqlalchemy as sa; e=sa.create_engine(os.environ['GALLERY_PREFLIGHT_URL']); c=e.connect(); v=int(c.scalar(sa.text('SHOW server_version_num'))); c.close(); sys.exit(0 if v>=140000 else 2)" *> $null
            if ($LASTEXITCODE) { throw 'Existing PostgreSQL connection, credentials, database or version check failed (requires PostgreSQL 14+).' }
        } finally { Remove-Item Env:GALLERY_PREFLIGHT_URL -ErrorAction SilentlyContinue }
    }
} else {
    if ($DatabasePort -lt 1024 -or $DatabasePort -gt 65535) { throw 'DatabasePort must be 1024–65535.' }
    $preflightData = Join-Path $InstanceRoot 'pgdata/PG_VERSION'
    $ownPostgresRunning = $false
    if (Test-Path -LiteralPath $preflightData) {
        if ([int]([IO.File]::ReadAllText($preflightData).Trim()) -lt 14) { throw 'Local PostgreSQL 14 or newer is required.' }
        $preflightPgCtl = if ($PostgresBin) { Join-Path $PostgresBin 'pg_ctl.exe' } else { Join-Path $InstanceRoot 'postgres/pgsql/bin/pg_ctl.exe' }
        if (-not (Test-Path -LiteralPath $preflightPgCtl)) { $preflightPgCtl = Join-Path $projectRoot '.runtime/postgres/pgsql/bin/pg_ctl.exe' }
        if (Test-Path -LiteralPath $preflightPgCtl) {
            & $preflightPgCtl -D (Join-Path $InstanceRoot 'pgdata') status *> $null
            $ownPostgresRunning = $LASTEXITCODE -eq 0
            if ($ownPostgresRunning) {
                $pidFile = Join-Path $InstanceRoot 'pgdata/postmaster.pid'
                $runningPort = (Get-Content -LiteralPath $pidFile -TotalCount 4)[3].Trim()
                if ([int]$runningPort -ne $DatabasePort) {
                    throw "Selected pgdata is running on port $runningPort, not configured port $DatabasePort."
                }
            }
        }
    }
    if (-not $ownPostgresRunning) {
        $socket = [Net.Sockets.TcpClient]::new()
        try {
            $socket.Connect('127.0.0.1', $DatabasePort)
            throw "Port $DatabasePort is already in use by another process."
        } catch [Net.Sockets.SocketException] {
        } finally { $socket.Dispose() }
    }
}
if (-not $Initialize) {
    Write-Output "Preflight passed. Instance: $InstanceRoot; database mode: $DatabaseMode."
    Write-Output 'Run again with -Initialize to create resources and initialize an empty Gallery database.'
    Restore-GalleryEnvironment
    return
}
$env:PYTHONPATH = "$projectRoot;$projectRoot/server"
$env:GALLERY_INSTANCE_ROOT = $InstanceRoot
if ((Test-Path -LiteralPath (Join-Path $projectRoot 'server/config.yaml')) -and
    -not (Test-Path -LiteralPath $configFile) -and
    -not $PSBoundParameters.ContainsKey('InstanceRoot')) {
    throw 'This checkout has a legacy live config. Supply a separate -InstanceRoot for a new installation.'
}
foreach ($name in @('config','storage','storage/originals','storage/variants','storage/site-assets',
                    'models','tmp','cache','logs','backups')) {
    New-Item -ItemType Directory -Path (Join-Path $InstanceRoot $name) -Force | Out-Null
}
$probe = Join-Path $InstanceRoot "tmp/setup-probe-$PID"
try { [IO.File]::WriteAllText($probe, 'ok') } finally { if (Test-Path -LiteralPath $probe) { Remove-Item -LiteralPath $probe } }
$env:UV_PROJECT_ENVIRONMENT = Join-Path $InstanceRoot 'venv'
Push-Location $projectRoot
try {
    & uv sync --locked --python $Python
    if ($LASTEXITCODE) { throw 'Locked Python dependency installation failed.' }
} finally { Pop-Location }
if (-not $SkipFrontendBuild) {
    Push-Location (Join-Path $projectRoot 'frontend')
    try {
        & npm.cmd ci
        if ($LASTEXITCODE) { throw 'Frontend dependency installation failed.' }
        & npm.cmd run build
        if ($LASTEXITCODE) { throw 'Frontend build failed.' }
    } finally { Pop-Location }
}

if (Test-Path -LiteralPath $configFile) {
    try { $saved = Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json }
    catch { throw 'Existing instance config is not installer JSON; preserve it and use doctor/upgrade directly.' }
    $DatabaseMode = $saved.database_mode
    $DatabasePort = [int]$saved.database_port
    $DatabaseName = $saved.database_name
    if ($DatabaseMode -notin @('Local','Existing')) { throw 'Existing instance database mode is invalid.' }
    Write-Output 'Existing instance configuration preserved; retrying schema initialization.'
}
if ($DatabaseMode -eq 'Local') {
    if ($DatabasePort -lt 1024 -or $DatabasePort -gt 65535) { throw 'DatabasePort must be 1024–65535.' }
    if ($PostgresBin) {
        $pgBin = (Resolve-Path -LiteralPath $PostgresBin).Path
    } else {
        $pgBin = Join-Path $InstanceRoot 'postgres/pgsql/bin'
        $sharedBin = Join-Path $projectRoot '.runtime/postgres/pgsql/bin'
        if (-not (Test-Path -LiteralPath (Join-Path $pgBin 'pg_ctl.exe')) -and
            (Test-Path -LiteralPath (Join-Path $sharedBin 'pg_ctl.exe'))) { $pgBin = $sharedBin }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $pgBin 'pg_ctl.exe'))) {
        $archive = Join-Path $InstanceRoot 'postgresql.zip'
        Invoke-WebRequest 'https://get.enterprisedb.com/postgresql/postgresql-17.11-5-windows-x64-binaries.zip' -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $InstanceRoot 'postgres') -Force
        $pgBin = Join-Path $InstanceRoot 'postgres/pgsql/bin'
    }
    $pgCtl = Join-Path $pgBin 'pg_ctl.exe'
    $pgData = Join-Path $InstanceRoot 'pgdata'
    $passwordFile = Join-Path $InstanceRoot 'config/db-password'
    if (-not (Test-Path -LiteralPath $passwordFile)) {
        [IO.File]::WriteAllText($passwordFile, [guid]::NewGuid().ToString('N'))
    }
    $databasePassword = [IO.File]::ReadAllText($passwordFile)
    if (-not (Test-Path -LiteralPath (Join-Path $pgData 'PG_VERSION'))) {
        & (Join-Path $pgBin 'initdb.exe') -D $pgData -U gallery "--pwfile=$passwordFile" --auth=scram-sha-256 --encoding=UTF8 --locale=C
        if ($LASTEXITCODE) { throw 'Local PostgreSQL initdb failed; inspect the selected instance root.' }
    }
    & $pgCtl -D $pgData status *> $null
    if ($LASTEXITCODE -ne 0) {
        $socket = [Net.Sockets.TcpClient]::new()
        try {
            $socket.Connect('127.0.0.1', $DatabasePort)
            throw "Port $DatabasePort is already in use by another process."
        } catch [Net.Sockets.SocketException] {
        } finally { $socket.Dispose() }
        $pgLog = Join-Path $InstanceRoot 'logs/postgres.log'
        $pgArgs = @('-D', ('"' + $pgData + '"'), '-l', ('"' + $pgLog + '"'),
                    '-o', ('"-h 127.0.0.1 -p ' + $DatabasePort + '"'), '-w', 'start')
        $pgStart = Start-Process -FilePath $pgCtl -ArgumentList $pgArgs -PassThru -WindowStyle Hidden `
            -RedirectStandardOutput (Join-Path $InstanceRoot 'logs/pg_ctl.out.log') `
            -RedirectStandardError (Join-Path $InstanceRoot 'logs/pg_ctl.err.log')
        if (-not $pgStart.WaitForExit(60000)) {
            Stop-Process -Id $pgStart.Id -Force
            throw 'Local PostgreSQL startup timed out; inspect logs/postgres.log and logs/pg_ctl.err.log.'
        }
        if ($pgStart.ExitCode) { throw 'Local PostgreSQL startup failed; inspect logs/postgres.log and logs/pg_ctl.err.log.' }
    }
    $env:PGPASSWORD = $databasePassword
    try {
        $psql = Join-Path $pgBin 'psql.exe'
        $exists = & $psql -h 127.0.0.1 -p $DatabasePort -U gallery -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='$DatabaseName'"
        if ($LASTEXITCODE) { throw 'Local PostgreSQL connection check failed.' }
        if ($exists -ne '1') {
            & (Join-Path $pgBin 'createdb.exe') -h 127.0.0.1 -p $DatabasePort -U gallery $DatabaseName
            if ($LASTEXITCODE) { throw 'Gallery database creation failed.' }
        }
        if ($CreateTestDatabase) {
            $testExists = & $psql -h 127.0.0.1 -p $DatabasePort -U gallery -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='gallery_test'"
            if ($LASTEXITCODE) { throw 'Test database connection check failed.' }
            if ($testExists -ne '1') {
                & (Join-Path $pgBin 'createdb.exe') -h 127.0.0.1 -p $DatabasePort -U gallery gallery_test
                if ($LASTEXITCODE) { throw 'Optional test database creation failed.' }
            }
        }
    } finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
    $DatabaseUrl = "postgresql://gallery:${databasePassword}@127.0.0.1:${DatabasePort}/$DatabaseName"
} else {
    if (-not (Test-Path -LiteralPath $configFile)) {
        $env:GALLERY_INSTALL_DATABASE_URL = $DatabaseUrl
        try {
            & $venvPython -c "import os, sqlalchemy as sa; connection=sa.create_engine(os.environ['GALLERY_INSTALL_DATABASE_URL']).connect(); connection.execute(sa.text('SELECT 1')); connection.close()"
            if ($LASTEXITCODE) { throw 'Existing PostgreSQL connection failed; check URL, permissions and server.' }
        } finally { Remove-Item Env:GALLERY_INSTALL_DATABASE_URL -ErrorAction SilentlyContinue }
    }
}
if (-not (Test-Path -LiteralPath $configFile)) {
    $settings = [ordered]@{
        gallery_managed_database = $true
        database_mode = $DatabaseMode
        database_port = $DatabasePort
        database_name = $DatabaseName
        database = $DatabaseUrl
        data_dir = (Join-Path $InstanceRoot 'storage')
        gallery_site_asset_storage = 'file'
        data_url = '/api/gallery/media/'
        secret = ([guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'))
    }
    $settings | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $configFile -Encoding utf8
}
& $venvPython -m app init
if ($LASTEXITCODE) { throw 'Schema initialization failed. Configuration and resources were preserved; fix the cause and retry.' }
& $venvPython -m app doctor
if ($LASTEXITCODE) { throw 'Post-initialization diagnostics failed; inspect the report above.' }
$adminCount = & $venvPython -c "import config.runtime; import sqlalchemy as sa; from szurubooru import db; from szurubooru.model import User; print(db.session.scalar(sa.select(sa.func.count()).select_from(User)))"
if ($LASTEXITCODE) { throw 'Could not inspect first-administrator state.' }
if ([int]$adminCount -eq 0) {
    & $venvPython -m app bootstrap-token
    if ($LASTEXITCODE) { throw 'Could not issue the local first-administrator token.' }
} else {
    Write-Output 'First administrator already exists; bootstrap remains closed.'
}
Write-Output 'Installation ready. Start scripts/gallery-run.ps1 -InstanceRoot <this instance path> and a second worker terminal.'
Restore-GalleryEnvironment
