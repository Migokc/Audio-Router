param([ValidateRange(1,65535)][int]$Port = 8000)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$network = & (Join-Path $PSScriptRoot '.venv\Scripts\python.exe') -c 'import json; from app_runtime import detect_network; print(json.dumps(detect_network()))'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$network = $network | ConvertFrom-Json
$node = (Get-Command node -CommandType Application -ErrorAction Stop).Source
& netsh advfirewall firewall add rule "name=Audio Router LAN $Port" dir=in action=allow protocol=TCP "localip=$($network[0])" "localport=$Port" "remoteip=$($network[1])" profile=any "program=$node" enable=yes
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
