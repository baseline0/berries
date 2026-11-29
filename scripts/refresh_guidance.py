#!/usr/bin/env python3
"""Match the Health Canada Food and Nutrition Atom feed to this site's terms.

Read-only by default. --apply writes data/guidance.json. --fetch --apply replaces
the version-controlled feed snapshot first; --fetch alone only previews it.
Human-written summaries come from data/guidance-summaries.json; unmatched or
unreviewed items are recorded with an explicit status and never given invented text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "hc-feed-snapshot.xml"
TERMS = ROOT / "data" / "guidance-terms.json"
SUMMARIES = ROOT / "data" / "guidance-summaries.json"
OUTPUT = ROOT / "data" / "guidance.json"
ATOM = {"a": "http://www.w3.org/2005/Atom"}


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def canonical_bytes(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode("utf-8")


def contains(text: str, term: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text, flags=re.IGNORECASE) is not None


def parse_entries(xml_bytes: bytes) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    entries = []
    for node in root.findall("a:entry", ATOM):
        def text(tag: str) -> str:
            child = node.find("a:" + tag, ATOM)
            return "".join(child.itertext()).strip() if child is not None else ""

        link = node.find("a:link", ATOM)
        entries.append(
            {
                "title": text("title"),
                "url": link.attrib.get("href", "") if link is not None else "",
                "sourceId": text("id"),
                "published": text("published") or text("updated"),
                "updated": text("updated"),
                "sourceSummary": text("summary"),
            }
        )
    return entries


def build(xml_bytes: bytes, fetched_from: str | None = None) -> dict:
    terms = load_json(TERMS)
    human = load_json(SUMMARIES)["summaries"]
    entries = parse_entries(xml_bytes)
    matched = []
    for entry in entries:
        haystack = f"{entry['title']} {entry['sourceSummary']}"
        required = [t for t in terms["requiredAny"] if contains(haystack, t)]
        excluded = [t for t in terms["excludedAny"] if contains(haystack, t)]
        optional = [t for t in terms["optionalAny"] if contains(haystack, t)]
        score = len(required) + len(optional)
        if not required or excluded or score < terms["minScore"]:
            continue
        review = human.get(entry["url"])
        status = "summary-reviewed" if review and all(review.get(k) for k in ("summary", "reviewed_by", "reviewed_date")) else "summary-pending"
        matched.append(
            {
                "title": entry["title"],
                "url": entry["url"],
                "published": entry["published"],
                "updated": entry["updated"],
                "sourceSummary": entry["sourceSummary"],
                "matchedRequiredTerms": required,
                "matchedOptionalTerms": optional,
                "matchedExcludedTerms": excluded,
                "score": score,
                "summary": review["summary"] if status == "summary-reviewed" else "",
                "reviewedBy": review["reviewed_by"] if status == "summary-reviewed" else "",
                "reviewedDate": review["reviewed_date"] if status == "summary-reviewed" else "",
                "summaryStatus": status,
            }
        )
    matched.sort(key=lambda item: (item["published"], item["url"]), reverse=True)
    return {
        "meta": {
            "feedUrl": terms["feedUrl"],
            "sourceSnapshot": "data/hc-feed-snapshot.xml",
            "sourceSnapshotSha256": hashlib.sha256(xml_bytes).hexdigest(),
            "fetchedFrom": fetched_from or terms["feedUrl"],
            "matcher": "data/guidance-terms.json",
            "summaries": "data/guidance-summaries.json",
            "note": "Matching is discovery, not endorsement. Only items with reviewed summaries are published in feed.xml.",
        },
        "items": matched,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write derived files (default: check only)")
    parser.add_argument("--fetch", action="store_true", help="download the feed before matching (network read)")
    args = parser.parse_args()

    xml_bytes = SNAPSHOT.read_bytes()
    fetched_from = None
    if args.fetch:
        url = load_json(TERMS)["feedUrl"]
        print(f"fetch preview: GET {url} (writes data/hc-feed-snapshot.xml only with --apply)")
        if args.apply:
            with urllib.request.urlopen(url, timeout=30) as response:
                xml_bytes = response.read()
            SNAPSHOT.write_bytes(xml_bytes)
            fetched_from = url

    data = build(xml_bytes, fetched_from)
    content = canonical_bytes(data)
    reviewed = sum(1 for item in data["items"] if item["summaryStatus"] == "summary-reviewed")
    if args.apply:
        OUTPUT.write_bytes(content)
        print(f"wrote {OUTPUT.relative_to(ROOT)}: {len(data['items'])} matched, {reviewed} reviewed summaries")
    elif not OUTPUT.exists():
        print(f"CHECK: {OUTPUT.relative_to(ROOT)} does not exist (run with --apply)")
    elif OUTPUT.read_bytes() != content:
        print(f"CHECK FAILED: {OUTPUT.relative_to(ROOT)} is stale; run scripts/refresh_guidance.py --apply")
        raise SystemExit(1)
    else:
        print(f"CHECK OK: {OUTPUT.relative_to(ROOT)} matches feed snapshot and matcher ({len(data['items'])} matched, {reviewed} reviewed)")


if __name__ == "__main__":
    main()
