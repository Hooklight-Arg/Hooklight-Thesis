[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Email,
    [ValidateRange(60, 900)]
    [int]$Seconds = 300
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeArguments = @(
    "compose", "--env-file", (Join-Path $repoRoot ".env"), "-f", (Join-Path $repoRoot "despliegue/compose.local.yml"),
    "-f", (Join-Path $repoRoot "despliegue/compose.aplicacion.yml")
)

Push-Location $repoRoot
try {
    & docker @composeArguments exec -T hooklight-ai python -m app.local_technical_token --email $Email --seconds $Seconds
    if ($LASTEXITCODE -ne 0) { throw "No se pudo emitir el token técnico LOCAL." }
} finally {
    Pop-Location
}
