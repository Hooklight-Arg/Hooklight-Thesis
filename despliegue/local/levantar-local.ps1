[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$installedCampaign = Join-Path $repoRoot 'datos-locales/perfil-campanas/installation-result.json'
if (Test-Path -LiteralPath $installedCampaign) {
    # Instalación aprobada: prende lo instalado tal como está. No reconstruye
    # imágenes ni recrea contenedores; la imagen sale de HOOKLIGHT_APP_IMAGE.
    $installedArguments = @("compose", "--env-file", (Join-Path $repoRoot ".env"),
        "-f", (Join-Path $repoRoot "despliegue/compose.local.yml"), "-f", (Join-Path $repoRoot "despliegue/compose.aplicacion.yml"),
        "-f", (Join-Path $repoRoot "datos-locales/perfil-campanas/compose.active.private.json"))
    Push-Location $repoRoot
    try {
        & docker @installedArguments up -d --no-build --no-recreate postgres mailpit pgadmin grafana n8n hooklight-web hooklight-ai
        if ($LASTEXITCODE -ne 0) { throw "No se pudo prender la instalación LOCAL de Hooklight." }
    } finally {
        Pop-Location
    }
    $ready = $null
    $deadline = (Get-Date).AddSeconds(60)
    do {
        try { $ready = Invoke-RestMethod -Uri "http://127.0.0.1:8010/health/ready" -TimeoutSec 3 } catch { $ready = $null; Start-Sleep -Milliseconds 500 }
    } while ((-not $ready -or $ready.status -ne "ready") -and (Get-Date) -lt $deadline)
    if ($ready -and $ready.status -eq "ready" -and $ready.email_transport -eq "mailpit") {
        Write-Host "Hooklight LOCAL listo con la versión instalada: http://127.0.0.1:8010/local/"
        return
    }
    # Solo si la API quedó en otro transporte o no responde se vuelve al perfil seguro Mailpit.
    & (Join-Path $PSScriptRoot 'usar-perfil-campanas-local.ps1') -Profile Mailpit
    return
}
$baseCompose = Join-Path $repoRoot "despliegue/compose.local.yml"
$apiCompose = Join-Path $repoRoot "despliegue/compose.aplicacion.yml"
$schemaDirectory = Join-Path $repoRoot "aplicacion\sql\schema"
$secretDirectory = Join-Path $repoRoot "secrets"
$signingSecret = Join-Path $secretDirectory "hooklight_auth_signing_secret"
$composeArguments = @("compose", "--env-file", (Join-Path $repoRoot ".env"), "-f", $baseCompose, "-f", $apiCompose)

# local_safe is always the default and actively clears every live-test switch.
$env:HOOKLIGHT_MODE = "local_safe"
$env:HOOKLIGHT_EMAIL_TRANSPORT = "mailpit"
$env:HOOKLIGHT_AI_PROVIDER = "groq"
$env:HOOKLIGHT_TECHNICAL_TOKEN_ENABLED = "false"
$env:HOOKLIGHT_PUBLIC_BASE_URL = ""
$env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED = "false"
$env:HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY = "false"
$env:HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID = ""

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
    foreach ($volumeName in @('phishing-simulation_postgres_data','phishing-simulation_n8n_data')) {
        & docker volume inspect $volumeName *> $null
        if ($LASTEXITCODE -ne 0) {
            & docker volume create $volumeName | Out-Null
            if ($LASTEXITCODE -ne 0) { throw "No se pudo preparar el volumen $volumeName." }
        }
    }
    $previousErrorAction = $ErrorActionPreference
    try {
        $ErrorActionPreference = "SilentlyContinue"
        & docker @composeArguments --profile live-test stop cloudflare hooklight-tracking-gateway *> $null
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    & docker @composeArguments stop hooklight-ai
    & docker @composeArguments up -d --no-recreate postgres mailpit pgadmin grafana n8n hooklight-web
    if ($LASTEXITCODE -ne 0) { throw "No se pudieron iniciar los servicios LOCAL de Hooklight." }

    $databaseUser = (& docker @composeArguments exec -T postgres printenv POSTGRES_USER).Trim()
    if (-not $databaseUser) { throw "El contenedor PostgreSQL no expone POSTGRES_USER." }
    $databaseExists = (& docker @composeArguments exec -T postgres psql -U $databaseUser -d postgres -Atc "SELECT 1 FROM pg_database WHERE datname = 'hooklight_app'").Trim()
    if ($databaseExists -ne "1") {
        & docker @composeArguments exec -T postgres createdb -U $databaseUser hooklight_app
        if ($LASTEXITCODE -ne 0) { throw "No se pudo crear hooklight_app." }
    }

    & (Join-Path $PSScriptRoot 'migrar-local.ps1')

    & (Join-Path $PSScriptRoot "sincronizar-flujo-n8n-local.ps1")

    $managedContainer = [string](& docker @composeArguments ps --status running -q hooklight-ai)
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

    # Construye la API solo si su imagen todavía no existe (primera instalación);
    # nunca pisa una imagen ya instalada ni recrea el contenedor existente.
    $apiImage = ([string](& docker @composeArguments config --images hooklight-ai)).Trim()
    & docker image inspect $apiImage *> $null
    $buildOption = if ($LASTEXITCODE -eq 0) { "--no-build" } else { "--build" }
    & docker @composeArguments up -d --no-recreate $buildOption hooklight-ai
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
        throw "La API inició, pero no alcanzó el estado ready. Revisá: docker compose --env-file .env -f despliegue/compose.local.yml -f despliegue/compose.aplicacion.yml logs hooklight-ai"
    }

    Write-Host "Hooklight LOCAL listo: http://127.0.0.1:8010/local/"
} finally {
    Pop-Location
}
