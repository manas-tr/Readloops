$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
npm.cmd --prefix frontend run dev
exit $LASTEXITCODE
