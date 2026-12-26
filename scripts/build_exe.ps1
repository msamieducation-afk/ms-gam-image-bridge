$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) {
        throw "Virtual environment python not found at $Python"
    }

    Write-Host "[1/3] Regenerating icons..."
    & $Python (Join-Path $Root "scripts\generate_icon.py")
    if ($LASTEXITCODE -ne 0) { throw "Icon generation failed." }

    Write-Host "[2/3] Cleaning previous dist/build..."
    Remove-Item -Recurse -Force (Join-Path $Root "build") -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force (Join-Path $Root "dist\MS_GAM_Image_Bridge") -ErrorAction SilentlyContinue

    Write-Host "[3/3] Running PyInstaller..."
    & $Python -m PyInstaller --noconfirm --clean (Join-Path $Root "ms_gam_bridge.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed." }

    $OutDir = Join-Path $Root "dist\MS_GAM_Image_Bridge"
    Write-Host "Build complete: $OutDir"
    Get-ChildItem $OutDir -Filter "*.exe" | Select-Object Name, Length
} finally {
    Pop-Location
}
