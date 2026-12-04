[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Mailpit','Mailgun')][string]$Profile,
    [string]$PublicBaseUrl,
    [string]$Confirmation,
    [switch]$WebhooksConfirmed,
    [switch]$ValidateOnly
)
$ErrorActionPreference='Stop'
$repoRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$installRoot=Join-Path $repoRoot 'datos-locales/perfil-campanas'
$activePath=Join-Path $installRoot 'compose.active.private.json'
$profilePath=Join-Path $installRoot ('compose.'+$Profile.ToLowerInvariant()+'.private.json')
if (-not (Test-Path -LiteralPath (Join-Path $installRoot 'installation-result.json'))) {
    throw 'No se encuentra la instalación LOCAL aprobada de campañas.'
}
$config=Get-Content -Raw -Encoding UTF8 -LiteralPath $profilePath | ConvertFrom-Json
$settings=$config.services.'hooklight-ai'.environment
if ($settings.HOOKLIGHT_ENVIRONMENT -ne 'local' -or $settings.HOOKLIGHT_AUTO_CAMPAIGN_DRAFTS_ENABLED -ne 'true') {
    throw 'El perfil no corresponde a la instalación LOCAL aprobada.'
}
$compose=@('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'despliegue/compose.local.yml'),'-f',(Join-Path $repoRoot 'despliegue/compose.aplicacion.yml'),'-f',$activePath)
if ($Profile -eq 'Mailgun') {
    if ($Confirmation -cne 'PREPARAR PRUEBAS AUTORIZADAS SIN ENVIAR') { throw 'Confirmación de preparación incorrecta.' }
    if (-not $WebhooksConfirmed) { throw 'Primero comprobá los callbacks Mailgun del perfil autorizado.' }
    if ($PublicBaseUrl -notmatch '^https://[a-z0-9-]+\.trycloudflare\.com$') { throw 'Se requiere el origen HTTPS temporal autorizado.' }
    $settings.HOOKLIGHT_PUBLIC_BASE_URL=$PublicBaseUrl
    $settings.HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='true'
    $settings.HOOKLIGHT_LIVE_TEST_SEND_ENABLED='true'
    $settings.HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='true'
    $settings.HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED='true'
    $settings.HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED='false'
    $target='hooklight-authority-notification-v1';$opposite='hooklight-mailpit-authority-v1'
} else {
    $settings.HOOKLIGHT_PUBLIC_BASE_URL=''
    $settings.HOOKLIGHT_LIVE_TEST_SEND_ENABLED='false'
    $settings.HOOKLIGHT_LIVE_TEST_WEBHOOKS_READY='false'
    $settings.HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED='true'
    $settings.HOOKLIGHT_AUTHORITY_MAILGUN_ENABLED='false'
    $settings.HOOKLIGHT_AUTHORITY_MAILPIT_N8N_ENABLED='true'
    $target='hooklight-mailpit-authority-v1';$opposite='hooklight-authority-notification-v1'
}
if ($ValidateOnly) {
    Write-Host ('Perfil '+$Profile+' válido. Sin cambios ni envíos.')
    return
}
Push-Location $repoRoot
try {
    if ($Profile -eq 'Mailgun') {
        $count=(& docker @compose exec -T hooklight-ai python -c "import os,psycopg; c=psycopg.connect(os.environ['HOOKLIGHT_DATABASE_URL']); print(c.execute('SELECT count(*) FROM local_test_email_authorizations WHERE active').fetchone()[0])").Trim()
        if ($LASTEXITCODE -ne 0 -or [int]$count -lt 1) { throw 'Primero autorizá un destinatario desde Local → Pruebas autorizadas.' }
    }
    # Quiesce the notification worker before changing the shared webhook.
    & docker @compose stop hooklight-ai
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo detener la API antes del cambio de transporte.' }
    # Only the two mutually exclusive authority adapters change. B10 and WF11
    # retain their existing publication and explicit execution contracts.
    & docker @compose exec -T n8n n8n unpublish:workflow --id=$opposite
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo despublicar el adaptador del otro transporte.' }
    & docker @compose exec -T n8n n8n publish:workflow --id=$target
    if ($LASTEXITCODE -ne 0) { throw 'No se pudo publicar el adaptador elegido.' }
    # Persist only after workflow publication succeeds. Private values stay in
    # the ignored installation directory; never print the expanded config.
    [IO.File]::WriteAllText($activePath,($config | ConvertTo-Json -Depth 30),[Text.UTF8Encoding]::new($false))
    & docker @compose restart n8n
    if ($LASTEXITCODE -ne 0) { throw 'n8n no reinició.' }
    $orchestratorReady=$false
    for($attempt=0;$attempt -lt 30;$attempt++) {
        try {
            $response=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5678/healthz/readiness' -TimeoutSec 2
            if($response.StatusCode -eq 200){$orchestratorReady=$true;break}
        } catch {}
        Start-Sleep -Milliseconds 500
    }
    if(-not $orchestratorReady){throw 'n8n no alcanzó readiness; la API queda detenida para no consumir avisos.'}
    & docker @compose up -d --no-deps --no-build --force-recreate hooklight-ai
    if ($LASTEXITCODE -ne 0) { throw 'La API no pudo iniciar el perfil.' }
    $ready=$null
    for($attempt=0;$attempt -lt 30;$attempt++) {
        try { $ready=Invoke-RestMethod 'http://127.0.0.1:8010/health/ready' -TimeoutSec 3 } catch { $ready=$null }
        if($ready.status -eq 'ready' -and $ready.email_transport -eq $Profile.ToLowerInvariant()){break}
        Start-Sleep -Milliseconds 500
    }
    if($ready.status -ne 'ready' -or $ready.email_transport -ne $Profile.ToLowerInvariant()){throw 'El perfil no alcanzó ready. Revisá la API antes de continuar.'}
    Write-Host ('Candidato instalado: LOCAL '+$Profile+'. No se activó ni ejecutó ninguna campaña.')
} finally { Pop-Location }
