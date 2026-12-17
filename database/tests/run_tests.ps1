# Applies migrations + SAMPLE seed + SQL tests against local Docker Postgres.
# Requires Docker. Does not deploy to Supabase.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$envFile = Join-Path $root ".env"
$example = Join-Path $root ".env.example"
if (-not (Test-Path $envFile)) {
    Copy-Item $example $envFile
    Write-Host "Created database/.env from .env.example (local test password only)."
}

docker compose up -d --wait
if ($LASTEXITCODE -ne 0) {
    throw "docker compose up failed"
}

$user = "zbrain"
$db = "zbrain"
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*POSTGRES_USER=(.+)$') { $user = $Matches[1].Trim() }
        if ($_ -match '^\s*POSTGRES_DB=(.+)$') { $db = $Matches[1].Trim() }
    }
}

function Invoke-SqlFile([string]$path) {
    Write-Host "---- $($path.Substring($root.Length)) ----"
    Get-Content -Raw -Path $path | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U $user -d $db
    if ($LASTEXITCODE -ne 0) {
        throw "SQL failed: $path"
    }
}

Write-Host "Resetting public + auth schemas for a clean test run..."
@"
DROP SCHEMA IF EXISTS public CASCADE;
DROP SCHEMA IF EXISTS zbrain_test CASCADE;
DROP SCHEMA IF EXISTS auth CASCADE;
CREATE SCHEMA public;
GRANT ALL ON SCHEMA public TO $user;
GRANT ALL ON SCHEMA public TO public;
"@ | docker compose exec -T db psql -v ON_ERROR_STOP=1 -U $user -d $db

Get-ChildItem (Join-Path $root "migrations\*.sql") | Sort-Object Name | ForEach-Object {
    Invoke-SqlFile $_.FullName
}

Get-ChildItem (Join-Path $root "seeds\*.sql") | Sort-Object Name | ForEach-Object {
    Invoke-SqlFile $_.FullName
}

Get-ChildItem (Join-Path $root "tests\*.sql") | Sort-Object Name | ForEach-Object {
    Invoke-SqlFile $_.FullName
}

$schemaOut = Join-Path $root "schema\current.sql"
docker compose exec -T db pg_dump -U $user -d $db --schema-only --no-owner --no-privileges --schema=public |
    Set-Content -Path $schemaOut -Encoding utf8
Write-Host "Wrote schema/current.sql from the tested database."
Write-Host "All SQL files executed. See notices above for PASS/FAIL."
