#!/usr/bin/env python3
"""Generate the site's Atom feed from reviewed guidance items and dataset releases.

Read-only by default; --apply writes feed.xml. An item with summary-pending is
never published. The feed carries source links and dates, not medical advice.
"""

from __future__ import annotations

import argparse
import html
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BERRIES = ROOT / "data" / "berries.json"
GUIDANCE = ROOT / "data" / "guidance.json"
OUTPUT = ROOT / "feed.xml"
ATOM = "http://www.w3.org/2005/Atom"
SITE_BASE = "https://github.com/baseline0/berries"


def text(tag: str, value: str) -> str:
    return f"<{tag}>{html.escape(value)}</{tag}>"


def build() -> str:
    import json

    berries = json.loads(BERRIES.read_text(encoding="utf-8"))
    guidance = json.loads(GUIDANCE.read_text(encoding="utf-8"))
    entries: list[dict] = []
    reviewed = [item for item in guidance["items"] if item["summaryStatus"] == "summary-reviewed"]
    for item in reviewed:
        entries.append(
            {
                "title": item["title"],
                "id": item["url"],
                "link": item["url"],
                "updated": item["published"],
                "summary": item["summary"],
            }
        )
    entries.append(
        {
            "title": f"Berry dataset {berries['meta']['datasetVersion']} published",
            "id": f"{SITE_BASE}/dataset/{berries['meta']['datasetVersion']}",
            "link": "/data-provenance.html",
            "updated": berries["meta"]["sourceRetrieved"] + "T00:00:00Z",
            "summary": (
                f"Curated {berries['meta']['recordCount']} raw, frozen, canned, dried and prepared berry "
                "records from USDA FoodData Central SR Legacy. Values are stored per 100 g; the page "
                "derives per-175 mL values from documented serving weights. No nutrition API is called on page load."
            ),
        }
    )
    entries.sort(key=lambda entry: entry["updated"], reverse=True)
    # Deterministic: the feed clock is the newest source date, not the build time.
    now = max(entry["updated"] for entry in entries)
    parts = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f'<feed xmlns="{ATOM}" xml:lang="en">',
        text("title", "Periodic Table of Berries — evidence and guidance updates"),
        text("id", f"{SITE_BASE}/feed.xml"),
        '<link rel="self" href="/feed.xml" />',
        text("updated", now),
        text("subtitle", "Dataset releases and Health Canada guidance items with human-written summaries."),
    ]
    for entry in entries:
        parts.extend(
            [
                "<entry>",
                text("title", entry["title"]),
                text("id", entry["id"]),
                f'<link href="{html.escape(entry["link"], quote=True)}" />',
                text("updated", entry["updated"]),
                text("summary", entry["summary"]),
                "</entry>",
            ]
        )
    parts.append("</feed>")
    # Validate well-formedness before writing anything.
    ET.fromstring("\n".join(parts))
    return "\n".join(parts) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write feed.xml (default: check only)")
    args = parser.parse_args()
    content = build()
    if args.apply:
        OUTPUT.write_text(content, encoding="utf-8")
        print(f"wrote {OUTPUT.relative_to(ROOT)}")
    elif not OUTPUT.exists():
        print(f"CHECK: {OUTPUT.relative_to(ROOT)} does not exist (run with --apply)")
    elif OUTPUT.read_text(encoding="utf-8") != content:
        print(f"CHECK FAILED: {OUTPUT.relative_to(ROOT)} is stale; run scripts/generate_feed.py --apply")
        raise SystemExit(1)
    else:
        print(f"CHECK OK: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
