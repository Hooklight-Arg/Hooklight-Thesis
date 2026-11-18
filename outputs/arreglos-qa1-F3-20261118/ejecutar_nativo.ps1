param([ValidateSet('before','exercise','after','tests','rollback','resume')][string]$Accion='before')
$ErrorActionPreference='Stop'
$f3Repo=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH=(Join-Path $PSScriptRoot 'dependencias')+';'+(Join-Path $f3Repo 'project/hooklight-ai/api')+';'+(Join-Path $f3Repo 'project/hooklight-ai/scripts/defense_seed')
$env:HOOKLIGHT_DATABASE_URL='postgresql://f3@127.0.0.1:25483/hooklight_f3'
$env:HOOKLIGHT_ENVIRONMENT='local'
$env:HOOKLIGHT_MODE='local_safe'
$env:HOOKLIGHT_EMAIL_TRANSPORT='mailpit'
$env:HOOKLIGHT_AI_PROVIDER='none'
$env:HOOKLIGHT_AUTH_SIGNING_SECRET='f3-only-public-fixture-signing-secret-32bytes'
$env:HOOKLIGHT_LOCAL_TRACKING_BASE_URL='http://127.0.0.1:8010'
$env:HOOKLIGHT_PUBLIC_WEB_BASE_URL='http://127.0.0.1:8010'
$env:HOOKLIGHT_MAILPIT_HOST='mailpit'
$env:F3_EVIDENCE_ROOT=$PSScriptRoot
$env:F3_RENDERER='chromium'
$f3Python=Join-Path $f3Repo 'project/hooklight-ai/api/.venv/Scripts/python.exe'
if($Accion -eq 'rollback') {
  & $f3Python (Join-Path $f3Repo 'project/hooklight-ai/scripts/defense_seed/upgrade_v2.py') rollback --state (Join-Path $PSScriptRoot 'estado-reversion.json')
} elseif($Accion -eq 'tests') {
  & $f3Python -m pytest (Join-Path $f3Repo 'project/hooklight-ai/api/tests/test_defense_content_v2.py') -q --tb=short -p no:cacheprovider
} else {
  & $f3Python (Join-Path $PSScriptRoot 'qa_f3.py') $Accion
}
if($LASTEXITCODE -ne 0){throw "QA F3 falló: $Accion"}
