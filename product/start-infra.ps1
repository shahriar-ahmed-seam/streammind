Push-Location "$PSScriptRoot"
Write-Host "Starting StreamMind Ultra services from: $PSScriptRoot"
docker compose up postgres redis zookeeper kafka kafka-ui prometheus grafana -d
$exitCode = $LASTEXITCODE
Write-Host "docker compose exit code: $exitCode"
Pop-Location
