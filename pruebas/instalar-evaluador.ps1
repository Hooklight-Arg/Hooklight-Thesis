param(
  [ValidateSet('instalar','pruebas','restauracion','detener')][string]$Accion='instalar',
  [ValidatePattern('^[a-z][a-z0-9-]{2,50}$')][string]$Cambio='evaluador-local',
  [ValidateRange(1025,65535)][int]$Puerto=19471,
  [ValidateRange(1025,65535)][int]$PuertoCorreo=19472,
  [ValidatePattern('^10\.249\.\d{1,3}\.0/24$')][string]$Subred='10.249.213.0/24'
)
$ErrorActionPreference='Stop'
$raiz=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $raiz
$env:COMPOSE_IGNORE_ORPHANS='true'
$salida=Join-Path $raiz ('outputs/'+$Cambio)
$contexto=Join-Path $raiz 'outputs/qa/contexto-pasada-1-e2e'
New-Item -ItemType Directory -Force $salida,$contexto | Out-Null
Copy-Item pruebas/entorno/Dockerfile $contexto
Copy-Item aplicacion/servidor/api/requirements*.txt $contexto
function DockerSeguro([string[]]$Argumentos) {
  $argumentosResueltos=@($Argumentos | ForEach-Object { $_.Replace('evaluador-local',$Cambio) })
  & docker @argumentosResueltos
  if ($LASTEXITCODE -ne 0) { throw "Docker falló ($LASTEXITCODE). Se conserva el entorno para diagnóstico." }
}
$base=@('compose','-p','hooklight-pruebas','-f',(Join-Path $salida 'compose.json'))
if ($Accion -eq 'instalar') {
  if (Test-Path (Join-Path $salida 'instalacion.json')) { throw 'Este kit ya está instalado. Se conservan sus datos; usá pruebas/restauracion/detener.' }
  $json=& docker compose -p hooklight-pruebas -f pruebas/entorno/compose.yml config --format json
  if ($LASTEXITCODE -ne 0) { throw 'Compose no pudo resolver el entorno aislado.' }
  # El Compose de origen solo contiene servicios de prueba y valores ficticios.
  $config=($json -join "`n").Replace('pasada-1-e2e','evaluador-local') | ConvertFrom-Json -AsHashtable
  if ($Puerto -eq $PuertoCorreo) { throw 'El sitio y Mailpit necesitan puertos distintos.' }
  $config.services['evaluador-local-base'].ports=@(@{target=8080;published=[string]$Puerto;host_ip='127.0.0.1';protocol='tcp'},@{target=18025;published=[string]$PuertoCorreo;host_ip='127.0.0.1';protocol='tcp'})
  $config.networks['evaluador-local'].ipam.config[0].subnet=$Subred
  $secretosNuevos=@{}
  foreach ($clave in @('HOOKLIGHT_AUTH_SIGNING_SECRET','HOOKLIGHT_VERIFY_HASH_SECRET','HOOKLIGHT_PRIVACY_HASH_SECRET','HOOKLIGHT_LOCAL_TRANSPORT_TOKEN','HOOKLIGHT_MAINTENANCE_TOKEN','HOOKLIGHT_QA_RUNNER_TOKEN')) {
    $secretosNuevos[$clave]=[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(48))
  }
  foreach ($servicio in @('evaluador-local-cerebro','evaluador-local-pantalla')) {
    $s=$config.services[$servicio]
    $s.image='hooklight-prueba-pasada-1-e2e:20261202'
    $s.environment.HOOKLIGHT_QA_ESTADO='/repo/outputs/evaluador-local/estado'
    foreach ($clave in @('HOOKLIGHT_OPERATOR_REDIRECT_URI','HOOKLIGHT_OPERATOR_BASE_URL')) { $s.environment[$clave]='http://127.0.0.1:19471/operator/' }
    foreach ($clave in @('HOOKLIGHT_LOCAL_BASE_URL','HOOKLIGHT_PUBLIC_WEB_BASE_URL','HOOKLIGHT_ACCOUNT_WEB_ORIGIN','HOOKLIGHT_ACCOUNT_CALLBACK_ORIGIN')) { $s.environment[$clave]='http://127.0.0.1:19471' }
    $s.environment.HOOKLIGHT_WEB_ORIGINS='http://127.0.0.1:19471'
    $s.environment.HOOKLIGHT_QA_DEMO_API='http://127.0.0.1:19471'
    $s.environment.HOOKLIGHT_QA_DEMO_WEB='http://127.0.0.1:19471'
    foreach ($clave in $secretosNuevos.Keys) { $s.environment[$clave]=$secretosNuevos[$clave] }
  }
  $app=$config.services['evaluador-local-cerebro']
  $app.build=@{context=(Join-Path $raiz 'aplicacion/servidor');dockerfile='Dockerfile'}
  $app.image='hooklight-candidata-evaluador:20261202-estructura117'
  $app.command=@('uvicorn','app.main:app','--host','0.0.0.0','--port','8010','--no-proxy-headers')
  $app.Remove('volumes');$app.working_dir='/app';$app.environment.PYTHONPATH='/app'
  $app.environment.Remove('HOOKLIGHT_QA_RUNNER_TOKEN')
  $runner=$config.services['evaluador-local-pantalla']
  $runner.build=@{context=$contexto;dockerfile='Dockerfile'}
  $config.services['evaluador-local-sitio'].image='hooklight-prueba-pasada-1-e2e:20261202'
  $config.services['evaluador-local-puerta'].command=@('--smtp','127.0.0.1:11025','--listen','0.0.0.0:18025','--max','5000','--smtp-auth-allow-insecure')
  $config.services['evaluador-local-puente']=@{image='caddy:2.8-alpine';container_name='hooklight-prueba-evaluador-local-puente';network_mode='service:evaluador-local-base';volumes=@(@{type='bind';source=(Join-Path $PSScriptRoot 'evaluador.Caddyfile');target='/etc/caddy/Caddyfile';read_only=$true})}
  ($config | ConvertTo-Json -Depth 60).Replace('evaluador-local',$Cambio).Replace('http://127.0.0.1:19471',"http://127.0.0.1:$Puerto") | Set-Content (Join-Path $salida 'compose.json') -Encoding utf8
  DockerSeguro ($base+@('build','evaluador-local-cerebro','evaluador-local-pantalla'))
  DockerSeguro ($base+@('up','-d','--wait','evaluador-local-base','evaluador-local-puerta'))
  DockerSeguro ($base+@('run','--rm','--no-deps','-T','--name','hooklight-prueba-evaluador-local-preparacion-pantalla','evaluador-local-pantalla','python','/repo/pruebas/entorno/preparar_docker.py'))
  DockerSeguro ($base+@('up','-d','--no-deps','evaluador-local-cerebro','evaluador-local-sitio','evaluador-local-puente'))
  for ($intento=0;$intento -lt 30;$intento++) {
    try { $ready=Invoke-RestMethod "http://127.0.0.1:$Puerto/health/ready" -TimeoutSec 4; if ($ready.status -eq 'ready') { break } } catch {}
    Start-Sleep -Seconds 2
  }
  if ($ready.status -ne 'ready') { throw 'El kit no alcanzó readiness. Revisá los logs del Compose de pruebas.' }
  @{schema=117;panel="http://127.0.0.1:$Puerto/operator/";sitio="http://127.0.0.1:$Puerto/";mailpit="http://127.0.0.1:$PuertoCorreo";imagen=$app.image;fecha=(Get-Date).ToString('o')} | ConvertTo-Json | Set-Content (Join-Path $salida 'instalacion.json')
  Write-Host "Kit listo: http://127.0.0.1:$Puerto/ y /operator/. Correo: http://127.0.0.1:$PuertoCorreo. Cuentas privadas en outputs/$Cambio/estado/cuentas/."
} elseif ($Accion -eq 'pruebas') {
  DockerSeguro ($base+@('run','--rm','--no-deps','-T','--name','hooklight-prueba-evaluador-local-python-pantalla','evaluador-local-pantalla','python','/repo/pruebas/entorno/suite_unidad.py','tests','-q','-p','no:cacheprovider','--junitxml=/repo/outputs/evaluador-local/pytest.xml'))
  DockerSeguro ($base+@('run','--rm','--no-deps','-T','--name','hooklight-prueba-evaluador-local-node-pantalla','evaluador-local-pantalla','sh','-c','cd /repo/aplicacion/servidor/api && node --test tests/node/*.test.cjs'))
} elseif ($Accion -eq 'restauracion') {
  DockerSeguro ($base+@('exec','-T','evaluador-local-base','pg_dump','-U','hooklight','-p','25490','-d','hooklight_e2e','-Fc','-f','/tmp/evaluador.dump'))
  DockerSeguro ($base+@('exec','-T','evaluador-local-base','pg_restore','--list','--file=/tmp/evaluador.dump.lista.txt','/tmp/evaluador.dump'))
  DockerSeguro ($base+@('cp','evaluador-local-base:/tmp/evaluador.dump.lista.txt',(Join-Path $salida 'evaluador.dump.lista.txt')))
  DockerSeguro ($base+@('cp','evaluador-local-base:/tmp/evaluador.dump',(Join-Path $salida 'evaluador.dump')))
  DockerSeguro ($base+@('exec','-T','evaluador-local-base','createdb','-U','hooklight','-p','25490','hooklight_e2e_restauracion'))
  DockerSeguro ($base+@('exec','-T','evaluador-local-base','pg_restore','--exit-on-error','--no-owner','-U','hooklight','-p','25490','-d','hooklight_e2e_restauracion','/tmp/evaluador.dump'))
  DockerSeguro ($base+@('exec','-T','evaluador-local-base','psql','-X','-qAt','-U','hooklight','-p','25490','-d','hooklight_e2e_restauracion','-c',"SELECT name FROM hooklight_schema_migrations WHERE name='schema/117_align_catalog_schedule_policy.sql'"))
} else {
  DockerSeguro ($base+@('stop','evaluador-local-puente','evaluador-local-sitio','evaluador-local-cerebro','evaluador-local-puerta','evaluador-local-base'))
}
