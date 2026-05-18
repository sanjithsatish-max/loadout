$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
python -m extras.scheduling.scheduler $args
exit $LASTEXITCODE
