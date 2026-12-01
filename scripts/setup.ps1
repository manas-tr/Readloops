param([switch]$DownloadModel, [switch]$Ipv4)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $projectRoot
function Assert-Success([string]$Action) {
    if ($LASTEXITCODE -ne 0) { throw "$Action failed. Resolve the error above, then run setup again." }
}
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Install Python 3.11 from python.org with the Windows launcher, then reopen VS Code.' }
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) { throw 'Install a supported Node.js LTS release from nodejs.org, then reopen VS Code.' }
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    py -3.11 -m venv .venv
    Assert-Success 'Creating the Python environment'
}
& $pythonPath -m pip install -r backend\requirements.lock.txt
Assert-Success 'Installing locked Python dependencies'
npm.cmd --prefix frontend ci
Assert-Success 'Installing locked frontend dependencies'
& $pythonPath -m pip check
Assert-Success 'Checking Python dependencies'
if ($DownloadModel) {
    $modelArgs = @('backend\download_model.py')
    if ($Ipv4) { $modelArgs += '--ipv4' }
    & $pythonPath @modelArgs
    Assert-Success 'Downloading the free local speech model'
}
Write-Host 'Setup complete. No account, paid API, hosting, or credit card is required.'
Write-Host 'Run .\scripts\check.ps1, then start-backend.ps1 and start-frontend.ps1 in separate terminals.'
