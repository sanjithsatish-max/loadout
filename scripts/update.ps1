$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
python -m installer.lifecycle.update $args
exit $LASTEXITCODE
