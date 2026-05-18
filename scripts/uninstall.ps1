$ErrorActionPreference = "Stop"
$repoRoot = Split-Path $PSScriptRoot -Parent
python -m installer.lifecycle.uninstall $args
exit $LASTEXITCODE
