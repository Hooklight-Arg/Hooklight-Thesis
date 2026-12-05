# Asistente de instalación de Hooklight para Windows.
# Se abre con doble clic en INSTALAR_HOOKLIGHT.cmd y funciona con el PowerShell que trae Windows (5.1).
# Usa el kit de pruebas/instalar-evaluador.ps1: todo queda en contenedores propios de Docker,
# con datos ficticios, y los correos solo llegan al buzón de prueba (Mailpit).
param(
  [ValidatePattern('^[a-z][a-z0-9-]{2,50}$')][string]$Cambio='evaluador-local',
  # Para pruebas automáticas: responde cada pregunta con la opción recomendada.
  [switch]$SinPreguntas,
  [switch]$SinAccesoDirecto,
  [switch]$SinNavegador
)
$ErrorActionPreference='Stop'
$raiz=(Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $raiz
$kit=Join-Path $PSScriptRoot 'instalar-evaluador.ps1'
$salida=Join-Path $raiz ('outputs/'+$Cambio)
$registro=Join-Path $salida 'instalacion.json'
$cuentas=Join-Path $salida 'estado/cuentas'
$bitacora=Join-Path $raiz ('outputs/instalador-'+$Cambio+'.log')
New-Item -ItemType Directory -Force (Join-Path $raiz 'outputs') | Out-Null
try { $Host.UI.RawUI.WindowTitle='Hooklight · Asistente de instalación' } catch {}

function Titulo([string]$texto) {
  Write-Host ''
  Write-Host ('  '+$texto) -ForegroundColor Cyan
  Write-Host ('  '+('-'*$texto.Length)) -ForegroundColor DarkCyan
}
function Bien([string]$texto) { Write-Host ('  [OK] '+$texto) -ForegroundColor Green }
function Aviso([string]$texto) { Write-Host ('  [!]  '+$texto) -ForegroundColor Yellow }
function Mal([string]$texto) { Write-Host ('  [X]  '+$texto) -ForegroundColor Red }
function Paso([string]$texto) { Write-Host ('  ...  '+$texto) -ForegroundColor Gray }

function Elegir([string]$pregunta,[string[]]$opciones,[int]$recomendada=1) {
  Write-Host ''
  Write-Host ('  '+$pregunta) -ForegroundColor White
  for ($i=0;$i -lt $opciones.Count;$i++) {
    $marca=''
    if ($i+1 -eq $recomendada) { $marca='   (recomendada)' }
    Write-Host ('    [{0}] {1}{2}' -f ($i+1),$opciones[$i],$marca)
  }
  if ($SinPreguntas) { Write-Host ("  Opción elegida: $recomendada"); return $recomendada }
  while ($true) {
    $respuesta=Read-Host ("  Escribí el número y presioná Enter (solo Enter = $recomendada)")
    if ([string]::IsNullOrWhiteSpace($respuesta)) { return $recomendada }
    $numero=0
    if ([int]::TryParse($respuesta.Trim(),[ref]$numero) -and $numero -ge 1 -and $numero -le $opciones.Count) { return $numero }
    Aviso 'Esa opción no existe. Probá de nuevo.'
  }
}
function EsperarEnter([string]$texto) {
  if ($SinPreguntas) { return }
  [void](Read-Host ('  '+$texto))
}

function Ejecutar([string]$programa,[string[]]$argumentos) {
  # Devuelve la salida de un programa sin cortar el asistente si escribe en la salida de error.
  $ErrorActionPreference='Continue'
  $texto=& $programa @argumentos 2>&1 | ForEach-Object { "$_" }
  return [pscustomobject]@{ ok=($LASTEXITCODE -eq 0); texto=($texto -join "`n") }
}
function BuscarDocker {
  if (Get-Command docker -ErrorAction SilentlyContinue) { return $true }
  $binario=Join-Path $env:ProgramFiles 'Docker\Docker\resources\bin'
  if (Test-Path (Join-Path $binario 'docker.exe')) { $env:Path="$binario;$env:Path"; return $true }
  return $false
}
function DockerEncendido {
  if (-not (BuscarDocker)) { return $false }
  return (Ejecutar 'docker' @('info','--format','{{.ServerVersion}}')).ok
}
function Url200([string]$url) {
  try { return ((Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 8).StatusCode -eq 200) } catch { return $false }
}
function HooklightEncendido($datos) {
  try { return ((Invoke-RestMethod ("http://127.0.0.1:{0}/health/ready" -f $datos.puerto) -TimeoutSec 4).status -eq 'ready') } catch { return $false }
}
function LeerRegistro {
  $datos=Get-Content $registro -Raw | ConvertFrom-Json
  if (-not $datos.puerto) {
    # Instalaciones hechas con el kit anterior: puertos de siempre.
    $datos | Add-Member puerto 19471 -Force
    $datos | Add-Member puerto_correo 19472 -Force
  }
  return $datos
}
function Abrir([string]$destino) {
  if ($SinNavegador) { Paso "Se abriría: $destino"; return }
  Start-Process $destino
}
function LlamarKit([hashtable]$parametros) {
  & $kit @parametros
}

function PuertoLibre([int]$puerto) {
  try {
    if (Get-NetTCPConnection -State Listen -LocalPort $puerto -ErrorAction SilentlyContinue) { return $false }
  } catch {}
  try {
    $escucha=New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback,$puerto)
    $escucha.Start(); $escucha.Stop(); return $true
  } catch { return $false }
}
function ElegirPuertos {
  for ($puerto=19471;$puerto -lt 19600;$puerto+=2) {
    if ((PuertoLibre $puerto) -and (PuertoLibre ($puerto+1))) { return @($puerto,($puerto+1)) }
  }
  throw 'No se encontraron puertos libres entre 19471 y 19600. Cerrá otros programas y probá de nuevo.'
}
function IpANumero([string]$ip) {
  $partes=$ip.Split('.') | ForEach-Object { [uint32]$_ }
  return [uint32](($partes[0]*16777216)+($partes[1]*65536)+($partes[2]*256)+$partes[3])
}
function Rango([string]$cidr) {
  $ip,$bits=$cidr.Split('/')
  $inicio=[double](IpANumero $ip)
  $tamano=[math]::Pow(2,32-[int]$bits)
  $inicio=[math]::Floor($inicio/$tamano)*$tamano
  return @($inicio,($inicio+$tamano-1))
}
function ElegirSubred {
  $redes=(Ejecutar 'docker' @('network','ls','-q')).texto -split "`n" | Where-Object { $_.Trim() }
  $usadas=@()
  if ($redes) {
    $detalle=Ejecutar 'docker' (@('network','inspect','--format','{{range .IPAM.Config}}{{.Subnet}} {{end}}')+$redes)
    $usadas=$detalle.texto -split '\s+' | Where-Object { $_ -match '^\d+\.\d+\.\d+\.\d+/\d+$' }
  }
  for ($n=213;$n -le 254;$n++) {
    $candidata="10.249.$n.0/24"
    $c=Rango $candidata
    $choca=$false
    foreach ($red in $usadas) { $r=Rango $red; if ($c[0] -le $r[1] -and $r[0] -le $c[1]) { $choca=$true; break } }
    if (-not $choca) { return $candidata }
  }
  throw 'No se encontró una red interna libre para Hooklight en Docker.'
}

function RevisarDocker([string]$titulo='Docker Desktop') {
  Titulo $titulo
  while (-not (BuscarDocker)) {
    Aviso 'Hooklight necesita Docker Desktop, y no está instalado en esta computadora.'
    $opcion=Elegir '¿Cómo querés seguir?' @(
      'Abrir la página oficial de Docker Desktop para descargarlo (el asistente te espera)',
      'Cancelar (no se hace ningún cambio en la computadora)')
    if ($opcion -ne 1 -or $SinPreguntas) { return $false }
    Abrir 'https://www.docker.com/products/docker-desktop/'
    Write-Host '  Instalá Docker Desktop con las opciones que propone. Si te pide reiniciar la computadora,'
    Write-Host '  reiniciala y volvé a abrir INSTALAR_HOOKLIGHT: el asistente sigue desde acá.'
    EsperarEnter 'Cuando Docker Desktop esté instalado y abierto, presioná Enter'
  }
  if (-not (DockerEncendido)) {
    Aviso 'Docker Desktop está instalado pero apagado.'
    $opcion=Elegir '¿Cómo querés seguir?' @('Encender Docker Desktop y seguir','Cancelar')
    if ($opcion -ne 1) { return $false }
    $programa=Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path $programa) { Start-Process $programa } else { Aviso 'Abrí Docker Desktop desde el menú Inicio.' }
    Paso 'Esperando a que Docker Desktop termine de encender (puede tardar un par de minutos)'
    for ($i=0;$i -lt 90 -and -not (DockerEncendido);$i++) { Start-Sleep -Seconds 2 }
    if (-not (DockerEncendido)) {
      Mal 'Docker Desktop no terminó de encender. Esperá a que diga "Engine running" y volvé a abrir el instalador.'
      return $false
    }
  }
  if (-not (Ejecutar 'docker' @('compose','version')).ok) {
    Mal 'Esta versión de Docker no trae "docker compose". Actualizá Docker Desktop y volvé a intentar.'
    return $false
  }
  Bien 'Docker Desktop está encendido.'
  return $true
}

function RevisarComputadora {
  Titulo 'Paso 2 de 4 · Revisión de la computadora'
  try {
    $memoria=[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB)
    if ($memoria -lt 8) { Aviso "La computadora tiene $memoria GB de memoria. Hooklight funciona mejor con 8 GB o más." } else { Bien "Memoria: $memoria GB." }
  } catch { Aviso 'No se pudo leer la memoria de la computadora.' }
  try {
    $unidad=(Get-Item $raiz).PSDrive
    $libre=[math]::Round($unidad.Free/1GB)
    if ($libre -lt 12) { Aviso "Quedan $libre GB libres en el disco $($unidad.Name):. La instalación usa unos 8 GB." } else { Bien "Espacio libre en el disco $($unidad.Name): $libre GB." }
  } catch { Aviso 'No se pudo leer el espacio libre del disco.' }
  try { [void][System.Net.Dns]::GetHostAddresses('registry-1.docker.io'); Bien 'Conexión a internet disponible.' }
  catch { Aviso 'No se detectó conexión a internet. La primera instalación necesita descargar componentes.' }
}

function Autoprueba($datos) {
  Titulo 'Autoprueba'
  $todo=$true
  $faltan=@()
  foreach ($nombre in @('base','puerta','cerebro','sitio','puente')) {
    $estado=Ejecutar 'docker' @('inspect','-f','{{.State.Running}}',"hooklight-prueba-$Cambio-$nombre")
    if (-not ($estado.ok -and $estado.texto.Trim() -eq 'true')) { $faltan+=$nombre }
  }
  if ($faltan.Count -eq 0) { Bien 'Los cinco servicios están encendidos.' } else { Mal ('Servicios apagados: '+($faltan -join ', ')); $todo=$false }
  if (HooklightEncendido $datos) { Bien 'La base de datos y el servidor están listos.' } else { Mal 'El servidor no responde.'; $todo=$false }
  $comprobaciones=[ordered]@{
    'Sitio web'=("http://127.0.0.1:{0}/" -f $datos.puerto)
    'Panel operativo'=("http://127.0.0.1:{0}/operator/" -f $datos.puerto)
    'Panel Partner'=("http://127.0.0.1:{0}/partner/" -f $datos.puerto)
    'Buzón de prueba (Mailpit)'=("http://127.0.0.1:{0}/" -f $datos.puerto_correo)
  }
  foreach ($nombre in $comprobaciones.Keys) {
    if (Url200 $comprobaciones[$nombre]) { Bien "$nombre responde." } else { Mal "$nombre no responde."; $todo=$false }
  }
  $envio=Ejecutar 'docker' @('exec',"hooklight-prueba-$Cambio-cerebro",'printenv','HOOKLIGHT_EMAIL_TRANSPORT')
  if ($envio.ok -and $envio.texto.Trim() -eq 'mailpit') { Bien 'Modo seguro: los correos solo llegan al buzón de prueba.' } else { Mal 'No se pudo confirmar el modo seguro de envío.'; $todo=$false }
  $claves=Join-Path $cuentas '.hooklight-demo-estado.json'
  if (Test-Path $claves) {
    $contrasenas=Get-Content $claves -Raw | ConvertFrom-Json
    foreach ($cuenta in @(@('administrador','Administrador de Hooklight'),@('partner-admin','Admin de Partner Demo'))) {
      try {
        $cuerpo=@{email="hooklight.demo.$($cuenta[0])@example.com";password=$contrasenas.($cuenta[0]);context='auto'} | ConvertTo-Json
        $respuesta=Invoke-RestMethod ("http://127.0.0.1:{0}/v1/auth/local-login" -f $datos.puerto) -Method Post -ContentType 'application/json' -Body $cuerpo -TimeoutSec 15
        if ($respuesta.access_token) { Bien "Ingreso de prueba con $($cuenta[1])." } else { throw 'sin sesión' }
      } catch { Mal "No se pudo ingresar con $($cuenta[1])."; $todo=$false }
    }
  } else { Mal 'No se encontraron los usuarios de prueba.'; $todo=$false }
  return $todo
}

function MostrarFinal($datos) {
  Titulo 'Hooklight está listo'
  Write-Host ("  Sitio:              http://127.0.0.1:{0}/" -f $datos.puerto)
  Write-Host ("  Panel operativo:    http://127.0.0.1:{0}/operator/" -f $datos.puerto)
  Write-Host ("  Panel Partner:      http://127.0.0.1:{0}/partner/" -f $datos.puerto)
  Write-Host ("  Buzón de prueba:    http://127.0.0.1:{0}/" -f $datos.puerto_correo)
  Write-Host ''
  Write-Host '  Los usuarios y contraseñas de prueba están en:' -ForegroundColor White
  Write-Host ('  '+(Join-Path $cuentas 'USUARIOS-DE-PRUEBA.html'))
  Write-Host '  Son cuentas ficticias, solo para esta demostración en tu computadora.' -ForegroundColor DarkGray
}

function CrearAccesoDirecto {
  if ($SinAccesoDirecto) { return }
  $opcion=Elegir '¿Querés un acceso directo «Hooklight» en el escritorio para abrirlo, apagarlo o quitarlo?' @('Sí, crearlo','No')
  if ($opcion -ne 1) { return }
  try {
    $shell=New-Object -ComObject WScript.Shell
    $acceso=$shell.CreateShortcut((Join-Path $shell.SpecialFolders.Item('Desktop') 'Hooklight.lnk'))
    $acceso.TargetPath=Join-Path $raiz 'INSTALAR_HOOKLIGHT.cmd'
    $acceso.WorkingDirectory=$raiz
    $icono=Join-Path $raiz 'aplicacion/web/favicon.ico'
    if (Test-Path $icono) { $acceso.IconLocation=$icono }
    $acceso.Description='Abrir, apagar o quitar Hooklight'
    $acceso.Save()
    Bien 'Acceso directo creado en el escritorio.'
  } catch { Aviso 'No se pudo crear el acceso directo. Podés abrir INSTALAR_HOOKLIGHT desde esta carpeta.' }
}

function AbrirHooklight($datos) {
  if (-not (HooklightEncendido $datos)) {
    Paso 'Encendiendo Hooklight'
    LlamarKit @{Accion='iniciar';Cambio=$Cambio}
  }
  Abrir (Join-Path $cuentas 'USUARIOS-DE-PRUEBA.html')
  Abrir ("http://127.0.0.1:{0}/operator/" -f $datos.puerto)
  Bien 'Hooklight está abierto en el navegador.'
}

function Instalar {
  Titulo 'Bienvenida'
  Write-Host '  Este asistente instala una copia completa de Hooklight en tu computadora:'
  Write-Host '  el sitio, el panel operativo, el panel Partner y un buzón de prueba para los correos.'
  Write-Host '  Usa datos ficticios, queda separada de todo lo demás y ningún correo sale a internet.'
  Write-Host '  La primera vez tarda entre 20 y 40 minutos y ocupa unos 8 GB de disco.'
  $opcion=Elegir '¿Empezamos?' @('Sí, instalar Hooklight','Cancelar')
  if ($opcion -ne 1) { return $false }
  if (-not (RevisarDocker 'Paso 1 de 4 · Docker Desktop')) { Aviso 'Instalación cancelada. No se hizo ningún cambio.'; return $false }
  RevisarComputadora
  Titulo 'Paso 3 de 4 · Preparación'
  $puertos=ElegirPuertos
  $subred=ElegirSubred
  Bien ("Hooklight va a usar los puertos {0} y {1} de esta computadora." -f $puertos[0],$puertos[1])
  Titulo 'Paso 4 de 4 · Instalación'
  Paso 'Descargando componentes, preparando la base de datos y creando los usuarios de prueba.'
  Paso 'Vas a ver mucho texto técnico: es normal. No cierres esta ventana.'
  LlamarKit @{Accion='instalar';Cambio=$Cambio;Puerto=$puertos[0];PuertoCorreo=$puertos[1];Subred=$subred}
  $datos=LeerRegistro
  if (-not (Autoprueba $datos)) {
    Mal 'Hooklight se instaló, pero alguna comprobación falló.'
    Write-Host '  Volvé a abrir INSTALAR_HOOKLIGHT y elegí "Abrir Hooklight". Si sigue fallando, escribinos a hooklightar@gmail.com.'
    return $false
  }
  MostrarFinal $datos
  CrearAccesoDirecto
  Abrir (Join-Path $cuentas 'USUARIOS-DE-PRUEBA.html')
  Abrir ("http://127.0.0.1:{0}/operator/" -f $datos.puerto)
  return $true
}

function Quitar {
  Aviso 'Esto borra la copia de Hooklight de esta computadora: sus contenedores, su base de datos de prueba y los usuarios de prueba.'
  Write-Host '  No toca Docker Desktop ni ningún otro programa o dato tuyo.'
  if ($SinPreguntas) { return }
  $confirmacion=Read-Host '  Para confirmar, escribí BORRAR y presioná Enter (cualquier otra cosa cancela)'
  if ($confirmacion -cne 'BORRAR') { Bien 'No se borró nada.'; return }
  LlamarKit @{Accion='desinstalar';Cambio=$Cambio}
  try {
    $shell=New-Object -ComObject WScript.Shell
    $acceso=Join-Path $shell.SpecialFolders.Item('Desktop') 'Hooklight.lnk'
    if (Test-Path $acceso) { Remove-Item -LiteralPath $acceso }
  } catch {}
  Bien 'Hooklight se quitó de esta computadora. La carpeta descargada podés borrarla a mano.'
}

function Menu {
  $datos=LeerRegistro
  $encendido=HooklightEncendido $datos
  Titulo 'Hooklight ya está instalado en esta computadora'
  if ($encendido) { Bien 'Estado: encendido.' } else { Aviso 'Estado: apagado.' }
  $opcion=Elegir '¿Qué querés hacer?' @(
    'Abrir Hooklight',
    'Ver los usuarios de prueba',
    'Abrir el buzón de prueba (Mailpit)',
    'Comprobar que todo funcione',
    'Apagar Hooklight (los datos se conservan)',
    'Quitar Hooklight de esta computadora',
    'Salir')
  if ((1,3,4) -contains $opcion -and -not (RevisarDocker)) { return }
  switch ($opcion) {
    1 { AbrirHooklight $datos }
    2 { Abrir (Join-Path $cuentas 'USUARIOS-DE-PRUEBA.html') }
    3 { if (-not $encendido) { LlamarKit @{Accion='iniciar';Cambio=$Cambio} }; Abrir ("http://127.0.0.1:{0}/" -f $datos.puerto_correo) }
    4 { if (-not $encendido) { LlamarKit @{Accion='iniciar';Cambio=$Cambio} }; if (Autoprueba $datos) { Bien 'Todo funciona.' } }
    5 { if (DockerEncendido) { LlamarKit @{Accion='detener';Cambio=$Cambio}; Bien 'Hooklight quedó apagado.' } else { Bien 'Docker está apagado, así que Hooklight también.' } }
    6 { if (RevisarDocker) { Quitar } }
    default { }
  }
}

$transcripcion=$false
try { Start-Transcript -Path $bitacora -Append | Out-Null; $transcripcion=$true } catch {}
$resultado=0
try {
  Write-Host ''
  Write-Host '  HOOKLIGHT · Asistente de instalación' -ForegroundColor Cyan
  if (Test-Path $registro) {
    Menu
  } elseif (Test-Path (Join-Path $salida 'compose.json')) {
    Aviso 'Una instalación anterior quedó a medias.'
    $opcion=Elegir '¿Cómo querés seguir?' @('Limpiar lo que quedó y volver a instalar','Cancelar')
    if ($opcion -eq 1 -and (RevisarDocker)) {
      LlamarKit @{Accion='desinstalar';Cambio=$Cambio}
      if (-not (Instalar)) { $resultado=1 }
    }
  } else {
    if ((BuscarDocker) -and (DockerEncendido) -and (Ejecutar 'docker' @('container','inspect',"hooklight-prueba-$Cambio-base")).ok) {
      Mal 'Ya hay una copia de Hooklight instalada desde otra carpeta de esta computadora.'
      Write-Host '  Abrí INSTALAR_HOOKLIGHT desde esa carpeta para usarla o quitarla.'
      $resultado=1
    } elseif (-not (Instalar)) { $resultado=1 }
  }
} catch {
  Write-Host ''
  Mal ('Algo falló: '+$_.Exception.Message)
  Write-Host "  El detalle quedó en $bitacora"
  Write-Host '  Podés volver a abrir INSTALAR_HOOKLIGHT: si la instalación quedó a medias, te ofrece limpiarla y reintentar.'
  $resultado=1
} finally {
  if ($transcripcion) { try { Stop-Transcript | Out-Null } catch {} }
}
Write-Host ''
EsperarEnter 'Presioná Enter para cerrar esta ventana'
exit $resultado
