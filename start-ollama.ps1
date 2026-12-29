$ErrorActionPreference = 'Stop'
$models = Join-Path $PSScriptRoot 'data\models'
New-Item -ItemType Directory -Force -Path $models | Out-Null
$env:OLLAMA_MODELS = $models
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_HOST = '127.0.0.1:11435'
& ollama serve
