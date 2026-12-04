[CmdletBinding()]
param([string]$Database = 'hooklight_app')
$ErrorActionPreference = 'Stop'
if ($Database -notmatch '^hooklight_(app|qa_[a-z0-9_]+)$') { throw 'Base LOCAL no permitida.' }
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$compose = @('compose','--env-file',(Join-Path $repoRoot '.env'),'-f',(Join-Path $repoRoot 'despliegue/compose.local.yml'),'-f',(Join-Path $repoRoot 'despliegue/compose.aplicacion.yml'))
$dbUser = (& docker @compose exec -T postgres printenv POSTGRES_USER).Trim()
function Invoke-MigrationSql([string]$Sql) {
    $Sql | & docker @compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U $dbUser -d $Database --quiet
    if ($LASTEXITCODE -ne 0) { throw 'Falló la migración; su transacción fue revertida.' }
}
Invoke-MigrationSql 'CREATE TABLE IF NOT EXISTS hooklight_schema_migrations (name TEXT PRIMARY KEY, sha256 TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW());'
foreach ($kind in @('schema','views')) {
    foreach ($file in (Get-ChildItem -LiteralPath (Join-Path $repoRoot "aplicacion/sql/$kind") -Filter '*.sql' -File | Sort-Object Name)) {
        $name = "$kind/$($file.Name)"
        $sql = [IO.File]::ReadAllText($file.FullName).Replace("`r`n","`n")
        $hasher = [Security.Cryptography.SHA256]::Create()
        try { $hash = [BitConverter]::ToString($hasher.ComputeHash([Text.Encoding]::UTF8.GetBytes($sql))).Replace('-','').ToLower() } finally { $hasher.Dispose() }
        $stored = (& docker @compose exec -T postgres psql -X -U $dbUser -d $Database -Atc "SELECT sha256 FROM hooklight_schema_migrations WHERE name='$name'")
        if ($LASTEXITCODE -ne 0) { throw 'No se pudo consultar el registro de migraciones.' }
        if ($stored -eq $hash) { continue }
        if ($stored -and $kind -eq 'schema') { throw "La migración aplicada $name cambió. Creá una migración nueva; no sobrescribas su historial." }
        Invoke-MigrationSql "BEGIN; SELECT pg_advisory_xact_lock(742391); $sql`nINSERT INTO hooklight_schema_migrations(name,sha256) VALUES ('$name','$hash') ON CONFLICT(name) DO UPDATE SET sha256=EXCLUDED.sha256,applied_at=NOW(); COMMIT;"
        Write-Host "Aplicada: $name"
    }
}
