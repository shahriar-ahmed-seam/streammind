Push-Location "$PSScriptRoot"
Write-Host "Building frontend (Node 18)..."
docker compose build --no-cache frontend
if ($LASTEXITCODE -ne 0) { Write-Host "Build FAILED"; exit 1 }
Write-Host "Starting frontend..."
docker compose up frontend -d
Write-Host "Exit code: $LASTEXITCODE"
