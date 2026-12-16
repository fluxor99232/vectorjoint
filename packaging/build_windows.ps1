# Build VectorJoint for Windows (64-bit):
#   dist\VectorJoint\                      the app folder (VectorJoint.exe, vectorjoint-cli.exe)
#   dist\VectorJoint-windows-x64.zip       the same, zipped: unpack anywhere and run
#   dist\VectorJoint-Setup.exe             an installer (Start menu, file types), if Inno Setup 6+ is installed
#
#   powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
#
# Needs nothing installed beforehand: it fetches `uv` (from astral.sh) if missing, which
# brings its own Python. Set $env:SKIP_TESTS = "1" to skip the self-test.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$Root = (Get-Location).Path
$Venv = Join-Path $Root "build\venv"
$Py = Join-Path $Venv "Scripts\python.exe"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Host "==> installing uv (Python package manager)"
    powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
}
uv venv --allow-existing --python 3.12 $Venv
if ($LASTEXITCODE) { throw "uv venv failed" }
uv pip install --python $Py -r requirements.txt pyinstaller pytest pillow
if ($LASTEXITCODE) { throw "installing the requirements failed" }

if (-not $env:SKIP_TESTS) {
    Write-Host "==> self-test"
    $env:QT_QPA_PLATFORM = "offscreen"
    & $Py -m pytest -q tests
    if ($LASTEXITCODE) { throw "tests failed" }
    Remove-Item Env:\QT_QPA_PLATFORM
}

Write-Host "==> app"
Remove-Item -Recurse -Force build\pyinstaller, dist\VectorJoint -ErrorAction SilentlyContinue
& (Join-Path $Venv "Scripts\pyinstaller.exe") --noconfirm --clean --workpath build\pyinstaller --distpath dist packaging\VectorJoint.spec
if ($LASTEXITCODE) { throw "pyinstaller failed" }

Write-Host "==> smoke test"
& dist\VectorJoint\vectorjoint-cli.exe examples\butt_box.step -o build\smoke\box_cut | Out-Null
if ($LASTEXITCODE -or -not (Test-Path build\smoke\box_cut_laser_*.svg)) { throw "the packaged command line didn't export" }
if (-not (Get-Content -Raw (Get-Item build\smoke\box_cut_laser_*.svg | Select-Object -First 1) | Select-String -Pattern 'id="ENGRAVE"[^>]*>\s*<path')) {
    throw "the packaged command line wrote no part names (fonts not found)"
}

Write-Host "==> zip"
$Zip = "dist\VectorJoint-windows-x64.zip"
Remove-Item $Zip -ErrorAction SilentlyContinue
Compress-Archive -Path dist\VectorJoint -DestinationPath $Zip

# Inno Setup 6 or newer, wherever it was installed (for all users or just for you)
$Iscc = @("${env:ProgramFiles(x86)}", "$env:ProgramFiles", "$env:LOCALAPPDATA\Programs") |
    Where-Object { $_ -and (Test-Path $_) } |
    ForEach-Object { Get-ChildItem -Path $_ -Filter "Inno Setup*" -Directory -ErrorAction SilentlyContinue } |
    Sort-Object Name -Descending |
    ForEach-Object { Join-Path $_.FullName "ISCC.exe" } |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $Iscc) { $Iscc = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source }
if ($Iscc) {
    Write-Host "==> installer"
    $Version = (& $Py -c "import vectorjoint; print(vectorjoint.__version__)").Trim()
    & $Iscc /Qp "/DVersion=$Version" "/DRoot=$Root" packaging\windows\VectorJoint.iss
    if ($LASTEXITCODE) { throw "the installer failed" }
    Write-Host "Done: dist\VectorJoint-Setup.exe, $Zip and dist\VectorJoint\"
} else {
    Write-Host "Done: $Zip and dist\VectorJoint\ (install Inno Setup for an installer: winget install JRSoftware.InnoSetup)"
}
Write-Host "Command line: dist\VectorJoint\vectorjoint-cli.exe design.step --watch"
