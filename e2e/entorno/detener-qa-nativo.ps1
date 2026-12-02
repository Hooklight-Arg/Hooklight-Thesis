<# Detiene solo los procesos que arrancó arrancar-qa-nativo.ps1 (por PID) y el PostgreSQL portátil. #>
[CmdletBinding()]
param(
  [string]$Herramientas = '',
  [switch]$Silencioso
)
if (-not $Herramientas) { $Herramientas = Join-Path (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path 'datos-locales/qa-nativo' }
$estado = Join-Path $Herramientas 'estado'
$archivo = Join-Path $estado 'pids.json'
if (Test-Path $archivo) {
  $entorno = Get-Content $archivo -Raw | ConvertFrom-Json
  foreach ($p in $entorno.PSObject.Properties) {
    $proc = Get-Process -Id $p.Value -ErrorAction SilentlyContinue
    if ($proc) { & taskkill.exe /PID $p.Value /T /F 2>&1 | Out-Null; if (-not $Silencioso) { Write-Host "Detenido: $($p.Name)" } }
  }
}
# En Windows el python del venv lanza un proceso hijo: si el padre ya no está, el hijo queda escuchando.
# Se cierran también los procesos que escuchan en los puertos del QA nativo y que son de este entorno.
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
foreach ($puerto in 8010, 8765, 11025, 18025, 13000, 15678) {
  foreach ($conexion in @(Get-NetTCPConnection -State Listen -LocalPort $puerto -ErrorAction SilentlyContinue)) {
    $linea = (Get-CimInstance Win32_Process -Filter "ProcessId=$($conexion.OwningProcess)" -ErrorAction SilentlyContinue).CommandLine
    if ($linea -and ($linea.Contains($Herramientas) -or $linea.Contains($repo) -or $linea -match 'servir_api\.py|serve_public_web\.py|qa-nativo')) {
      & taskkill.exe /PID $conexion.OwningProcess /T /F 2>&1 | Out-Null
      if (-not $Silencioso) { Write-Host "Detenido por puerto: $puerto" }
    }
  }
}
$pgData = Join-Path $estado 'pg-data'
if (Test-Path (Join-Path $pgData 'postmaster.pid')) {
  $pgctl = [Diagnostics.Process]::Start((Join-Path $Herramientas 'postgresql/bin/pg_ctl.exe'), "-D `"$pgData`" -m fast -w stop"); $pgctl.WaitForExit()
  if (-not $Silencioso) { Write-Host 'Detenido: postgres' }
}
