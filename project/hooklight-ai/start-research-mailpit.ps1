[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$taskRepoRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskCompose=@('compose','-f',(Join-Path $taskRepoRoot 'docker-compose.yml'),'-f',(Join-Path $taskRepoRoot 'docker-compose.hooklight-ai.yml'),'-f',(Join-Path $PSScriptRoot 'docker-compose.fictitious.yml'))
Push-Location $taskRepoRoot
try {
    # Explicit manual invocation prepares LOCAL Mailpit; no business commands are executed.
    & docker @taskCompose build hooklight-ai
    if($LASTEXITCODE -ne 0){throw 'No se pudo construir la API LOCAL.'}
    & docker @taskCompose up -d --no-deps hooklight-ai
    if($LASTEXITCODE -ne 0){throw 'No se pudo preparar el perfil LOCAL Mailpit.'}
    Write-Host 'Perfil LOCAL Mailpit preparado. Worker y envíos reales deshabilitados.'
    Write-Host 'Abrí http://127.0.0.1:8010/operator/ y seguí docs/ACEPTACION_INVESTIGACION_PHISHING.md.'
} finally { Pop-Location }
