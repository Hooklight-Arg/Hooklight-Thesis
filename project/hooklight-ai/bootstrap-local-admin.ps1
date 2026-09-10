[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$Email,
    [switch]$ResetPassword
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeArguments = @(
    "compose", "-f", (Join-Path $repoRoot "docker-compose.yml"),
    "-f", (Join-Path $repoRoot "docker-compose.hooklight-ai.yml")
)
if (-not $Email) { $Email = Read-Host "Correo real del primer administrador" }
$commandArguments = @("exec", "hooklight-ai", "python", "-m", "app.local_admin_bootstrap", "--email", $Email)
if ($ResetPassword) { $commandArguments += "--reset-password" }

Push-Location $repoRoot
try {
    & docker @composeArguments @commandArguments
    if ($LASTEXITCODE -ne 0) { throw "No se pudo completar el bootstrap LOCAL." }
} finally {
    Pop-Location
}
