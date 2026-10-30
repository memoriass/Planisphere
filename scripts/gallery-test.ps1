param([string[]]$Tests = @('../tests/test_flow.py', '../tests/test_product.py', '../tests/test_upgrade.py'), [string]$InstanceRoot = '')
$ErrorActionPreference = 'Stop'
$previousPythonPath = $env:PYTHONPATH
$previousInstanceRoot = $env:GALLERY_INSTANCE_ROOT
$previousUvEnvironment = $env:UV_PROJECT_ENVIRONMENT
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $InstanceRoot) { $InstanceRoot = Join-Path $projectRoot '.runtime' }
elseif (-not [IO.Path]::IsPathRooted($InstanceRoot)) { $InstanceRoot = Join-Path $projectRoot $InstanceRoot }
$InstanceRoot = [IO.Path]::GetFullPath($InstanceRoot)
$env:UV_PROJECT_ENVIRONMENT = Join-Path $projectRoot '.runtime/test-venv'
$python = Join-Path $env:UV_PROJECT_ENVIRONMENT 'Scripts/python.exe'
if (Test-Path -LiteralPath (Join-Path $InstanceRoot 'config/gallery.yaml')) { $env:GALLERY_INSTANCE_ROOT = $InstanceRoot }
try {
    Push-Location $projectRoot
    try {
        & uv sync --locked --group test
        if ($LASTEXITCODE) { throw 'Locked test dependency installation failed' }
    } finally { Pop-Location }
    Push-Location (Join-Path $projectRoot 'server')
    try {
    $env:PYTHONPATH = "$projectRoot;$projectRoot/server"
    # Derive the dedicated test URL in process; never echo the local password.
    @'
import os, sys
import sqlalchemy as sa
import config.runtime
from szurubooru import config
url = sa.engine.make_url(config.config['database']).set(database='gallery_test')
os.environ['GALLERY_TEST_DATABASE'] = url.render_as_string(hide_password=False)
import pytest
raise SystemExit(pytest.main(['-q', *sys.argv[1:]]))
'@ | & $python - @Tests
        if ($LASTEXITCODE) { throw 'Gallery tests failed' }
    } finally { Pop-Location }
} finally {
    if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $previousPythonPath }
    if ($null -eq $previousInstanceRoot) { Remove-Item Env:GALLERY_INSTANCE_ROOT -ErrorAction SilentlyContinue }
    else { $env:GALLERY_INSTANCE_ROOT = $previousInstanceRoot }
    if ($null -eq $previousUvEnvironment) { Remove-Item Env:UV_PROJECT_ENVIRONMENT -ErrorAction SilentlyContinue }
    else { $env:UV_PROJECT_ENVIRONMENT = $previousUvEnvironment }
}
