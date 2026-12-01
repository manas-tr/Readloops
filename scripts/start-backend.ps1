param([switch]$Demo)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
if ($env:READLOOPS_PILOT_ID) { throw 'This terminal is configured for a pilot. Use a new terminal for personal practice or the demo.' }
if ($Demo) { $env:READLOOPS_DB = Join-Path $projectRoot 'data\demo.sqlite3' }
& '.\.venv\Scripts\python.exe' -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
exit $LASTEXITCODE
