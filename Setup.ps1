param([switch]$NoLaunch)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Get-PythonInfo {
    param([string]$Executable, [string[]]$PrefixArguments = @())
    try {
        $probeCode = "import json,struct,sys,tkinter,venv; print(json.dumps(dict(version=list(sys.version_info[:2]),bits=struct.calcsize('P')*8)))"
        $probe = & $Executable @PrefixArguments -c $probeCode 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        $info = $probe | ConvertFrom-Json
        if ($info.version[0] -eq 3 -and $info.version[1] -eq 12 -and $info.bits -eq 64) { return $info }
    } catch { return $null }
    return $null
}

function Invoke-Checked {
    param([string]$Executable, [string[]]$CommandArguments, [string]$Failure)
    & $Executable @CommandArguments
    if ($LASTEXITCODE -ne 0) { throw "$Failure (exit code $LASTEXITCODE)" }
}

try {
    $venvPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $venvPythonw = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
    $python = $null
    $pythonArguments = @()
    if (Test-Path -LiteralPath $venvPython) {
        if (-not (Get-PythonInfo $venvPython)) {
            throw 'The existing .venv is not a working 64-bit Python 3.12 environment with Tkinter. Rename .venv and rerun setup after installing Python 3.12.'
        }
        $python = $venvPython
    } else {
        foreach ($candidate in @(@{ Name = 'py'; Arguments = @('-3.12') }, @{ Name = 'python'; Arguments = @() }, @{ Name = 'python3'; Arguments = @() })) {
            $command = Get-Command $candidate.Name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
            if ($command -and (Get-PythonInfo $command.Source $candidate.Arguments)) {
                $python = $command.Source
                $pythonArguments = $candidate.Arguments
                break
            }
        }
        if (-not $python) {
            throw '64-bit Python 3.12 with pip, venv and Tkinter was not found. Install Python 3.12 from https://www.python.org/downloads/release/python-31210/ (Windows installer, 64-bit), enable the launcher/PATH, reopen PowerShell, and rerun this command.'
        }
    }

    $node = Get-Command node -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $node) { throw 'Node.js 20 or newer was not found. Install Node.js from https://nodejs.org/, reopen PowerShell, and rerun setup.' }
    $nodeVersion = & $node.Source --version
    if ($LASTEXITCODE -ne 0 -or $nodeVersion -notmatch '^v(\d+)\.' -or [int]$Matches[1] -lt 20) {
        throw 'Node.js 20 or newer is required. Install Node.js from https://nodejs.org/ and reopen PowerShell.'
    }

    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Host 'Creating the Python 3.12 virtual environment...'
        Invoke-Checked -Executable $python -CommandArguments ($pythonArguments + @('-m', 'venv', (Join-Path $PSScriptRoot '.venv'))) -Failure 'Virtual-environment creation failed'
    }
    if (-not (Test-Path -LiteralPath $venvPython) -or -not (Test-Path -LiteralPath $venvPythonw)) {
        throw 'Virtual-environment creation did not produce python.exe and pythonw.exe. Check the error above and rerun setup.'
    }

    Write-Host 'Installing Python dependencies...'
    Invoke-Checked -Executable $venvPython -CommandArguments @('-m', 'pip', 'install', '-r', (Join-Path $PSScriptRoot 'requirements-lock.txt')) -Failure 'Dependency installation failed; the editor was not launched'
    Invoke-Checked -Executable $venvPython -CommandArguments @('-m', 'pip', 'check') -Failure 'Dependency validation failed'

    if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'website-state.json'))) {
        Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'website-state.example.json') -Destination (Join-Path $PSScriptRoot 'website-state.json')
    }
    Invoke-Checked -Executable (Join-Path $PSScriptRoot 'Open Editor.cmd') -CommandArguments @('--check') -Failure 'Editor startup validation failed'
    Write-Host 'Setup complete. You can open Open Editor.cmd.' -ForegroundColor Green
    if (-not $NoLaunch) {
        Start-Process -FilePath $venvPythonw -ArgumentList ('"' + (Join-Path $PSScriptRoot 'manager_launcher.py') + '"') -WorkingDirectory $PSScriptRoot -WindowStyle Normal
    }
    exit 0
} catch {
    Write-Host ''
    Write-Host ('Setup failed: ' + $_.Exception.Message) -ForegroundColor Red
    Write-Host 'Fix the reported problem, then rerun Setup.ps1. The editor was not launched.'
    exit 1
}
