$ErrorActionPreference = "Stop"
python -m extras.crossai.cli $args
exit $LASTEXITCODE
