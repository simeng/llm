#!/usr/bin/env python3
"""krea-image helper.

Builds a Clio-style prompt ("Style: <name>: <prose>. Subject: <subject>") and
generates an image through the local krea-2-turbo-iq8r model via llama-swap's
OpenAI images endpoint (POST /v1/images/generations).

The style catalog (assets/styles.json, 414 entries) is looked up locally so the
full prose never has to sit in a model context.

Usage:
  krea.py --list                      list every style name
  krea.py --search anime              search style names (case-insensitive)
  krea.py --examples anime            list matching styles with example image paths
  krea.py --style "Ghibli Style" --subject "a cat in a window" [--size 1024x1024] [--seed N] [--out PATH]
  krea.py --style X --image BASE.jpg [--image OTHER.png] [--subject "instruction"]
      (img2img, /v1/images/edits; with a reference the subject is optional and --subject
       becomes the edit instruction, e.g. "restyle in watercolor, keep the subject";
       match --size to the reference's aspect ratio or the model letterboxes the frame)

Prints:
  PROMPT=<the full prompt sent>
  IMAGE_PATH=<saved png>
or ERROR=<message> and exits non-zero.
"""
import argparse
import base64
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(SKILL_DIR, "assets", "styles.json")
EXAMPLES_DIR = os.path.join(SKILL_DIR, "assets", "examples")
EXAMPLES_INDEX = os.path.join(SKILL_DIR, "assets", "examples_index.json")
TEMPLATE = "Style: {name}: {style}. Subject: {prompt}"
EDIT_TEMPLATE = "Style: {name}: {style}. Instruction: {prompt}"
DEFAULT_EDIT_INSTRUCTION = ("restyle this picture in this style, keeping the subject, "
                            "pose and composition unchanged")
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp", ".gif": "image/gif"}


def load_styles():
    with open(CATALOG, encoding="utf-8") as f:
        return json.load(f)


def cmd_list():
    for s in load_styles():
        print(s["name"])


def cmd_search(q):
    q = q.lower()
    hits = [s for s in load_styles() if q in s["name"].lower()]
    if not hits:
        hits = [s for s in load_styles() if q in s["prompt"].lower()]
    if not hits:
        print(f"ERROR=no style matches {q!r}")
        return 1
    for s in hits:
        print(s["name"])
    return 0


def cmd_examples(q):
    """Print STYLE=<name>\tIMAGE_PATH=<example image> per matching style (empty q = all)."""
    with open(EXAMPLES_INDEX, encoding="utf-8") as f:
        index = json.load(f)
    ql = q.lower()
    hits = [s for s in load_styles() if s["name"] in index and (not q or ql in s["name"].lower())]
    if not hits:
        print(f"ERROR=no styles match {q!r}; use --search to find one")
        return 1
    missing = 0
    for s in hits:
        path = os.path.join(EXAMPLES_DIR, index[s["name"]])
        if not os.path.exists(path):
            missing += 1
            continue
        print(f"STYLE={s['name']}\tIMAGE_PATH={path}")
    if missing == len(hits):
        print("ERROR=example images missing on disk; re-fetch them from the upstream gallery")
        return 1
    return 0


def resolve_style(name):
    styles = load_styles()
    low = name.lower()
    exact = [s for s in styles if s["name"].lower() == low]
    if exact:
        return exact[0]
    ci = [s for s in styles if low in s["name"].lower()]
    if len(ci) == 1:
        return ci[0]
    if len(ci) > 1:
        print("ERROR=style is ambiguous, matches: " + ", ".join(s["name"] for s in ci))
        return None
    print(f"ERROR=no style matches {name!r}; use --search to find one")
    return None


def build_prompt(style, subject):
    if style:
        return TEMPLATE.format(name=style["name"], style=style["prompt"], prompt=subject)
    return subject


def generate(args):
    style = resolve_style(args.style) if args.style else None

    if args.image:
        # With reference pictures the image carries the subject, so the prompt is the edit
        # instruction. A long scene description here reads as a caption of the target and
        # anchors the output to a reproduction of the picture instead of the style.
        subject = args.subject or DEFAULT_EDIT_INSTRUCTION
        if style:
            prompt = EDIT_TEMPLATE.format(name=style["name"], style=style["prompt"], prompt=subject)
        else:
            prompt = subject
    else:
        if not args.subject:
            print("ERROR=--subject is required")
            return 1
        prompt = build_prompt(style, args.subject)

    if args.image:
        if len(args.image) > 2:
            print("ERROR=krea2 takes at most two reference pictures")
            return 1
        fields = {"model": args.model, "prompt": prompt, "size": args.size}
        if args.seed is not None:
            fields["seed"] = str(args.seed)
        try:
            files = []
            for p in args.image:
                mime = MIME.get(os.path.splitext(p)[1].lower())
                if not mime:
                    raise ValueError(f"unsupported image extension in {p!r}")
                with open(p, "rb") as f:
                    files.append((p, mime, f.read()))
        except (OSError, ValueError) as e:
            print(f"ERROR={e}")
            return 1
        # llama-swap wants OpenAI's multipart form on /v1/images/edits; radiance
        # reads the file parts as reference pictures and the rest as fields.
        boundary = "----krea" + os.urandom(8).hex()
        buf = io.BytesIO()
        for k, v in fields.items():
            buf.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
        key = "image" if len(files) == 1 else "image[]"
        for p, mime, data in files:
            buf.write(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"; "
                      f"filename=\"{os.path.basename(p)}\"\r\nContent-Type: {mime}\r\n\r\n".encode())
            buf.write(data)
            buf.write(b"\r\n")
        buf.write(f"--{boundary}--\r\n".encode())
        payload = buf.getvalue()
        ctype = f"multipart/form-data; boundary={boundary}"
    else:
        body = {"model": args.model, "prompt": prompt, "size": args.size}
        if args.seed is not None:
            body["seed"] = args.seed
        payload = json.dumps(body).encode()
        ctype = "application/json"

    endpoint = "/v1/images/edits" if args.image else "/v1/images/generations"
    req = urllib.request.Request(
        args.base_url.rstrip("/") + endpoint,
        data=payload,
        headers={"Content-Type": ctype},
        method="POST",
    )
    print(f"PROMPT={prompt}", flush=True)
    try:
        with urllib.request.urlopen(req, timeout=args.timeout) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        print(f"ERROR=HTTP {e.code}: {e.read().decode(errors='replace')[:500]}")
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"ERROR={type(e).__name__}: {e}")
        return 1

    if "error" in data:
        print("ERROR=" + json.dumps(data["error"])[:500])
        return 1
    items = data.get("data") or []
    if not items or "b64_json" not in items[0]:
        print("ERROR=unexpected response: " + json.dumps(data)[:300])
        return 1

    out = args.out or f"/tmp/krea-{time.strftime('%Y%m%d-%H%M%S')}.png"
    with open(out, "wb") as f:
        f.write(base64.b64decode(items[0]["b64_json"]))
    print(f"IMAGE_PATH={out}")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")

    p.add_argument("--list", action="store_true", help="list all style names")
    p.add_argument("--search", metavar="QUERY", help="search style names")
    p.add_argument("--examples", nargs="?", const="", default=None, metavar="QUERY",
                   help="list example image paths for styles matching QUERY (no query = all)")
    p.add_argument("--style", metavar="NAME", help="style name (exact, or unique substring)")
    p.add_argument("--subject", metavar="TEXT",
                   help="what to depict; with --image this is the optional edit instruction "
                        "(default: keep the subject, restyle it in the style)")
    p.add_argument("--image", action="append", metavar="PATH",
                   help="base/reference picture (repeatable, at most two); with it the request "
                        "goes to /v1/images/edits (img2img) instead of /v1/images/generations")
    p.add_argument("--size", default="1024x1024", help="WIDTHxHEIGHT (default 1024x1024)")
    p.add_argument("--seed", type=int, default=None, help="seed (default: model's choice)")
    p.add_argument("--out", metavar="PATH", help="output png path")
    p.add_argument("--model", default=os.environ.get("KREA_MODEL", "krea-2-turbo-iq8r"))
    p.add_argument("--base-url", default=os.environ.get("KREA_BASE_URL", "http://localhost:8080"))
    p.add_argument("--timeout", type=int, default=600, help="request timeout seconds (model load can be slow)")

    args = p.parse_args()
    if args.list:
        sys.exit(cmd_list())
    if args.search:
        sys.exit(cmd_search(args.search))
    if args.examples is not None:
        sys.exit(cmd_examples(args.examples))
    if not args.style and not args.subject:
        p.print_help()
        sys.exit(1)
    sys.exit(generate(args))


if __name__ == "__main__":
    main()