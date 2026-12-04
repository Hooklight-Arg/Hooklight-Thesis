[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$composeArguments = @(
    "compose", "--env-file", (Join-Path $repoRoot ".env"), "-f", (Join-Path $repoRoot "despliegue/compose.local.yml"),
    "-f", (Join-Path $repoRoot "despliegue/compose.aplicacion.yml")
)
$workflow = Join-Path $repoRoot "aplicacion\n8n\flujos\Workflow 9 - Hooklight LOCAL Safe and Live Orchestrator.json"
$containerWorkflow = "/tmp/hooklight-local-orchestrator.json"
$workflowId = "hooklight-local-orchestrator-v1"

if (-not (Test-Path -LiteralPath $workflow)) {
    throw "No se encontro el workflow LOCAL de Hooklight."
}

Push-Location $repoRoot
try {
    & docker @composeArguments cp $workflow "n8n:$containerWorkflow"
    if ($LASTEXITCODE -ne 0) { throw "No se pudo copiar el workflow al contenedor n8n." }

    & docker @composeArguments exec -T n8n n8n import:workflow --input=$containerWorkflow
    if ($LASTEXITCODE -ne 0) { throw "No se pudo importar el workflow LOCAL en n8n." }

    & docker @composeArguments exec -T n8n n8n publish:workflow --id=$workflowId
    if ($LASTEXITCODE -ne 0) { throw "No se pudo activar el workflow LOCAL en n8n." }

    & docker @composeArguments restart n8n
    if ($LASTEXITCODE -ne 0) { throw "No se pudo reiniciar n8n despues de sincronizar el workflow." }

    $deadline = (Get-Date).AddSeconds(120)
    do {
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:5678/healthz" -TimeoutSec 3
            if ($response.StatusCode -eq 200) { break }
        } catch {
            Start-Sleep -Milliseconds 500
        }
    } while ((Get-Date) -lt $deadline)
    if (-not $response -or $response.StatusCode -ne 200) {
        throw "n8n no volvio a responder despues de sincronizar el workflow."
    }
} finally {
    Pop-Location
}

Write-Host "Workflow LOCAL sincronizado. La agenda procesa exclusivamente campañas local_safe ya aprobadas y autorizadas."
