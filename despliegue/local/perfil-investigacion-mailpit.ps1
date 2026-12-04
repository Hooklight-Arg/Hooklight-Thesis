[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$taskRepoRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$taskCompose=@('compose','--env-file',(Join-Path $taskRepoRoot '.env'),'-f',(Join-Path $taskRepoRoot 'despliegue/compose.local.yml'),'-f',(Join-Path $taskRepoRoot 'despliegue/compose.aplicacion.yml'),'-f',(Join-Path $PSScriptRoot 'compose.ficticio.yml'))
Push-Location $taskRepoRoot
try {
    # Explicit manual invocation prepares LOCAL Mailpit; no business commands are executed.
    & docker @taskCompose build hooklight-ai
    if($LASTEXITCODE -ne 0){throw 'No se pudo construir la API LOCAL.'}
    & docker @taskCompose up -d --no-deps hooklight-ai
    if($LASTEXITCODE -ne 0){throw 'No se pudo preparar el perfil LOCAL Mailpit.'}
    Write-Host 'Perfil LOCAL Mailpit preparado. Worker y envíos reales deshabilitados.'
    Write-Host 'Abrí http://127.0.0.1:8010/operator/ y seguí docs/investigacion/aceptacion-investigacion.md.'
} finally { Pop-Location }
