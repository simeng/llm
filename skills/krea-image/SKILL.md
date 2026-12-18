---
name: krea-image
description: Generate images with the local Krea 2 Turbo model (krea-2-turbo-iq8r) using the Clio style catalog (414 named styles with full prose prompts). Use when the user asks to create, generate, or draw an image/picture/art, mentions Krea, or asks to browse or pick a visual style.
---

# Krea image generation

Generate pictures with the local `krea-2-turbo-iq8r` model through llama-swap
(`POST /v1/images/generations`), styled with the Clio style catalog bundled in
`assets/styles.json` (414 styles; each has a `name` and a long `prompt` prose).

The helper is `scripts/krea.py` (run it with `python3`, relative to this skill dir).
It builds the prompt as `Style: <name>: <prose>. Subject: <subject>` and saves a PNG.

## Workflow

1. **Pick a style.** List or search the catalog — never paste the whole catalog into context:
   - `python3 scripts/krea.py --list` (all 414 names)
   - `python3 scripts/krea.py --search <query>` (name match, falls back to prose match)
   Offer the user a short list of matches and let them choose. If they name a style,
   `--style` resolves it (exact, or unique substring; ambiguous names are reported).
2. **Get a subject.** Ask what to depict if the user didn't say. Compose a clear subject phrase.
3. **Generate:**
   ```sh
   python3 scripts/krea.py --style "<style name>" --subject "<subject>" [--size 1024x1024] [--seed N] [--out PATH]
   ```
   It prints `PROMPT=...` (the full prompt used) and `IMAGE_PATH=<png>`, or `ERROR=...`.
4. **ALWAYS show the result inline.** After a successful generation, display the image in the
   terminal with codemode — this is mandatory, every time, not optional:
   ```js
   const img = await tools.read({ path: "<IMAGE_PATH>" });
   image(img);
   ```
   (Run this via the `codemode` tool. `tools.read` on the PNG returns an image block that the
   TUI renders inline when the terminal supports the Kitty graphics protocol.)

## Notes

- Single-GPU box: the first request loads the 16.4 GiB Krea model and llama-swap will evict the
  currently loaded model. Warn the user before the first generation in a session if another model
  is active. Generation can take a while on cold load (the helper allows a 600 s timeout).
- The style prose is the "what type of prompt" guidance for each style; it is inserted verbatim,
  so trust the catalog text rather than paraphrasing it.
- Override endpoint/model with `--base-url` / `--model` or `KREA_BASE_URL` / `KREA_MODEL` env vars.
- Style catalog source: Clio-Apps style preview (lumenastrum.github.io/clio-style-preview).