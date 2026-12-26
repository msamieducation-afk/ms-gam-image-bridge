$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $DistExe = Join-Path $Root "dist\MS_GAM_Image_Bridge\MS_GAM_Image_Bridge.exe"
    if (-not (Test-Path $DistExe)) {
        Write-Host "EXE not built yet; running build_exe.ps1 first..."
        & (Join-Path $Root "scripts\build_exe.ps1")
    }

    $Candidates = @(
        (Get-Command iscc -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        "C:\Program Files\Inno Setup 6\ISCC.exe",
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    ) | Where-Object { $_ -and (Test-Path $_) }

    $Iscc = $Candidates | Select-Object -First 1
    if (-not $Iscc) {
        throw "Inno Setup 6 compiler (ISCC.exe) not found. Install JRSoftware.InnoSetup."
    }

    Write-Host "Compiling installer with $Iscc..."
    & $Iscc (Join-Path $Root "installer\ms_gam_bridge.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup compilation failed." }

    $OutDir = Join-Path $Root "dist\installer"
    Get-ChildItem $OutDir -Filter "*.exe" | Select-Object FullName, Length
} finally {
    Pop-Location
}
