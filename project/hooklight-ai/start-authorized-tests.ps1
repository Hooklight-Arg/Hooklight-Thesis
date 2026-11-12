[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$PublicBaseUrl,
    [Parameter(Mandatory=$true)][string]$Confirmation,
    [switch]$WebhooksConfirmed
)
$ErrorActionPreference='Stop'
if ($Confirmation -cne 'PREPARAR PRUEBAS AUTORIZADAS SIN ENVIAR') { throw 'Confirmación de preparación incorrecta.' }
if (-not $WebhooksConfirmed) { throw 'Configurá y comprobá los callbacks Mailgun antes de preparar este perfil.' }
if ($PublicBaseUrl -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { throw 'Se requiere el origen HTTPS del gateway temporal previamente autorizado.' }
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$installedCampaign=Join-Path $repoRoot 'outputs/campaign-install-local-20261022/installation-result.json'
if (Test-Path -LiteralPath $installedCampaign) {
    & (Join-Path $PSScriptRoot 'use-installed-campaign-profile.ps1') -Profile Mailgun -PublicBaseUrl $PublicBaseUrl -Confirmation $Confirmation -WebhooksConfirmed:$WebhooksConfirmed
    return
}
$compose=@('compose','-f',(Join-Path $repoRoot 'docker-compose.yml'),'-f',(Join-Path $repoRoot 'docker-compose.hooklight-ai.yml'))
# Only explicit invocation prepares this profile. Never opens a tunnel or sends.
# Recipient permission is persisted in the UI registry; no env allowlist is imported.
Push-Location $repoRoot
try {
    $registryCount=(& docker @compose exec -T hooklight-ai python -c "import os,psycopg; c=psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']); print(c.execute('SELECT count(*) FROM local_test_email_authorizations WHERE active').fetchone()[0])").Trim()
    if ($LASTEXITCODE -ne 0 -or [int]$registryCount -lt 1) { throw 'Primero autorizá al menos un correo desde Local → Pruebas autorizadas.' }
    $workflow=Join-Path $repoRoot 'project/workflows/import-disabled/Workflow 10 - Hooklight LOCAL Authorized B10 Real Execution.json'
    $credentialId=(& docker @compose exec -T hooklight-ai printenv HOOKLIGHT_N8N_MAILGUN_CREDENTIAL_ID).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $credentialId) { throw 'Falta el identificador de la credencial cifrada n8n.' }
    $adapter=Get-Content -LiteralPath $workflow -Raw | ConvertFrom-Json
    ($adapter.nodes | Where-Object name -eq 'Send Authorized B10 Payload Once').credentials.mailgunApi.id=$credentialId
    $header=(($adapter.nodes | Where-Object name -eq 'Release Exact Real Payload Once').parameters.headerParameters.parameters | Where-Object name -eq 'X-Hooklight-Mailgun-Credential-ID')
    $header.value=$credentialId
    $adapterPath=Join-Path ([IO.Path]::GetTempPath()) ('hooklight-authorized-b10-'+[guid]::NewGuid().ToString()+'.json')
    [IO.File]::WriteAllText($adapterPath,($adapter | ConvertTo-Json -Depth 100),[Text.UTF8Encoding]::new($false))
    & docker @compose cp $adapterPath 'n8n:/tmp/hooklight-authorized-b10.json'
    if ($LASTEXITCODE -ne 0) { throw 'No se copió el adaptador B10.' }
    & docker @compose exec -T n8n n8n import:workflow --input=/tmp/hooklight-authorized-b10.json
    if ($LASTEXITCODE -ne 0) { throw 'No se importó el adaptador B10.' }
    & docker @compose exec -T n8n n8n publish:workflow --id=hooklight-local-authorized-b10-v1
    if ($LASTEXITCODE -ne 0) { throw 'No se publicó el adaptador B10.' }
    $generation=Join-Path $repoRoot 'project/workflows/import-disabled/Workflow 11 - Hooklight LOCAL Authorized Revision Generation.json'
    & docker @compose cp $generation 'n8n:/tmp/hooklight-authorized-generation.json'
    if ($LASTEXITCODE -ne 0) { throw 'No se copió el adaptador de generación.' }
    & docker @compose exec -T n8n n8n import:workflow --input=/tmp/hooklight-authorized-generation.json
    if ($LASTEXITCODE -ne 0) { throw 'No se importó el adaptador de generación.' }
    & docker @compose exec -T n8n n8n publish:workflow --id=hooklight-local-generation-v1
    if ($LASTEXITCODE -ne 0) { throw 'No se publicó el adaptador de generación.' }
    $notification=Join-Path $repoRoot 'project/workflows/import-disabled/Workflow 12 - Hooklight Administrative Intake Notification.json'
    $notificationAdapter=Get-Content -LiteralPath $notification -Raw | ConvertFrom-Json
    ($notificationAdapter.nodes | Where-Object name -eq 'Send Administrative Notification Once').credentials.mailgunApi.id=$credentialId
    (($notificationAdapter.nodes | Where-Object name -eq 'Release Administrative Notification Once').parameters.headerParameters.parameters | Where-Object name -eq 'X-Hooklight-Mailgun-Credential-ID').value=$credentialId
    $notificationAdapterPath=Join-Path ([IO.Path]::GetTempPath()) ('hooklight-admin-notification-'+[guid]::NewGuid().ToString()+'.json')
    [IO.File]::WriteAllText($notificationAdapterPath,($notificationAdapter | ConvertTo-Json -Depth 100),[Text.UTF8Encoding]::new($false))
    & docker @compose cp $notificationAdapterPath 'n8n:/tmp/hooklight-admin-notification.json'
    if ($LASTEXITCODE -ne 0) { throw 'No se copió el adaptador administrativo.' }
    & docker @compose exec -T n8n n8n import:workflow --input=/tmp/hooklight-admin-notification.json
    if ($LASTEXITCODE -ne 0) { throw 'No se importó el adaptador administrativo.' }
    & docker @compose exec -T n8n n8n publish:workflow --id=hooklight-admin-notification-v1
    if ($LASTEXITCODE -ne 0) { throw 'No se publicó el adaptador administrativo.' }
    & docker @compose restart n8n
    if ($LASTEXITCODE -ne 0) { throw 'n8n no reinició.' }
    $profileChanged=$true
    $env:HOOKLIGHT_MODE='local_live_test'
    $env:HOOKLIGHT_EMAIL_TRANSPORT='mailgun'
    $env:HOOKLIGHT_PUBLIC_BASE_URL=$PublicBaseUrl
    $env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED='true'
    $env:HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED='true'
    $env:HOOKLIGHT_BRAND_REFERENCES_ENABLED='true'
    $env:HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='true'
    $env:HOOKLIGHT_LIVE_TEST_CAMPAIGN_ID=''
    $env:HOOKLIGHT_LIVE_TEST_ALLOWLIST=''
    $env:HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED='false'
    $env:HOOKLIGHT_TECHNICAL_TOKEN_ENABLED='false'
    & docker @compose up -d --no-deps --force-recreate hooklight-ai
    if ($LASTEXITCODE -ne 0) { throw 'No se preparó el perfil LOCAL real.' }
    $ready=$null
    for ($attempt=0;$attempt -lt 30;$attempt++) {
        try { $ready=Invoke-RestMethod 'http://127.0.0.1:8010/health/ready' -TimeoutSec 3 } catch { $ready=$null }
        if ($ready.status -eq 'ready' -and $ready.mode -eq 'local_live_test') { break }
        Start-Sleep -Milliseconds 500
    }
    if ($ready.status -ne 'ready' -or $ready.mode -ne 'local_live_test') { throw 'El perfil no está listo: revisá health/ready. No se envió correo.' }
    Write-Host 'Perfil de pruebas autorizadas preparado. NO se envió correo.'
    Write-Host 'Continuá en Solicitudes → Organización → nueva Campaña → Correos → Programación.'
    Write-Host 'Revisá y aprobá la versión generada con este origen HTTPS; B08–B10 siguen siendo obligatorios.'
} catch {
    if ($profileChanged) {
        $env:HOOKLIGHT_MODE='local_safe'
        $env:HOOKLIGHT_EMAIL_TRANSPORT='mailpit'
        $env:HOOKLIGHT_PUBLIC_BASE_URL=''
        $env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED='false'
        $env:HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED='false'
        $env:HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='false'
        & docker @compose up -d --no-deps --force-recreate hooklight-ai
    }
    throw
} finally {
    if ($adapterPath -and (Test-Path -LiteralPath $adapterPath)) { Remove-Item -LiteralPath $adapterPath }
    if ($notificationAdapterPath -and (Test-Path -LiteralPath $notificationAdapterPath)) { Remove-Item -LiteralPath $notificationAdapterPath }
    Pop-Location
}
