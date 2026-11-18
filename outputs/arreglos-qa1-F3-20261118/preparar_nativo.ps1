$ErrorActionPreference = 'Stop'
$f3Raiz = $PSScriptRoot
$f3Bin = Join-Path $f3Raiz 'postgresql/pgsql/bin'
$f3Datos = Join-Path $f3Raiz 'base-nativa'
$f3Dump = Join-Path $f3Raiz '../../backup/hooklight-app-antes-mudanza-datos-locales-20261117-234445.dump'
if (Test-Path -LiteralPath $f3Datos) { throw 'No reutilizar ni sobreescribir un cluster existente.' }
& (Join-Path $f3Bin 'pg_restore.exe') --list $f3Dump | Set-Content -Encoding utf8 (Join-Path $f3Raiz 'respaldo-lista.txt')
if ($LASTEXITCODE -ne 0) { throw 'No se pudo verificar el respaldo.' }
& (Join-Path $f3Bin 'pg_restore.exe') --schema-only --file (Join-Path $f3Raiz 'respaldo.schema.sql') $f3Dump
if ($LASTEXITCODE -ne 0) { throw 'No se pudo extraer el esquema.' }
& (Join-Path $f3Bin 'initdb.exe') -D $f3Datos --username=f3 --auth=trust --encoding=UTF8 --locale=C
if ($LASTEXITCODE -ne 0) { throw 'initdb falló.' }
Add-Content -LiteralPath (Join-Path $f3Datos 'postgresql.conf') -Value @"
listen_addresses = '127.0.0.1'
port = 25483
max_connections = 30
shared_buffers = '32MB'
timezone = 'UTC'
log_statement = 'none'
"@
# Only this directory is used; no Windows service is registered.
$f3Proceso = Start-Process -FilePath (Join-Path $f3Bin 'postgres.exe') -ArgumentList @('-D', ('"' + $f3Datos + '"')) -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $f3Raiz 'postgres-stdout.log') -RedirectStandardError (Join-Path $f3Raiz 'postgres-stderr.log')
$f3Proceso.Id | Set-Content (Join-Path $f3Raiz 'postgres.pid')
for ($f3Intento=0;$f3Intento -lt 30;$f3Intento++) {
  & (Join-Path $f3Bin 'pg_isready.exe') -h 127.0.0.1 -p 25483 -U f3
  if ($LASTEXITCODE -eq 0) { break }
  Start-Sleep -Seconds 1
}
if ($LASTEXITCODE -ne 0) { throw 'El cluster F3 no quedó disponible.' }
& (Join-Path $f3Bin 'createdb.exe') -h 127.0.0.1 -p 25483 -U f3 hooklight_f3
if ($LASTEXITCODE -ne 0) { throw 'No se creó hooklight_f3.' }
$f3Esquema = Get-Content -LiteralPath (Join-Path $f3Raiz 'respaldo.schema.sql') -Raw
$f3Roles = [regex]::Matches($f3Esquema, '(?m)^(?:GRANT[^\r\n]+ TO|REVOKE[^\r\n]+ FROM|ALTER[^\r\n]+ OWNER TO)\s+((?:"?[a-zA-Z_][a-zA-Z0-9_]*"?\s*,\s*)*"?[a-zA-Z_][a-zA-Z0-9_]*"?)\s*;') | ForEach-Object { $_.Groups[1].Value.Split(',').Trim().Trim('"') } | Where-Object { $_ -ne 'PUBLIC' -and $_ -ne 'f3' -and $_ -notlike 'pg_*' } | Sort-Object -Unique
foreach ($f3Rol in $f3Roles) {
  if ($f3Rol -notmatch '^[a-zA-Z_][a-zA-Z0-9_]*$') { throw 'Nombre de rol inesperado.' }
  & (Join-Path $f3Bin 'psql.exe') -h 127.0.0.1 -p 25483 -U f3 -d hooklight_f3 -v ON_ERROR_STOP=1 -c ('CREATE ROLE "' + $f3Rol + '" NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;')
  if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear un rol de la restauración.' }
}
& (Join-Path $f3Bin 'pg_restore.exe') --exit-on-error --no-owner -h 127.0.0.1 -p 25483 -U f3 -d hooklight_f3 $f3Dump
if ($LASTEXITCODE -ne 0) { throw 'La restauración F3 falló.' }
& (Join-Path $f3Bin 'psql.exe') -h 127.0.0.1 -p 25483 -U f3 -d hooklight_f3 -v ON_ERROR_STOP=1 -c "COMMENT ON DATABASE hooklight_f3 IS 'Hooklight F3 isolated disposable clone 20261118'; SELECT count(*) AS campaigns FROM campaigns WHERE id LIKE 'defensa-%';"
if ($LASTEXITCODE -ne 0) { throw 'No se pudo comprobar el clon.' }
