$ErrorActionPreference = 'Stop'
& netsh advfirewall firewall add rule 'name=Hello World LAN 8000' dir=in action=allow protocol=TCP localip=192.168.0.243 localport=8000 remoteip=192.168.0.0/24 profile=any 'program=C:\Program Files\nodejs\node.exe' enable=yes
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
