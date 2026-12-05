param(
  [ValidateSet('instalar','iniciar','detener','desinstalar','pruebas','restauracion')][string]$Accion='instalar',
  [ValidatePattern('^[a-z][a-z0-9-]{2,50}$')][string]$Cambio='evaluador-local',
  [ValidateRange(1025,65535)][int]$Puerto=19471,
  [ValidateRange(1025,65535)][int]$PuertoCorreo=19472,
  [ValidatePattern('^10\.249\.\d{1,3}\.0/24$')][string]$Subred='10.249.213.0/24'
)
$ErrorActionPreference='Stop'
# Compatible con Windows PowerShell 5.1 (el que trae Windows) y con PowerShell 7.
function ConvertirAHashtable($valor) {
  if ($null -eq $valor) { return $null }
  if ($valor -is [System.Management.Automation.PSCustomObject]) {
    $tabla=[ordered]@{}
    foreach ($propiedad in $valor.PSObject.Properties) { $tabla[$propiedad.Name]=ConvertirAHashtable $propiedad.Value }
    return $tabla
  }
  if ($valor -is [System.Collections.IList] -and $valor -isnot [string]) {
    $lista=New-Object System.Collections.ArrayList
    foreach ($elemento in $valor) { [void]$lista.Add((ConvertirAHashtable $elemento)) }
    return ,$lista.ToArray()
  }
  return $valor
}
function SecretoAleatorio {
  $bytes=New-Object byte[] 48
  $generador=[System.Security.Cryptography.RandomNumberGenerator]::Create()
  try { $generador.GetBytes($bytes) } finally { $generador.Dispose() }
  return [Convert]::ToBase64String($bytes)
}
function ExisteEnDocker([string[]]$Argumentos) {
  # En PowerShell 5.1, redirigir la salida de error de un programa con Stop activo corta el script.
  $ErrorActionPreference='Continue'
  & docker @Argumentos 2>&1 | Out-Null
  return ($LASTEXITCODE -eq 0)
}
function EscribirSinBom([string]$ruta,[string]$texto) {
  [System.IO.File]::WriteAllText($ruta,$texto,(New-Object System.Text.UTF8Encoding($false)))
}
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
$serviciosActivos=@('evaluador-local-base','evaluador-local-puerta','evaluador-local-cerebro','evaluador-local-sitio','evaluador-local-puente')
function EsperarListo([int]$intentos) {
  for ($intento=0;$intento -lt $intentos;$intento++) {
    try { $ready=Invoke-RestMethod "http://127.0.0.1:$Puerto/health/ready" -TimeoutSec 4; if ($ready.status -eq 'ready') { return $true } } catch {}
    Start-Sleep -Seconds 2
  }
  return $false
}
if ($Accion -ne 'instalar' -and (Test-Path (Join-Path $salida 'instalacion.json'))) {
  # Los puertos reales de una instalación existente son los que quedaron registrados.
  $registro=Get-Content (Join-Path $salida 'instalacion.json') -Raw | ConvertFrom-Json
  if ($registro.puerto) { $Puerto=[int]$registro.puerto }
}
if ($Accion -eq 'instalar') {
  if (Test-Path (Join-Path $salida 'instalacion.json')) { throw 'Este kit ya está instalado. Se conservan sus datos; usá pruebas/restauracion/detener.' }
  $json=& docker compose -p hooklight-pruebas -f pruebas/entorno/compose.yml config --format json
  if ($LASTEXITCODE -ne 0) { throw 'Compose no pudo resolver el entorno aislado.' }
  # El Compose de origen solo contiene servicios de prueba y valores ficticios.
  $config=ConvertirAHashtable (($json -join "`n").Replace('pasada-1-e2e','evaluador-local') | ConvertFrom-Json)
  if ($Puerto -eq $PuertoCorreo) { throw 'El sitio y Mailpit necesitan puertos distintos.' }
  $config.services['evaluador-local-base'].ports=@(@{target=8080;published=[string]$Puerto;host_ip='127.0.0.1';protocol='tcp'},@{target=18025;published=[string]$PuertoCorreo;host_ip='127.0.0.1';protocol='tcp'})
  $config.networks['evaluador-local'].ipam.config[0].subnet=$Subred
  $secretosNuevos=@{}
  foreach ($clave in @('HOOKLIGHT_AUTH_SIGNING_SECRET','HOOKLIGHT_VERIFY_HASH_SECRET','HOOKLIGHT_PRIVACY_HASH_SECRET','HOOKLIGHT_LOCAL_TRANSPORT_TOKEN','HOOKLIGHT_MAINTENANCE_TOKEN','HOOKLIGHT_QA_RUNNER_TOKEN')) {
    $secretosNuevos[$clave]=SecretoAleatorio
  }
  foreach ($servicio in @('evaluador-local-cerebro','evaluador-local-pantalla')) {
    $s=$config.services[$servicio]
    $s.image='hooklight-prueba-evaluador-local-pantalla:local'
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
  $app.image='hooklight-prueba-evaluador-local-cerebro:local'
  $app.command=@('uvicorn','app.main:app','--host','0.0.0.0','--port','8010','--no-proxy-headers')
  $app.Remove('volumes');$app.working_dir='/app';$app.environment.PYTHONPATH='/app'
  $app.environment.Remove('HOOKLIGHT_QA_RUNNER_TOKEN')
  $runner=$config.services['evaluador-local-pantalla']
  $runner.build=@{context=$contexto;dockerfile='Dockerfile'}
  $config.services['evaluador-local-sitio'].image='hooklight-prueba-evaluador-local-pantalla:local'
  $config.services['evaluador-local-puerta'].command=@('--smtp','127.0.0.1:11025','--listen','0.0.0.0:18025','--max','5000','--smtp-auth-allow-insecure')
  $config.services['evaluador-local-puente']=@{image='caddy:2.8-alpine';container_name='hooklight-prueba-evaluador-local-puente';network_mode='service:evaluador-local-base';volumes=@(@{type='bind';source=(Join-Path $PSScriptRoot 'evaluador.Caddyfile');target='/etc/caddy/Caddyfile';read_only=$true})}
  EscribirSinBom (Join-Path $salida 'compose.json') (($config | ConvertTo-Json -Depth 60).Replace('evaluador-local',$Cambio).Replace('http://127.0.0.1:19471',"http://127.0.0.1:$Puerto"))
  DockerSeguro ($base+@('build','evaluador-local-cerebro','evaluador-local-pantalla'))
  DockerSeguro ($base+@('up','-d','--wait','evaluador-local-base','evaluador-local-puerta'))
  DockerSeguro ($base+@('run','--rm','--no-deps','-T','--name','hooklight-prueba-evaluador-local-preparacion-pantalla','evaluador-local-pantalla','python','/repo/pruebas/entorno/preparar_docker.py'))
  DockerSeguro ($base+@('up','-d','--no-deps','evaluador-local-cerebro','evaluador-local-sitio','evaluador-local-puente'))
  if (-not (EsperarListo 60)) { throw 'El kit no alcanzó readiness. Revisá los logs del Compose de pruebas.' }
  EscribirSinBom (Join-Path $salida 'instalacion.json') ((@{schema=120;cambio=$Cambio;puerto=$Puerto;puerto_correo=$PuertoCorreo;subred=$Subred;panel="http://127.0.0.1:$Puerto/operator/";partner="http://127.0.0.1:$Puerto/partner/";sitio="http://127.0.0.1:$Puerto/";mailpit="http://127.0.0.1:$PuertoCorreo";imagen=$app.image.Replace('evaluador-local',$Cambio);fecha=(Get-Date).ToString('o')}) | ConvertTo-Json)
  Write-Host "Kit listo: http://127.0.0.1:$Puerto/ y /operator/. Correo: http://127.0.0.1:$PuertoCorreo. Cuentas privadas en outputs/$Cambio/estado/cuentas/."
} elseif ($Accion -eq 'iniciar') {
  if (-not (Test-Path (Join-Path $salida 'instalacion.json'))) { throw 'Este kit todavía no está instalado. Usá la acción instalar.' }
  DockerSeguro ($base+@('start')+$serviciosActivos)
  if (-not (EsperarListo 60)) { throw 'Hooklight no respondió a tiempo. Probá de nuevo en unos minutos.' }
  Write-Host "Hooklight está encendido: http://127.0.0.1:$Puerto/"
} elseif ($Accion -eq 'desinstalar') {
  if (-not (Test-Path (Join-Path $salida 'compose.json'))) { throw 'No hay una instalación de este kit para quitar.' }
  # Se borra solo lo de esta instalación, por nombre explícito y sin forzar.
  DockerSeguro ($base+@('stop')+$serviciosActivos)
  foreach ($nombre in @('puente','sitio','cerebro','puerta','base')) {
    $contenedor="hooklight-prueba-$Cambio-$nombre"
    if (ExisteEnDocker @('container','inspect',$contenedor)) { DockerSeguro @('rm',$contenedor) }
  }
  foreach ($recurso in @(@('volume',"hooklight-pruebas_$Cambio-datos"),@('network',"hooklight-pruebas_$Cambio"))) {
    if (ExisteEnDocker @($recurso[0],'inspect',$recurso[1])) { DockerSeguro @($recurso[0],'rm',$recurso[1]) }
  }
  foreach ($imagen in @("hooklight-prueba-$Cambio-cerebro:local","hooklight-prueba-$Cambio-pantalla:local")) {
    if (ExisteEnDocker @('image','inspect',$imagen)) { [void](ExisteEnDocker @('image','rm',$imagen)) }
  }
  Remove-Item -LiteralPath $salida -Recurse
  Write-Host 'Instalación quitada. Tus otros contenedores y datos no se tocaron.'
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
