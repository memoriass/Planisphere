param([string]$InstanceRoot = '', [string]$BackupRoot = '', [string]$PostgresBin = '')
$ErrorActionPreference = 'Stop'
$projectRoot = (Resolve-Path -LiteralPath (Split-Path -Parent $PSScriptRoot)).Path
if (-not $InstanceRoot) { $InstanceRoot = Join-Path $projectRoot '.runtime' }
elseif (-not [IO.Path]::IsPathRooted($InstanceRoot)) { $InstanceRoot = Join-Path $projectRoot $InstanceRoot }
$InstanceRoot = [IO.Path]::GetFullPath($InstanceRoot)
$configFile = Join-Path $InstanceRoot 'config/gallery.yaml'
$legacy = -not (Test-Path -LiteralPath $configFile) -and -not $PSBoundParameters.ContainsKey('InstanceRoot') -and
          (Test-Path -LiteralPath (Join-Path $projectRoot 'server/config.yaml'))
if ($legacy) {
    $configFile = Join-Path $projectRoot 'server/config.yaml'
    $python = Join-Path $projectRoot '.runtime/venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $python)) { throw 'Legacy Gallery Python environment is missing.' }
    $previousPythonPath = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = "$projectRoot;$projectRoot/server"
        $settingsJson = & $python -c "import os,json; os.environ.pop('GALLERY_INSTANCE_ROOT',None); import config.runtime; from szurubooru import config; print(json.dumps({'database':config.config['database'],'data_dir':config.config['data_dir']}))"
    } finally {
        if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
        else { $env:PYTHONPATH = $previousPythonPath }
    }
    if ($LASTEXITCODE) { throw 'Legacy Gallery config could not be read.' }
    $settings = $settingsJson | ConvertFrom-Json
    $storageRoot = [IO.Path]::GetFullPath($settings.data_dir).TrimEnd('\','/')
} else {
    if (-not (Test-Path -LiteralPath $configFile)) { throw 'Instance config is missing.' }
    $settings = Get-Content -LiteralPath $configFile -Raw | ConvertFrom-Json
    $storageRoot = [IO.Path]::GetFullPath($settings.data_dir).TrimEnd('\','/')
}
if (-not (Test-Path -LiteralPath $storageRoot)) { throw 'Configured media root does not exist.' }
$url = [Uri]$settings.database
$parts = $url.UserInfo.Split(':', 2)
if ($parts.Count -ne 2) { throw 'Database URL needs a password for pg_dump.' }
$databaseName = $url.AbsolutePath.TrimStart('/')
if (-not $databaseName) { throw 'Database name is missing.' }
$databasePort = if ($url.Port -gt 0) { $url.Port } else { 5432 }
if (-not $BackupRoot) { $BackupRoot = Join-Path $InstanceRoot 'backups' }
elseif (-not [IO.Path]::IsPathRooted($BackupRoot)) { $BackupRoot = Join-Path $projectRoot $BackupRoot }
$BackupRoot = [IO.Path]::GetFullPath($BackupRoot).TrimEnd('\','/')
if ($BackupRoot.Equals($storageRoot, [StringComparison]::OrdinalIgnoreCase) -or
    $BackupRoot.StartsWith($storageRoot + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Backup root must be outside the media storage tree.'
}
if ($PostgresBin) { $pgBin = (Resolve-Path -LiteralPath $PostgresBin).Path }
else {
    $pgBin = Join-Path $InstanceRoot 'postgres/pgsql/bin'
    if (-not (Test-Path -LiteralPath (Join-Path $pgBin 'pg_dump.exe'))) { $pgBin = Join-Path $projectRoot '.runtime/postgres/pgsql/bin' }
}
if (-not (Test-Path -LiteralPath (Join-Path $pgBin 'pg_dump.exe'))) { throw 'PostgreSQL pg_dump.exe is required; pass -PostgresBin.' }
$folder = Join-Path $BackupRoot ("gallery-{0}-{1}" -f (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid().ToString('N').Substring(0, 8))
New-Item -ItemType Directory -Path $folder -Force | Out-Null
$dump = Join-Path $folder 'database.dump'
$archive = Join-Path $folder 'storage.tar.gz'
$env:PGPASSWORD = [Uri]::UnescapeDataString($parts[1])
try {
    & (Join-Path $pgBin 'pg_dump.exe') -h $url.Host -p $databasePort -U ([Uri]::UnescapeDataString($parts[0])) -d $databaseName -F c -f $dump
    if ($LASTEXITCODE) { throw 'pg_dump failed; backup is incomplete.' }
} finally { Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue }
& tar.exe -C $storageRoot -czf $archive .
if ($LASTEXITCODE) { throw 'Media archive failed; backup is incomplete.' }
 $configName = if ($legacy) { 'legacy-config.yaml' } else { 'gallery.yaml' }
Copy-Item -LiteralPath $configFile -Destination (Join-Path $folder $configName)
if (Test-Path -LiteralPath (Join-Path $InstanceRoot 'config/db-password')) {
    Copy-Item -LiteralPath (Join-Path $InstanceRoot 'config/db-password') -Destination (Join-Path $folder 'db-password')
}
$files = @('database.dump', 'storage.tar.gz', $configName)
if (Test-Path -LiteralPath (Join-Path $folder 'db-password')) { $files += 'db-password' }
$manifest = [ordered]@{ createdAt = (Get-Date).ToUniversalTime().ToString('o');
                        databaseName = $databaseName; mediaRoot = $storageRoot; files = @{} }
foreach ($name in $files) {
    $path = Join-Path $folder $name
    $manifest.files[$name] = @{ bytes = (Get-Item -LiteralPath $path).Length;
                                sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() }
}
$manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $folder 'manifest.json') -Encoding utf8
Write-Output "Backup ready: $folder"
