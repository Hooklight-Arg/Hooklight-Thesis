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
    "compose", "-f", (Join-Path $repoRoot "docker-compose.yml"),
    "-f", (Join-Path $repoRoot "docker-compose.hooklight-ai.yml")
)

Push-Location $repoRoot
try {
    & docker @composeArguments exec -T hooklight-ai python -m app.local_technical_token --email $Email --seconds $Seconds
    if ($LASTEXITCODE -ne 0) { throw "No se pudo emitir el token técnico LOCAL." }
} finally {
    Pop-Location
}
