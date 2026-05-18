$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
python -m installer.lifecycle.doctor $args
exit $LASTEXITCODE
