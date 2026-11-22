param(
    [Parameter(Mandatory = $true)][string]$RunId,
    [Parameter(Mandatory = $true)][string]$StartDate,
    [Parameter(Mandatory = $true)][string]$EndDate,
    [string]$Config = 'config/local_six_months.json',
    [switch]$Resume
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
    $shared = @('--config', $Config, '--run-id', $RunId)
    if ($Resume) { $shared += '--resume' }
    & $python main_fetch_period.py @shared --start-date $StartDate --end-date $EndDate
    if ($LASTEXITCODE -ne 0) { throw "Backfill failed (exit $LASTEXITCODE); use the same parameters with -Resume." }
    & $python main_transform.py @shared --input-manifest "${RunId}:ingestion"
    if ($LASTEXITCODE -ne 0) { throw "Transform failed (exit $LASTEXITCODE)." }
    & $python main_prediction.py @shared --input-manifest "${RunId}:dataset" --training-policy auto
    if ($LASTEXITCODE -ne 0) { throw "Prediction failed (exit $LASTEXITCODE)." }
    & $python main_evaluate.py --config $Config --forecast-run-id $RunId
    if ($LASTEXITCODE -ne 0) { throw "Evaluation failed (exit $LASTEXITCODE)." }
} finally {
    Pop-Location
}
