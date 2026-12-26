---
name: bulk-image-gen
description: Generate AI images (single or bulk) from prompts through the user's own signed-in Gemini or ChatGPT browser and save them into a folder. No API key. Use when the user asks to make images, thumbnails or scene pictures for a script.
---

# Bulk image generation

Replace `<REPO>` with the folder this repo was cloned into.

1. Write one detailed prompt per line in `prompts.txt`. Blank lines and `#` comments are skipped. Say "16:9 widescreen" or "9:16 vertical" in each prompt.
2. Run:
   ```
   "<REPO>\.venv\Scripts\python.exe" "<REPO>\imagegen.py" "<folder>\prompts.txt" --out "<folder>" --prefix scene
   ```
   Options: `--provider chatgpt`, `--retries 1`, `--timeout 240`. Files that already exist are skipped.
3. Open a few results and check them.

If it says "Not signed in", run it with `--login` and ask the user to sign in themselves, then close the browser.
Never type the user's password, solve a CAPTCHA or work around a usage limit. If a limit appears, tell the user.
