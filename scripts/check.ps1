$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Run scripts\setup.ps1 first.' }
& $pythonPath -m pip check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $pythonPath -m unittest discover -s backend\tests -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm.cmd --prefix frontend test
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
npm.cmd --prefix frontend run build
exit $LASTEXITCODE
