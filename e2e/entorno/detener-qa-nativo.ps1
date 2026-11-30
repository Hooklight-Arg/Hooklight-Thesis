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
$pgData = Join-Path $estado 'pg-data'
if (Test-Path (Join-Path $pgData 'postmaster.pid')) {
  $pgctl = [Diagnostics.Process]::Start((Join-Path $Herramientas 'postgresql/bin/pg_ctl.exe'), "-D `"$pgData`" -m fast -w stop"); $pgctl.WaitForExit()
  if (-not $Silencioso) { Write-Host 'Detenido: postgres' }
}
