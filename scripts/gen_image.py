# /// script
# requires-python = ">=3.12"
# dependencies = ["google-genai", "python-dotenv"]
# ///
"""Generate images with Gemini (Nano Banana) for report art.

Dev-only tool, not used by the site. Deps are declared inline, so run it with
uv and it won't touch the project's own dependencies:

    uv run scripts/gen_image.py "prompt text" --name ulatek-header -n 3
    uv run scripts/gen_image.py --list-models

Reads GEMINI_API_KEY from the environment or from .env. Images land in
cache/images/ (gitignored); copy the keeper into reports/ by hand.
"""

import argparse
import os
import sys
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "cache" / "images"
DEFAULT_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-3")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("prompt", nargs="?")
    p.add_argument("--name", default="img", help="filename prefix")
    p.add_argument("-n", type=int, default=1, help="number of images")
    p.add_argument("--aspect", default="16:9", help="e.g. 16:9, 1:1, 21:9")
    p.add_argument("--size", default="1K", help="1K, 2K, 4K")
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--ref", action="append", default=[],
                   help="reference image path (repeatable)")
    p.add_argument("--list-models", action="store_true")
    args = p.parse_args()

    load_dotenv(ROOT / ".env")
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY not set (env or .env)", file=sys.stderr)
        return 1
    client = genai.Client()

    if args.list_models:
        for m in client.models.list():
            if "image" in m.name or "banana" in m.name:
                print(m.name)
        return 0
    if not args.prompt:
        p.error("prompt is required")

    contents: list = [args.prompt]
    for ref in args.ref:
        data = Path(ref).read_bytes()
        mime = "image/png" if ref.lower().endswith(".png") else "image/jpeg"
        contents.append(types.Part.from_bytes(data=data, mime_type=mime))

    config = types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=types.ImageConfig(aspect_ratio=args.aspect,
                                       image_size=args.size),
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for i in range(args.n):
        resp = client.models.generate_content(
            model=args.model, contents=contents, config=config)
        saved = False
        for part in resp.candidates[0].content.parts:
            if part.inline_data:
                path = OUT_DIR / f"{args.name}-{stamp}-{i + 1}.png"
                path.write_bytes(part.inline_data.data)
                print(path)
                saved = True
            elif part.text:
                print(f"[model text] {part.text}", file=sys.stderr)
        if not saved:
            print(f"no image returned for #{i + 1}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
