<#
.SYNOPSIS
  Levanta Hooklight nativo (sin Docker) para las pruebas E2E: PostgreSQL portátil,
  Mailpit, API, sitio web y, si están disponibles, Grafana y n8n.
  Todo vive en datos-locales/qa-nativo (ignorado por git). Nunca toca LOCAL.
.PARAMETER Producto
  Raíz del Hooklight a probar (por defecto, este repositorio). Para la línea base se usa un clon limpio.
#>
[CmdletBinding()]
param(
  [string]$Producto = '',
  [string]$Herramientas = '',
  [switch]$SinGrafana,
  [switch]$SinN8n
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if (-not $Producto) { $Producto = $repo }
if (-not $Herramientas) { $Herramientas = Join-Path $repo 'datos-locales/qa-nativo' }
$Producto = (Resolve-Path $Producto).Path
$Herramientas = (Resolve-Path $Herramientas).Path
$estado = Join-Path $Herramientas 'estado'
$logs = Join-Path $estado 'logs'
$python = Join-Path $repo 'project/hooklight-ai/api/.venv/Scripts/python.exe'
$pgBin = Join-Path $Herramientas 'postgresql/bin'
$puertos = [ordered]@{ api = 8010; web = 8765; postgres = 25490; smtp = 11025; mailpit = 18025; grafana = 13000; n8n = 15678 }

& (Join-Path $PSScriptRoot 'detener-qa-nativo.ps1') -Herramientas $Herramientas -Silencioso
foreach ($p in $puertos.GetEnumerator()) {
  if (Get-NetTCPConnection -State Listen -LocalPort $p.Value -ErrorAction SilentlyContinue) {
    throw "El puerto $($p.Value) ($($p.Key)) está ocupado. Si es Hooklight LOCAL (Docker), apagalo antes: el QA nativo no lo toca."
  }
}
foreach ($requerido in @($python, (Join-Path $pgBin 'pg_ctl.exe'), (Join-Path $Herramientas 'mailpit/mailpit.exe'))) {
  if (-not (Test-Path $requerido)) { throw "Falta $requerido (ver e2e/README.md)." }
}

if (Test-Path $estado) { Remove-Item $estado -Recurse -Force }
New-Item -ItemType Directory -Force $logs, (Join-Path $estado 'secretos'), (Join-Path $estado 'cuentas') | Out-Null
$pids = [ordered]@{}

function Nuevo-Secreto([int]$bytes) {
  $b = New-Object byte[] $bytes; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  [Convert]::ToBase64String($b).TrimEnd('=').Replace('+','-').Replace('/','_')
}
function Iniciar([string]$nombre, [string]$exe, [string[]]$argumentos, [string]$dir) {
  $p = Start-Process -FilePath $exe -ArgumentList $argumentos -WorkingDirectory $dir -WindowStyle Hidden -PassThru `
       -RedirectStandardOutput (Join-Path $logs "$nombre.out.log") -RedirectStandardError (Join-Path $logs "$nombre.err.log")
  $pids[$nombre] = $p.Id
  $pids | ConvertTo-Json | Out-File (Join-Path $estado 'pids.json') -Encoding utf8
}
function Esperar-Url([string]$url, [string]$nombre, [int]$segundos = 90) {
  $limite = (Get-Date).AddSeconds($segundos)
  while ((Get-Date) -lt $limite) {
    try { $r = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 5; if ($r.StatusCode -lt 500) { return } } catch {}
    Start-Sleep -Milliseconds 700
  }
  throw "$nombre no respondió en $url. Revisá $logs."
}

# 1) PostgreSQL portátil exclusivo, base nueva en cada corrida
$pgData = Join-Path $estado 'pg-data'
& (Join-Path $pgBin 'initdb.exe') -D $pgData -U hooklight -A trust -E UTF8 --locale=C 2>&1 | Out-File (Join-Path $logs 'initdb.log')
# pg_ctl con Process.Start: postgres queda como hijo y tanto un pipe como Start-Process -Wait esperarían para siempre.
$pgctl = [Diagnostics.Process]::Start((Join-Path $pgBin 'pg_ctl.exe'), "-D `"$pgData`" -l `"$(Join-Path $logs 'postgres.log')`" -o `"-p $($puertos.postgres) -c listen_addresses=127.0.0.1`" -w start")
$pgctl.WaitForExit(); if ($pgctl.ExitCode -ne 0) { throw 'No arrancó PostgreSQL (ver postgres.log).' }
& (Join-Path $pgBin 'createdb.exe') -h 127.0.0.1 -p $puertos.postgres -U hooklight hooklight_e2e

# 2) Variables de la API (mismas que el compose LOCAL, con puertos y secretos de QA)
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONPATH = Join-Path $Producto 'project/hooklight-ai/api'
$env:WEASYPRINT_DLL_DIRECTORIES = Join-Path $Herramientas 'weasyprint/onedir/weasyprint/_internal'
$env:HOOKLIGHT_DATABASE_URL = "postgresql://hooklight@127.0.0.1:$($puertos.postgres)/hooklight_e2e"
$env:HOOKLIGHT_ENVIRONMENT = 'local'
$env:HOOKLIGHT_MODE = 'local_safe'
$env:HOOKLIGHT_STRICT_STARTUP = 'false'
$env:HOOKLIGHT_AI_PROVIDER = 'none'
$env:HOOKLIGHT_SEARCH_PROVIDER = 'none'
$env:HOOKLIGHT_BRAND_REFERENCES_ENABLED = 'false'
$env:HOOKLIGHT_EMAIL_TRANSPORT = 'mailpit'
$env:HOOKLIGHT_MAILPIT_HOST = '127.0.0.1'
$env:HOOKLIGHT_MAILPIT_PORT = "$($puertos.smtp)"
$env:HOOKLIGHT_LOCAL_LOGIN_ENABLED = 'true'
$env:HOOKLIGHT_TECHNICAL_TOKEN_ENABLED = 'false'
$env:HOOKLIGHT_ACCESS_TOKEN_SECONDS = '300'
$env:HOOKLIGHT_LOCAL_SESSION_SECONDS = '1200'
$env:HOOKLIGHT_OPERATOR_REDIRECT_URI = 'http://127.0.0.1:8010/operator/'
$env:HOOKLIGHT_OPERATOR_BASE_URL = 'http://127.0.0.1:8010/operator/'
$env:HOOKLIGHT_LOCAL_BASE_URL = 'http://127.0.0.1:8010'
$env:HOOKLIGHT_PUBLIC_WEB_BASE_URL = 'http://127.0.0.1:8765'
$env:HOOKLIGHT_WEB_ORIGINS = 'http://127.0.0.1:8765,http://localhost:8765'
# Cuentas de productos: registro por correo hacia Mailpit (el compose LOCAL no las pasa; producción sí).
$env:HOOKLIGHT_ACCOUNT_WEB_ORIGIN = 'http://127.0.0.1:8765'
$env:HOOKLIGHT_ACCOUNT_CALLBACK_ORIGIN = 'http://127.0.0.1:8010'
$env:HOOKLIGHT_ACCOUNT_MAIL_MODE = 'mailpit'
$env:HOOKLIGHT_N8N_WEBHOOK_BASE_URL = "http://127.0.0.1:$($puertos.n8n)/webhook"
$env:HOOKLIGHT_LOCAL_DELIVERY_WORKER_ENABLED = 'false'
$env:HOOKLIGHT_LIVE_TEST_SEND_ENABLED = 'false'
$env:HOOKLIGHT_ADMIN_NOTIFICATION_EMAIL_ENABLED = 'false'
$env:HOOKLIGHT_AUTHORITY_NOTIFICATIONS_ENABLED = 'true'
$env:HOOKLIGHT_AUTH_SIGNING_SECRET = Nuevo-Secreto 48
$env:HOOKLIGHT_LOCAL_TRANSPORT_TOKEN = Nuevo-Secreto 32
$env:HOOKLIGHT_VERIFY_HASH_SECRET = Nuevo-Secreto 32
$env:HOOKLIGHT_MAINTENANCE_TOKEN = Nuevo-Secreto 32
foreach ($k in 'GROQ_API_KEY','OPENAI_API_KEY','BRAVE_SEARCH_API_KEY','HOOKLIGHT_SIMULATION_WORKBOOK_PATH') { Remove-Item "env:$k" -ErrorAction SilentlyContinue }
$secretos = [ordered]@{ local_transport_token = $env:HOOKLIGHT_LOCAL_TRANSPORT_TOKEN; maintenance_token = $env:HOOKLIGHT_MAINTENANCE_TOKEN }
$secretos | ConvertTo-Json | Out-File (Join-Path $estado 'secretos/tokens.json') -Encoding utf8

# 3) Base: roles + migraciones del producto + cuentas demo (contraseñas solo en estado/cuentas)
& $python (Join-Path $PSScriptRoot 'preparar_base.py') --producto $Producto --cuentas (Join-Path $estado 'cuentas') 2>&1 |
  Tee-Object (Join-Path $logs 'preparar-base.log') | Out-Host
if ($LASTEXITCODE -ne 0) { throw 'Falló la preparación de la base (ver preparar-base.log).' }

# 4) Mailpit, API y sitio web
Iniciar 'mailpit' (Join-Path $Herramientas 'mailpit/mailpit.exe') @('--smtp',"127.0.0.1:$($puertos.smtp)",'--listen',"127.0.0.1:$($puertos.mailpit)",'--database',(Join-Path $estado 'mailpit.db'),'--max','5000','--smtp-auth-allow-insecure') $estado
Iniciar 'api' $python @((Join-Path $PSScriptRoot 'servir_api.py')) (Join-Path $Producto 'project/hooklight-ai/api')
# Sitio con el mismo servidor que la imagen web de producción (Dockerfile.web): cabeceras de seguridad y /planes.
Iniciar 'web' $python @((Join-Path $Producto 'project/hooklight-ai/scripts/serve_public_web.py'),'--directory',(Join-Path $Producto 'project/web'),'--port','8765','--bind','127.0.0.1') $estado
Esperar-Url "http://127.0.0.1:$($puertos.mailpit)/api/v1/info" 'Mailpit'
Esperar-Url 'http://127.0.0.1:8010/health/ready' 'API'
Esperar-Url 'http://127.0.0.1:8765/' 'Sitio web'

# 5) Opcionales
$grafanaHome = Join-Path $Herramientas 'grafana'
if (-not $SinGrafana -and (Test-Path (Join-Path $grafanaHome 'bin/grafana.exe'))) {
  & $python (Join-Path $PSScriptRoot 'preparar_grafana.py') --producto $Producto --estado $estado | Out-Host
  Iniciar 'grafana' (Join-Path $grafanaHome 'bin/grafana.exe') @('server','--homepath',$grafanaHome,'--config',(Join-Path $estado 'grafana/grafana.ini')) $grafanaHome
  Esperar-Url "http://127.0.0.1:$($puertos.grafana)/api/health" 'Grafana' 120
}
$n8nCli = Join-Path $Herramientas 'n8n/node_modules/n8n/bin/n8n'
if (-not $SinN8n -and (Test-Path $n8nCli)) {
  $env:N8N_USER_FOLDER = Join-Path $estado 'n8n'; $env:N8N_PORT = "$($puertos.n8n)"; $env:N8N_LISTEN_ADDRESS = '127.0.0.1'
  $env:N8N_DIAGNOSTICS_ENABLED = 'false'; $env:N8N_VERSION_NOTIFICATIONS_ENABLED = 'false'; $env:N8N_PERSONALIZATION_ENABLED = 'false'
  $env:N8N_ENCRYPTION_KEY = Nuevo-Secreto 24; $env:DB_TYPE = 'sqlite'
  Iniciar 'n8n' 'node' @($n8nCli,'start') $estado
  Esperar-Url "http://127.0.0.1:$($puertos.n8n)/healthz" 'n8n' 180
}

$commit = (git -C $Producto rev-parse --short HEAD)
[ordered]@{ producto = $Producto; commit = $commit; iniciado = (Get-Date).ToString('s'); puertos = $puertos; pids = $pids;
  cuentas = (Join-Path $estado 'cuentas/.hooklight-demo-estado.json'); secretos = (Join-Path $estado 'secretos/tokens.json') } |
  ConvertTo-Json -Depth 4 | Out-File (Join-Path $estado 'entorno.json') -Encoding utf8
Write-Host "QA nativo listo sobre $commit. Panel: http://127.0.0.1:8010/operator/ · Sitio: http://127.0.0.1:8765/ · Mailpit: http://127.0.0.1:$($puertos.mailpit)/"
