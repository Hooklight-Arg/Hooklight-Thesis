$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
$build = Join-Path $repo 'outputs/arreglos-qa1-F4-20261118/build'
New-Item -ItemType Directory -Force $build | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Dockerfile') -Destination $build
foreach ($name in @('requirements.txt', 'requirements-dev.txt')) {
    Copy-Item -LiteralPath (Join-Path $repo "project/hooklight-ai/api/$name") -Destination $build
}
