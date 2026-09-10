[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$baseCompose = Join-Path $repoRoot "docker-compose.yml"
$apiCompose = Join-Path $repoRoot "docker-compose.hooklight-ai.yml"
$schemaDirectory = Join-Path $repoRoot "project\sql\schema"
$secretDirectory = Join-Path $repoRoot "secrets"
$signingSecret = Join-Path $secretDirectory "hooklight_auth_signing_secret"
$composeArguments = @("compose", "-f", $baseCompose, "-f", $apiCompose)

if (-not (Test-Path -LiteralPath $signingSecret)) {
    New-Item -ItemType Directory -Force -Path $secretDirectory | Out-Null
    $bytes = New-Object byte[] 48
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $generator.GetBytes($bytes) } finally { $generator.Dispose() }
    $value = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
    [IO.File]::WriteAllText($signingSecret, $value + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    Write-Host "Clave de firma LOCAL creada en una ruta ignorada por Git."
}

Push-Location $repoRoot
try {
    & docker @composeArguments up -d postgres mailpit pgadmin grafana n8n
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron iniciar los servicios LOCAL de Hooklight." }

    $databaseUser = (& docker @composeArguments exec -T postgres printenv POSTGRES_USER).Trim()
    if (-not $databaseUser) { throw "El contenedor PostgreSQL no expone POSTGRES_USER." }
    $databaseExists = (& docker @composeArguments exec -T postgres psql -U $databaseUser -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'hooklight_app'").Trim()
    if ($databaseExists -ne "1") {
        & docker @composeArguments exec -T postgres createdb -U $databaseUser hooklight_app
        if ($LASTEXITCODE -ne 0) { throw "No se pudo crear hooklight_app." }
    }

    Get-ChildItem -LiteralPath $schemaDirectory -Filter "*.sql" -File |
        Sort-Object Name |
        ForEach-Object {
            Get-Content -Raw -LiteralPath $_.FullName |
                & docker @composeArguments exec -T postgres psql -v ON_ERROR_STOP=1 -U $databaseUser -d hooklight_app --quiet
            if ($LASTEXITCODE -ne 0) { throw "Falló la migración $($_.Name)." }
        }

    $managedContainer = (& docker @composeArguments ps --status running -q hooklight-ai).Trim()
    $listener = Get-NetTCPConnection -LocalPort 8010 -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($listener -and -not $managedContainer) {
        $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
        $isStandaloneHooklight = $process.Name -eq "python.exe" -and
            $process.CommandLine -match "uvicorn\s+app\.main:app" -and
            $process.CommandLine -match "--port\s+8010"
        if (-not $isStandaloneHooklight) {
            throw "El puerto 8010 está ocupado por otro proceso (PID $($listener.OwningProcess))."
        }
        try {
            $health = Invoke-RestMethod -Uri "http://127.0.0.1:8010/health" -TimeoutSec 3
        } catch {
            throw "El puerto 8010 pertenece a un uvicorn que no responde como Hooklight (PID $($listener.OwningProcess))."
        }
        if ($health.service -ne "hooklight-ia") {
            throw "El puerto 8010 no pertenece al servicio Hooklight esperado (PID $($listener.OwningProcess))."
        }
        try {
            $standaloneProcess = [Diagnostics.Process]::GetProcessById($listener.OwningProcess)
            $standaloneProcess.Kill()
            [void]$standaloneProcess.WaitForExit(10000)
        } catch [ArgumentException] {
            # El proceso terminó entre la inspección del puerto y esta llamada.
        }
        Write-Host "Instancia standalone anterior de Hooklight detenida; Compose tomará el puerto 8010."
    }

    & docker @composeArguments up -d --build hooklight-ai
    if ($LASTEXITCODE -ne 0) { throw "No se pudo iniciar Hooklight IA." }

    $deadline = (Get-Date).AddSeconds(45)
    do {
        try {
            $ready = Invoke-RestMethod -Uri "http://127.0.0.1:8010/health/ready" -TimeoutSec 3
            if ($ready.status -eq "ready") { break }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while ((Get-Date) -lt $deadline)
    if (-not $ready -or $ready.status -ne "ready") {
        throw "La API inició, pero no alcanzó el estado ready. Revisá: docker compose -f docker-compose.yml -f docker-compose.hooklight-ai.yml logs hooklight-ai"
    }

    Write-Host "Hooklight LOCAL listo: http://127.0.0.1:8010/local/"
} finally {
    Pop-Location
}
