---
name: nano-banana
description: Generate art for report pages (headers, chart background textures) with Gemini's Nano Banana 3 via scripts/gen_image.py. Use when asked for an image, banner, illustration or background for a report or the dashboard.
---

# Generating report art with Nano Banana 3

Paid Gemini API key in `.env` (`GEMINI_API_KEY`), billed per image:
about $0.034 at 1K, $0.05 at 2K, $0.11 at 4K. Never use the user's Gemini /
Antigravity subscription login for this (ToS risk to their Google account).

## Running it

```
uv run scripts/gen_image.py "<prompt>" --name <slug> --aspect 21:9 -n 2
uv run scripts/gen_image.py "<edit instruction>" --ref cache/images/<keeper>.png --name <slug>-v2
uv run scripts/gen_image.py --list-models
```

- Output goes to `cache/images/` (gitignored). Open every result with Read and
  judge it yourself before showing the user; only surface the good ones.
- Draft at 1K (default) with `-n 2`. Go to `--size 2K` only for the final.
- Aspect ratios: 1:1, 3:2, 2:3, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 1:4, 4:1, 1:8, 8:1.
- Model defaults to `gemini-nano-banana-3`; override with `--model` or
  `GEMINI_IMAGE_MODEL`. temperature/seed/topK are rejected by this model.
- Copy the chosen image into `reports/` (convert to WebP/JPEG first if large)
  and reference it from the page.

## Writing the prompt (Google's guide, condensed)

1. **Narrative, not keywords:** subject + action + setting + composition + style.
2. **Composition with intent:** say where the subject sits and where empty
   space must be ("serpent in the right half; left half dark mist, clear for a
   headline overlay").
3. **Name every light source** ("lit only by green venom glow and one shaft of
   moonlight"), otherwise the model adds generic studio light.
4. **Palette as hex codes.** Report pages use: ground `#0e1411`, surface
   `#151d18` / `#1b241d`, grid `#26312a`, accent lime `#a9c93c`, crit
   `#c93b3a`. Check the target page's CSS vars; light theme exists too.
5. **Positive framing** for the scene; negatives only for exclusions at the
   end: "No text, no logos, no watermark, no UI."
6. **Edits:** pass the keeper with `--ref`, change one thing per turn, and end
   with a keep clause: "Keep the composition, palette and lighting identical.
   Change nothing else." Branch from the approved image, don't chain edits.
7. Text in images: quote exact strings and name a web font, use 2K. Usually
   better to keep text in HTML instead.

## House rules for this site

- **Chart backgrounds must not imply data.** A generated arena is not the real
  arena: positions won't line up. Ask for flat, even light, very low contrast
  (details only ~1 step lighter than the ground colour), no focal objects, no
  hotspots. Make sure the chart's own marks stay readable on top of it.
- Headers: dark, desaturated, painterly; leave a calm area for the `<h1>`.
- No Blizzard logos, UI, or recreations of specific official artwork.
  Describe the creature generically (e.g. "colossal venomous serpent") rather
  than asking for a named in-game character.
