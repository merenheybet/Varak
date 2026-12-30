# Sets up OCRLLM on Windows. Run it once, in the folder that contains "backend":
#   powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
if (-not (Test-Path "$root\backend")) { $root = Split-Path $PSScriptRoot }
if (-not (Test-Path "$root\backend\pyproject.toml")) { throw 'The folder "backend" was not found next to this script.' }

function Find-Python {
    foreach ($version in '3.13', '3.12', '3.14') {
        try {
            $path = & py "-$version" -c 'import sys; print(sys.executable)' 2>$null
            if ($LASTEXITCODE -eq 0 -and $path) { return $path.Trim() }
        } catch { }
    }
    foreach ($name in 'python', 'python3') {
        try {
            $path = & $name -c 'import sys; print(sys.executable if (3, 12) <= sys.version_info[:2] <= (3, 14) else "")' 2>$null
            if ($LASTEXITCODE -eq 0 -and $path) { return $path.Trim() }
        } catch { }
    }
}

$python = Find-Python
if (-not $python) {
    Write-Host 'Python 3.12, 3.13 or 3.14 is needed. Install it, for example with:' -ForegroundColor Yellow
    Write-Host '  winget install Python.Python.3.13'
    Write-Host 'Then open a new window and run this script again.'
    exit 1
}
Write-Host "Using $python"

$venv = "$root\backend\.venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) {
    & $python -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'The Python environment could not be made.' }
}
& "$venv\Scripts\python.exe" -m pip install --upgrade --disable-pip-version-check -e "$root\backend"
if ($LASTEXITCODE -ne 0) { throw 'The packages could not be installed.' }
& "$venv\Scripts\python.exe" -c 'import ocrllm.api; print("The backend works.")'
if ($LASTEXITCODE -ne 0) { throw 'The backend cannot be loaded. The message above tells why.' }

if (-not (Get-Command llama-server -ErrorAction SilentlyContinue)) {
    Write-Host ''
    Write-Host 'llama-server is missing. Without it, clear print in most languages can be read,' -ForegroundColor Yellow
    Write-Host 'but not Arabic, handwriting or the Accurate mode, and there is no chat. Install it with:'
    Write-Host '  winget install ggml.llamacpp'
    Write-Host 'Then sign out and in again. You can also use another computer, see Settings in the app.'
}

$app = "$root\app\OCRLLM.exe"
if (Test-Path $app) {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\OCRLLM.lnk")
    $link.TargetPath = $app
    $link.WorkingDirectory = $root
    $link.Save()
    Write-Host ''
    Write-Host 'Done. Start OCRLLM with the new icon on the desktop.' -ForegroundColor Green
} else { Write-Host 'Done. Build the app with desktop/windows/build.sh.' -ForegroundColor Green }
