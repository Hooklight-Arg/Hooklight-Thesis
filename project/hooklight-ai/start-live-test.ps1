[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidatePattern('^live-[a-f0-9-]{36}$')][string]$CampaignId,
    [Parameter(Mandatory=$true)][ValidatePattern('^[^\s@]+@[^\s@]+\.[^\s@]+$')][string]$Recipient,
    [Parameter(Mandatory=$true)][string]$PublicBaseUrl,
    [Parameter(Mandatory=$true)][string]$Confirmation,
    [switch]$WebhooksConfirmed
)
$ErrorActionPreference='Stop'
throw 'Este preparador unitario es histórico. Para nuevas pruebas usá start-authorized-tests.ps1 y el padrón Local → Pruebas autorizadas; la ejecución exige B08–B10.'
if (-not $WebhooksConfirmed) { throw 'Primero configura y confirma los webhooks temporales en Mailgun; no se cambio el modo.' }
$recipientNormalized=$Recipient.Trim().ToLowerInvariant()
if ($Confirmation -cne "HABILITAR LIVE TEST $CampaignId") { throw 'Confirmacion de habilitacion incorrecta.' }
if ($PublicBaseUrl -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { throw 'Se requiere la URL del tunel temporal previamente autorizado.' }
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$compose=@('compose','-f',(Join-Path $repoRoot 'docker-compose.yml'),'-f',(Join-Path $repoRoot 'docker-compose.hooklight-ai.yml'))
# Never open a tunnel, activate a workflow, or invoke delivery here.
# Configure temporary provider callbacks before enabling this mode.
$env:HOOKLIGHT_MODE='local_live_test'
$env:HOOKLIGHT_EMAIL_TRANSPORT='mailgun'
$env:HOOKLIGHT_LIVE_TEST_ALLOWLIST=$recipientNormalized
$env:HOOKLIGHT_PUBLIC_BASE_URL=$PublicBaseUrl
$env:HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID=$CampaignId
$env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED='true'
$env:HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='true'
$env:HOOKLIGHT_TECHNICAL_TOKEN_ENABLED='false'
try {
    & docker @compose up -d --no-deps --force-recreate hooklight-ai
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el modo live.' }
    $ready=$null
    for ($i=0;$i -lt 30;$i++) {
        try { $ready=Invoke-RestMethod 'http://127.0.0.1:8010/health/ready' -TimeoutSec 2 } catch { $ready=$null }
        if ($ready.status -eq 'ready' -and $ready.mode -eq 'local_live_test') { break }
        Start-Sleep -Milliseconds 500
    }
    if ($ready.status -ne 'ready' -or $ready.mode -ne 'local_live_test') { throw 'Modo live no disponible.' }
    Write-Host 'Modo live habilitado para la campana seleccionada. NO se envio correo.'
    Write-Host 'Abri Operator > Live test > Revisar correo. Solo ENVIAR 1 CORREO REAL solicita el envio.'
} catch {
    $env:HOOKLIGHT_MODE='local_safe'
    $env:HOOKLIGHT_EMAIL_TRANSPORT='mailpit'
    $env:HOOKLIGHT_PUBLIC_BASE_URL=''
    $env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED='false'
    $env:HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='false'
    $env:HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID=''
    & docker @compose up -d --no-deps --force-recreate hooklight-ai
    throw 'La preparacion live fallo; se solicito retorno a local_safe. Verifica /health/ready.'
}
