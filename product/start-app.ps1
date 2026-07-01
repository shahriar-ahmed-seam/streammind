Push-Location "$PSScriptRoot"
Write-Host "Building slim images (no cache)..."
docker compose build --no-cache mlflow recommendation-service event-service
Write-Host "Starting services..."
docker compose up mlflow recommendation-service event-service -d
$exitCode = $LASTEXITCODE
Write-Host "Exit code: $exitCode"
Pop-Location
