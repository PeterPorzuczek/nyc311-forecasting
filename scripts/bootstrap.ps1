param([switch]$Test)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
$pythonBin = if ($env:PYTHON_BIN) { $env:PYTHON_BIN } else { 'python' }
& $pythonBin -c 'import sys; assert sys.version_info[:2] == (3,12), "Python 3.12 required"'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $pythonBin -m venv .venv
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& .\.venv\Scripts\python.exe -c 'import sys; assert sys.version_info[:2] == (3,12), "Existing venv has wrong Python version; recreate it"'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& .\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.lock
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($Test) {
    & .\.venv\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements-test.lock
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
& .\.venv\Scripts\python.exe -m pip check
exit $LASTEXITCODE
