# Installation & Build Guide — MS GAM Image Generator Bridge

## Option 1: Install via Windows Installer (after building it)

1. Build the installer first (Option 3), then run `dist\installer\MS_GAM_Image_Generator_Bridge_Setup_1.0.0.exe`.
2. Follow the setup wizard to install to `%LOCALAPPDATA%\Programs\MS GAM Image Generator Bridge` (or Program Files) and create Desktop / Start Menu shortcuts.
3. Launch **MS GAM Image Generator Bridge** from your Windows Desktop or Start Menu (no terminal required).
4. In **3. Image Providers**:
   - Click **Open Sign-In Browser Profile** for Google Gemini and/or ChatGPT to sign into your accounts in the persistent browser window, **or** switch a provider to **Official API** and save your API key into Windows Credential Manager.
5. In **2. Agent Connections**:
   - Click **Register MCP in Claude Code** and/or **Register Stdio MCP in Antigravity**.
6. In **9. Settings**:
   - Add any project output folders (e.g., `D:\AI_DOCUMENTARY`) to **Approved Destination Folders**.

## Option 2: Run from Source (Developers)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Option 3: Build Standalone Windows EXEs & Installer

1. Build `MS_GAM_Image_Bridge.exe` and `ms-gam-mcp-stdio.exe` via PyInstaller:
   ```powershell
   .\scripts\build_exe.ps1
   ```
2. Build the Windows Setup Installer via Inno Setup 6 (`ISCC.exe`):
   ```powershell
   .\scripts\build_installer.ps1
   ```
   Output installer: `dist\installer\MS_GAM_Image_Generator_Bridge_Setup_1.0.0.exe`

## Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
