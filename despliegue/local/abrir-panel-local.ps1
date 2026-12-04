[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [switch]$SkipAdministratorSetup
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeArguments = @(
    "compose", "--env-file", (Join-Path $repoRoot ".env"), "-f", (Join-Path $repoRoot "despliegue/compose.local.yml"),
    "-f", (Join-Path $repoRoot "despliegue/compose.aplicacion.yml")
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
    Start-Process -FilePath $dockerDesktop -WindowStyle Hidden
    $dockerDeadline = (Get-Date).AddMinutes(2)
    do {
        Start-Sleep -Seconds 2
        $dockerReady = Test-DockerReady
    } while (-not $dockerReady -and (Get-Date) -lt $dockerDeadline)
    if (-not $dockerReady) {
        throw "Docker Desktop no quedó listo dentro de los 2 minutos esperados."
    }
}

# Reconcile code, migrations and workflow even when an older API answers ready.
& (Join-Path $PSScriptRoot "levantar-local.ps1")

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
        & (Join-Path $PSScriptRoot "crear-admin-local.ps1")
    }
} elseif ($adminStatus -ne 0) {
    throw "No se pudo comprobar el administrador LOCAL."
}

if (-not $SkipAdministratorSetup -and -not $NoBrowser) {
    Start-Process $homeUrl
}

Write-Host ""
Write-Host "Centro de inicio Hooklight LOCAL listo: $homeUrl"
