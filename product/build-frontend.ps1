Push-Location "$PSScriptRoot"
Write-Host "Building frontend (no cache)..."
docker compose build --no-cache frontend
$exitCode = $LASTEXITCODE
Write-Host "Exit code: $exitCode"
