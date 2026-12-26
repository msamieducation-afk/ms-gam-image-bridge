"""Bulk image generator: prompts.txt -> HD images in a folder, via your signed-in Gemini/ChatGPT browser.

Usage:
  python imagegen.py prompts.txt --out "D:\\images" [--provider gemini|chatgpt] [--prefix scene]
  python imagegen.py --login [--provider gemini]      # sign in once; login is remembered

prompts.txt: one prompt per line. Empty lines and lines starting with # are ignored.
Files are saved as <prefix>_001.jpg, _002 ... Already-existing files are skipped (safe to re-run).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ms_gam_bridge.core.config import ConfigManager  # noqa: E402
from ms_gam_bridge.providers.browser_manager import PersistentBrowserManager  # noqa: E402


def ext_of(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".png"


async def run(args: argparse.Namespace) -> int:
    bm = PersistentBrowserManager(ConfigManager())
    try:
        if args.login:
            await bm.open_or_focus(args.provider)
            print(f"Sign in to {args.provider} in the opened browser, then close it.")
            while bm.is_browser_open(args.provider):
                await asyncio.sleep(2)
            return 0

        lines = Path(args.prompts).read_text(encoding="utf-8").splitlines()
        prompts = [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        ok = 0
        for i, prompt in enumerate(prompts, 1):
            name = f"{args.prefix}_{i:03d}"
            if any(out.glob(name + ".*")):
                print(json.dumps({"n": i, "status": "skipped_exists"}), flush=True)
                ok += 1
                continue
            t0 = time.monotonic()
            for attempt in range(1, args.retries + 2):
                try:
                    data = await bm.auto_generate(args.provider, prompt, timeout_sec=args.timeout)
                    path = out / (name + ext_of(data))
                    path.write_bytes(data)
                    ok += 1
                    print(json.dumps({"n": i, "status": "done", "path": str(path),
                                      "sec": round(time.monotonic() - t0, 1)}), flush=True)
                    break
                except Exception as exc:
                    err = str(exc)[:200]
                    if attempt > args.retries:
                        print(json.dumps({"n": i, "status": "failed", "error": err}), flush=True)
                    else:
                        print(json.dumps({"n": i, "status": "retry", "attempt": attempt, "error": err}), flush=True)
                        await asyncio.sleep(15 * attempt)  # Gemini errors are often short overloads: back off, then retry in a new chat
        print(json.dumps({"summary": f"{ok}/{len(prompts)} saved", "folder": str(out)}), flush=True)
        return 0 if ok == len(prompts) else 1
    finally:
        await bm.shutdown()


def main() -> int:
    p = argparse.ArgumentParser(description="Bulk browser image generator")
    p.add_argument("prompts", nargs="?", help="txt file, one prompt per line")
    p.add_argument("--out", default="images", help="output folder")
    p.add_argument("--provider", default="gemini", choices=["gemini", "chatgpt"])
    p.add_argument("--prefix", default="image")
    p.add_argument("--retries", type=int, default=3)
    p.add_argument("--timeout", type=float, default=240)
    p.add_argument("--login", action="store_true")
    a = p.parse_args()
    if not a.login and not a.prompts:
        p.error("give a prompts.txt file or --login")
    return asyncio.run(run(a))


if __name__ == "__main__":
    sys.exit(main())
