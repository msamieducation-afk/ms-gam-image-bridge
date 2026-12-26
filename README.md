# MS GAM Image Bridge

Lets **Claude Code** (and Google Antigravity) make images through your own signed-in **Gemini** or **ChatGPT** browser, and saves them straight into a folder. No API key needed. Windows.

You give Claude a list of prompts. The tool opens a visible browser window, types each prompt, waits for the picture, clicks the site's Download button and saves the file.

## Read this first

- This automates the normal Gemini and ChatGPT websites. They have no official automation interface for personal accounts, and **their terms may not allow it**. Your account could be limited. You use it at your own risk.
- If you need something officially supported, switch the provider to **Official API** in the desktop app and use your own API key.
- It does not solve CAPTCHAs, hide that the browser is automated, or get around usage limits. A site may therefore refuse sign-in.
- The websites change. When a button moves, the selectors in `ms_gam_bridge/providers/browser_manager.py` need an update.
- This is an independent project, not made or endorsed by Anthropic, Google or OpenAI.

## Install

Needs Python 3.12+ and Chrome or Edge.

```powershell
git clone https://github.com/msamieducation-afk/ms-gam-image-bridge.git
cd ms-gam-image-bridge
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe imagegen.py --login
```

Sign in yourself in the window that opens, then close it. The sign-in stays in a separate browser profile on your PC.

## Three ways to use it

### 1. Command line

```powershell
.\.venv\Scripts\python.exe imagegen.py prompts.txt --out "D:\images" --prefix scene
```

`prompts.txt` holds one prompt per line. Files are saved as `scene_001.jpg`, `scene_002.jpg` and so on. Run it again to continue: finished files are skipped. Add `--provider chatgpt` to use ChatGPT.

### 2. MCP server for Claude Code

```powershell
claude mcp add ms-gam-image-bridge -- "<REPO>\.venv\Scripts\python.exe" "<REPO>\mcp_stdio_main.py"
```

Then ask Claude for images. Main tools: `generate_images`, `get_job_status`, `cancel_job`, `open_login_browser`.

**These direct tools run without an approval click** and write to the folder the agent chooses. Keep Claude's own permission prompts on if you want to check each call.

### 3. Desktop app with an approval queue

```powershell
.\.venv\Scripts\python.exe main.py
```

Requests sent with `submit_image_request` wait in the app until you approve, edit or reject them, and can only be saved in folders you approved. Gemini and ChatGPT can also run through their official APIs here.

### Claude skill

Copy `skill/bulk-image-gen` into `%USERPROFILE%\.claude\skills\` and replace `<REPO>` in `SKILL.md` with your folder.

## Where your data stays

| What | Where |
|---|---|
| Browser sign-in | `%LOCALAPPDATA%\MS_GAM_Image_Bridge\profiles` |
| Settings, history, logs | `%LOCALAPPDATA%\MS_GAM_Image_Bridge` |
| API keys | Windows Credential Manager |
| Local bridge token | Credential Manager, plus a `bridge.token` file only your Windows user can read |

The profile folder holds a live sign-in. **Never share it or commit it.** The local server listens on `127.0.0.1` only by default and needs a token.

## Build and test

See [INSTALL.md](INSTALL.md) for the EXE and installer. Tests: `.\.venv\Scripts\python.exe -m pytest`.

## License

[MIT](LICENSE)
