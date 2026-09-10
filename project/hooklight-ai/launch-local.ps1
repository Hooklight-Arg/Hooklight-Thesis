[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [switch]$SkipAdministratorSetup
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeArguments = @(
    "compose", "-f", (Join-Path $repoRoot "docker-compose.yml"),
    "-f", (Join-Path $repoRoot "docker-compose.hooklight-ai.yml")
)
$homeUrl = "http://127.0.0.1:8010/local/"
$landingUrl = "http://127.0.0.1:8765/index.html"

function Test-DockerReady {
    $previousErrorAction = $ErrorActionPreference
    try {
        $ErrorActionPreference = "SilentlyContinue"
        & docker info *> $null
        $dockerExitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorAction
    }
    return $dockerExitCode -eq 0
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker Desktop no está instalado o docker.exe no está disponible."
}

if (-not (Test-DockerReady)) {
    $dockerDesktopCandidates = @(
        (Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"),
        (Join-Path $env:LOCALAPPDATA "Docker\Docker Desktop.exe")
    )
    $dockerDesktop = $dockerDesktopCandidates | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $dockerDesktop) {
        throw "Docker Desktop no está iniciado y no se encontró su ejecutable."
    }

    Write-Host "Iniciando Docker Desktop..."
    Start-Process -FilePath $dockerDesktop
    $dockerDeadline = (Get-Date).AddMinutes(2)
    do {
        Start-Sleep -Seconds 2
        $dockerReady = Test-DockerReady
    } while (-not $dockerReady -and (Get-Date) -lt $dockerDeadline)
    if (-not $dockerReady) {
        throw "Docker Desktop no quedó listo dentro de los 2 minutos esperados."
    }
}

Push-Location $repoRoot
try {
    & docker @composeArguments up -d postgres mailpit pgadmin grafana n8n
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron iniciar los servicios LOCAL de Hooklight."
    }
} finally {
    Pop-Location
}

$landingReady = $false
try {
    $landingResponse = Invoke-WebRequest -UseBasicParsing -Uri $landingUrl -TimeoutSec 3
    $landingReady = $landingResponse.StatusCode -eq 200 -and $landingResponse.Content -match "Hooklight"
} catch {
    $landingReady = $false
}

if (-not $landingReady) {
    Push-Location $repoRoot
    try {
        & docker @composeArguments up -d hooklight-web
        if ($LASTEXITCODE -ne 0) {
            throw "No se pudo iniciar el sitio público LOCAL en el puerto 8765."
        }
    } finally {
        Pop-Location
    }

    $landingDeadline = (Get-Date).AddSeconds(20)
    do {
        try {
            $landingResponse = Invoke-WebRequest -UseBasicParsing -Uri $landingUrl -TimeoutSec 3
            $landingReady = $landingResponse.StatusCode -eq 200
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while (-not $landingReady -and (Get-Date) -lt $landingDeadline)
    if (-not $landingReady) {
        throw "El sitio público LOCAL no respondió en el puerto 8765."
    }
}

$apiReady = $false
try {
    $health = Invoke-RestMethod -Uri "http://127.0.0.1:8010/health/ready" -TimeoutSec 3
    $apiReady = $health.status -eq "ready"
} catch {
    $apiReady = $false
}

if ($apiReady) {
    Write-Host "Hooklight Simulator LOCAL ya estaba iniciado."
} else {
    & (Join-Path $PSScriptRoot "start-local.ps1")
}

Push-Location $repoRoot
try {
    & docker @composeArguments exec -T hooklight-ai python -m app.local_admin_bootstrap --status
    $adminStatus = $LASTEXITCODE
} finally {
    Pop-Location
}

if ($adminStatus -eq 3) {
    if ($SkipAdministratorSetup) {
        Write-Host "Primera ejecución detectada: todavía falta crear el administrador LOCAL."
    } else {
        Write-Host ""
        Write-Host "Primera ejecución: vamos a crear la organización Hooklight y su administrador."
        & (Join-Path $PSScriptRoot "bootstrap-local-admin.ps1")
    }
} elseif ($adminStatus -ne 0) {
    throw "No se pudo comprobar el administrador LOCAL."
}

if (-not $SkipAdministratorSetup -and -not $NoBrowser) {
    Start-Process $homeUrl
}

Write-Host ""
Write-Host "Centro de inicio Hooklight LOCAL listo: $homeUrl"
