param([string]$NodeVersion = '24.18.0')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run Setup.ps1 -NoLaunch first.' }
if ($NodeVersion -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid Node.js version.' }
& $python -m pip install -r (Join-Path $PSScriptRoot 'requirements-build.txt')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$runtime = Join-Path $PSScriptRoot 'build\runtime'
$licenses = Join-Path $PSScriptRoot 'build\licenses'
New-Item -ItemType Directory -Force -Path $runtime,$licenses | Out-Null
$archiveName = "node-v$NodeVersion-win-x64.zip"
$archive = Join-Path $runtime $archiveName
$manifest = (Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/v$NodeVersion/SHASUMS256.txt").Content
if ($manifest -is [byte[]]) { $manifest = [System.Text.Encoding]::UTF8.GetString($manifest) }
$line = @($manifest -split '\r?\n' | Where-Object { $_ -match ('\s+' + [regex]::Escape($archiveName) + '$') })
if ($line.Count -ne 1) { throw 'Official Node.js checksum was not found.' }
$expected = ($line[0] -split '\s+')[0].ToLowerInvariant()
if (-not (Test-Path -LiteralPath $archive) -or (Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant() -ne $expected) {
    Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/v$NodeVersion/$archiveName" -OutFile $archive
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant() -ne $expected) { throw 'Node.js archive checksum mismatch.' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($archive)
try {
    foreach ($item in @(@{ Name = 'node.exe'; Target = (Join-Path $runtime 'node.exe') }, @{ Name = 'LICENSE'; Target = (Join-Path $licenses 'Node-LICENSE.txt') })) {
        $entry = $zip.GetEntry("node-v$NodeVersion-win-x64/" + $item.Name)
        if (-not $entry) { throw ('Missing runtime archive entry: ' + $item.Name) }
        [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $item.Target, $true)
    }
} finally { $zip.Dispose() }
& $python collect_licenses.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -m PyInstaller --noconfirm --clean AudioRouter.spec
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$exe = Join-Path $PSScriptRoot 'dist\AudioRouter-Portable-Windows-x64.exe'
$hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
Set-Content -LiteralPath (Join-Path $PSScriptRoot 'dist\SHA256SUMS.txt') -Value ($hash + '  AudioRouter-Portable-Windows-x64.exe') -Encoding ascii
Write-Host "Built: $exe"
