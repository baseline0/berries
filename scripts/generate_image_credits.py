#!/usr/bin/env python3
"""Generate the static image credit page from committed attribution metadata.

Read-only by default; --apply writes image-credits.html. The page is generated so
the visible credits cannot drift from data/images.json.
"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "data" / "images.json"
OUTPUT = ROOT / "image-credits.html"


def esc(value: str) -> str:
    return html.escape(str(value), quote=True)


def build() -> str:
    images = json.loads(IMAGES.read_text(encoding="utf-8"))
    meta = images["meta"]
    berries = {berry["id"]: berry for berry in json.loads((ROOT / "data" / "berries.json").read_text(encoding="utf-8"))["berries"]}
    rows = []
    for image in images["images"]:
        pid = image["berryId"]
        name = berries[pid]["commonName"]
        credit = image.get("credit", "")
        credit_line = f" Credit: {esc(credit)}." if credit else ""
        description = image.get("sourceDescription", "")
        description_line = f" Commons description: {esc(description)}." if description else ""
        rows.append(
            "\n".join(
                [
                    "      <li class=\"credit-item\">",
                    f'        <img class="credit-thumb" src="{esc(image["file"])}" alt="" loading="lazy" width="72" height="72">',
                    "        <div>",
                    f'          <strong>{esc(name)}</strong> — {esc(image["caption"])}',
                    f'          <p>Photo: {esc(image["artist"])}.{credit_line} '
                    f'<a href="{esc(image["commonsPage"])}" rel="noopener noreferrer">Commons file</a> · '
                    f'<a href="{esc(image["licenseUrl"])}" rel="noopener noreferrer">{esc(image["license"])}</a> · '
                    f'retrieved {esc(image["retrieved"])}</p>',
                    f"          <p class=\"credit-note\">{esc(image['commonsTitle'])}{description_line}</p>",
                    "        </div>",
                    "      </li>",
                ]
            )
        )
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en">',
            "<head>",
            '  <meta charset="utf-8">',
            '  <meta name="viewport" content="width=device-width, initial-scale=1">',
            "  <title>Image credits — Periodic Table of Berries</title>",
            '  <link rel="stylesheet" href="styles.css">',
            "</head>",
            "<body>",
            '  <header class="masthead">',
            '    <p class="kicker">Version-controlled attribution</p>',
            "    <h1>Image credits</h1>",
            '    <p class="lede">Every thumbnail is a local copy of a Wikimedia Commons file. Each entry names the photographer, the Commons file page and the Creative Commons licence. The page makes no network image requests.</p>',
            '    <nav aria-label="Site"><a href="index.html">Table</a><a href="methodology.html">Method</a><a href="data-provenance.html">Data provenance</a><a href="feed.xml">Feed</a></nav>',
            "  </header>",
            '  <main class="prose">',
            "    <h2>Licence policy</h2>",
            f"    <p>{esc(meta['licensePolicy'])} Files were retrieved on {esc(meta['retrieved'])}. Attribution metadata is committed in <code>data/images.json</code> and checked against the local thumbnail digests by the build gate.</p>",
            "    <h2>All images</h2>",
            '    <ul class="credit-list">',
            *rows,
            "    </ul>",
            "  </main>",
            "</body>",
            "</html>",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write image-credits.html (default: check only)")
    args = parser.parse_args()
    content = build()
    if args.apply:
        OUTPUT.write_text(content, encoding="utf-8")
        print(f"wrote {OUTPUT.relative_to(ROOT)}")
    elif not OUTPUT.exists():
        print(f"CHECK: {OUTPUT.relative_to(ROOT)} does not exist (run with --apply)")
    elif OUTPUT.read_text(encoding="utf-8") != content:
        print(f"CHECK FAILED: {OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_image_credits.py --apply")
        raise SystemExit(1)
    else:
        print(f"CHECK OK: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
