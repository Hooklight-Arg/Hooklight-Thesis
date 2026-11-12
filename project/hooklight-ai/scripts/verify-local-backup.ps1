param([Parameter(Mandatory=$true)][string]$BackupDirectory)
$ErrorActionPreference='Stop'
$compose=@('compose','-f','docker-compose.yml','-f','docker-compose.hooklight-ai.yml')
$backup=(Resolve-Path -LiteralPath $BackupDirectory).Path
$results=@()
foreach($kind in @('hooklight_app','n8n')) {
    $database='hooklight_qa_restore_'+[guid]::NewGuid().ToString('N').Substring(0,12)
    $created=$false
    try {
        & docker @compose cp (Join-Path $backup ($kind+'.dump')) ('postgres:/tmp/'+$database+'.dump')
        if($LASTEXITCODE -ne 0){throw 'No se pudo copiar el respaldo.'}
        & docker @compose exec -T postgres createdb -U hooklight $database
        if($LASTEXITCODE -ne 0){throw 'No se pudo crear la base aislada.'}
        $created=$true
        & docker @compose exec -T postgres pg_restore --exit-on-error -U hooklight -d $database ('/tmp/'+$database+'.dump')
        if($LASTEXITCODE -ne 0){throw 'Falló la restauración aislada.'}
        $tables=& docker @compose exec -T postgres psql -U hooklight -d $database -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE'"
        if($LASTEXITCODE -ne 0 -or [int]$tables -lt 1){throw 'El respaldo restaurado no contiene tablas.'}
        $results+=@{backup=$kind;restored=$true;tables=[int]$tables;isolated_database=$database}
    } finally {
        if($created){
            & docker @compose exec -T postgres dropdb -U hooklight $database
            if($LASTEXITCODE -ne 0){throw "No se pudo retirar la base QA $database"}
        }
    }
}
$results | ConvertTo-Json
