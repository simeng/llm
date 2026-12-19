---
name: krea-image
description: Generate images with the local Krea 2 Turbo model (krea-2-turbo-iq8r) using the Clio style catalog (414 named styles with full prose prompts). Use when the user asks to create, generate, or draw an image/picture/art, mentions Krea, or asks to browse or pick a visual style — including showing example images of styles.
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
   To restyle an existing picture (img2img), add `--image <path>` (repeatable, at most two);
   the request then goes to `/v1/images/edits`. There the reference picture carries the subject,
   so `--subject` is optional and acts as the *edit instruction* (default: keep the subject and
   pose, restyle it). Do not pass a long scene description with a reference: it reads as a
   caption of the target and anchors the output to a reproduction of the picture instead of the
   style. Match `--size` to the reference's aspect ratio (4:3 photo → `--size 1024x768`),
   otherwise the model letterboxes the picture inside the frame with grey bands. Do not damp
   reference influence (`ref_boost` < 1): on the turbo container it ghosted duplicate heads.
   Strong restyles work better without a reference at all — the reference path preserves
   likeness but only applies a light style layer, and it anchors the camera: even an explicit
   "change the projection to isometric" instruction is ignored when a picture is attached
   (tested five ways). Viewpoint/projection changes need text-only generations. If the server answers 501 ("makes images
   from text only"), the served container was converted without the reference encoder — see Notes.
4. **ALWAYS show the result inline.** After a successful generation, display the image in the
   terminal with codemode — this is mandatory, every time, not optional:
   ```js
   const img = await tools.read({ path: "<IMAGE_PATH>" });
   image(img);
   ```
   (Run this via the `codemode` tool. `tools.read` on the PNG returns an image block that the
   TUI renders inline when the terminal supports the Kitty graphics protocol.)
5. **Show style examples as small labeled previews.** When the user asks to see example images of
   styles ("show me examples of X", "what does Y look like?"):
   - Run `python3 scripts/krea.py --examples <query>` — it prints one
     `STYLE=<name>\tIMAGE_PATH=<path>` line per matching style (name match; no query lists all
     414).
   - Prefer the `show_previews` tool (image-previews extension): pass `items` of
     `{label: <style name>, path: <IMAGE_PATH>}` (no explicit `widthCells` — the default is
     20 cells ≈ 200px) — every style then renders as a compact ~200px thumbnail with its name
     as a bold label directly above it. Raise `widthCells` (e.g. 40) for a closer look at one style.
   - Fallback when `show_previews` is unavailable: codemode, emitting `text("**<name>**")` and
     then `image(tools.read(IMAGE_PATH))` per match — name above preview, never unlabeled.
   - Cap previews per reply (≤ ~12) so it stays readable; offer to show more.

## Notes

- Single-GPU box: the first request loads the 16.4 GiB Krea model and llama-swap will evict the
  currently loaded model. Warn the user before the first generation in a session if another model
  is active. Generation can take a while on cold load (the helper allows a 600 s timeout).
- The style prose is the "what type of prompt" guidance for each style; it is inserted verbatim,
  so trust the catalog text rather than paraphrasing it.
- Override endpoint/model with `--base-url` / `--model` or `KREA_BASE_URL` / `KREA_MODEL` env vars.
- Style catalog source: Clio-Apps style preview (lumenastrum.github.io/clio-style-preview).
- Base-image (`--image`, `/v1/images/edits`) needs a container converted with
  `--set pipeline.krea_reference_encoder=1` (radiance docs, ARCHITECTURES.md "Krea 2 Instruction
  Editing & Outfill"): that declares the Qwen3VL vision tower and enables up to two reference
  pictures. A text-only conversion answers 501 on edits. At serve time `--mm-max-patches auto`
  picks the tower up once the container carries one; `--image-gen-max-refs` bounds the count.
- Every style also has a local example image in `assets/examples/` (414 JPEG thumbs, ~22 MB),
  indexed by style name in `assets/examples_index.json`; `krea.py --examples` reads that index.
  All examples were rendered from the same fixed test subject, so visible differences are purely
  stylistic. Compact labeled rendering is done by the `show_previews` tool of the image-previews
  pi extension (`~/.pi/agent/extensions/image-previews/`), which draws images at any cell width
  instead of the global inline-image width.