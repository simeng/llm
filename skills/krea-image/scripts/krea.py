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
  krea.py --style "Ghibli Style" --subject "a cat in a window" [--size 1024x1024] [--seed N] [--out PATH]

Prints:
  PROMPT=<the full prompt sent>
  IMAGE_PATH=<saved png>
or ERROR=<message> and exits non-zero.
"""
import argparse
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

SKILL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(SKILL_DIR, "assets", "styles.json")
TEMPLATE = "Style: {name}: {style}. Subject: {prompt}"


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
    subject = args.subject
    if not subject:
        print("ERROR=--subject is required")
        return 1
    prompt = build_prompt(style, subject)

    body = {"model": args.model, "prompt": prompt, "size": args.size}
    if args.seed is not None:
        body["seed"] = args.seed
    req = urllib.request.Request(
        args.base_url.rstrip("/") + "/v1/images/generations",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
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
    p.add_argument("--style", metavar="NAME", help="style name (exact, or unique substring)")
    p.add_argument("--subject", metavar="TEXT", help="what to depict")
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
    if not args.style and not args.subject:
        p.print_help()
        sys.exit(1)
    sys.exit(generate(args))


if __name__ == "__main__":
    main()