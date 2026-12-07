param([string]$OutputDirectory = (Join-Path $PSScriptRoot 'build\hosted-ui'))
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null
$assets = @('index.html', 'style.css', 'app.js', 'reactive.mjs', 'strip_relay.mjs', 'room_client.mjs')
foreach ($asset in $assets) {
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot $asset) -Destination (Join-Path $OutputDirectory $asset) -Force
}
$indexPath = Join-Path $OutputDirectory 'index.html'
$html = [System.IO.File]::ReadAllText($indexPath).Replace('<html lang="en">', '<html lang="en" data-hosted="true">')
$policy = '<meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src ''none''; script-src ''self''; style-src ''self''; connect-src http:; base-uri ''none''; form-action ''none''">'
$html = $html.Replace('<head>', "<head>`n    $policy")
[System.IO.File]::WriteAllText($indexPath, $html, [System.Text.UTF8Encoding]::new($false))
[System.IO.File]::WriteAllText((Join-Path $OutputDirectory '.nojekyll'), '')
Write-Output "Static interface prepared at $OutputDirectory. Nothing has been published."
