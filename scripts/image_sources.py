#!/usr/bin/env python3
"""Discover and prepare Creative Commons photos for the berry table.

The committed site never calls this script. It is the owner-run, network-backed preparation
tool for data/image-plan.json -> images/* + data/images.json. Run `candidates` to review
Commons search results, then curate the plan and run `prepare --apply` intentionally.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
API = "https://commons.wikimedia.org/w/api.php"
USER_AGENT = "berries-images/0.1 (https://github.com/baseline0/berries; static evidence table)"
THUMB_WIDTH = 480
MAX_IMAGE_BYTES = 2_000_000
ALLOWED_MIMES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
ALLOWED_LICENSE_IDS = {
    "cc-zero",
    "cc0",
    "cc-by-2.0",
    "cc-by-2.5",
    "cc-by-3.0",
    "cc-by-4.0",
    "cc-by-sa-2.0",
    "cc-by-sa-2.5",
    "cc-by-sa-3.0",
    "cc-by-sa-4.0",
}


class _TextExtractor(HTMLParser):
    """Turn Commons' HTML metadata values into plain text for attribution."""

    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"br", "p", "li", "div"}:
            self.parts.append(" ")


def clean_html(value: Any) -> str:
    """Strip tags, unescape entities and collapse whitespace in a metadata value."""
    if not value:
        return ""
    parser = _TextExtractor()
    parser.feed(str(value))
    parser.close()
    return re.sub(r"\s+", " ", html.unescape("".join(parser.parts))).strip()


def meta_value(extmetadata: dict[str, Any], key: str) -> str:
    return clean_html((extmetadata.get(key) or {}).get("value", ""))


def clean_artist(value: str) -> str:
    """Commons sometimes puts a licence boilerplate inside Artist; keep only the name."""
    text = clean_html(value)
    text = re.split(
        r"\s+(?:I'd appreciate|I would appreciate|This file is licensed|You are free|Under the following|https?://)",
        text,
        maxsplit=1,
    )[0]
    return text[:120].strip()


def normalize_license(value: str) -> str:
    """Normalize Commons license labels and ids to a small, reviewable allowlist."""
    text = clean_html(value).lower().replace("_", "-")
    text = re.sub(r"\s+", " ", text)
    if text in {"cc0", "cc zero", "cc-zero", "creative commons zero"}:
        return "cc-zero"
    match = re.fullmatch(r"cc\s*by\s*(?:-|and\s*)?(sa)\s*(\d(?:\.\d)?)", text)
    if match:
        return f"cc-by-sa-{match.group(2)}"
    match = re.fullmatch(r"cc\s*by\s*(\d(?:\.\d)?)", text)
    if match:
        return f"cc-by-{match.group(1)}"
    return text


def license_allowed(license_id: str, short_name: str = "") -> bool:
    return normalize_license(license_id) in ALLOWED_LICENSE_IDS or normalize_license(short_name) in ALLOWED_LICENSE_IDS


def normalize_license_url(value: str) -> str:
    """Use one canonical https Creative Commons URL for otherwise equivalent metadata."""
    url = clean_html(value).replace("http://creativecommons.org/", "https://creativecommons.org/")
    if url.endswith("/deed.en"):
        url = url[: -len("/deed.en")].rstrip("/") + "/"
    return url


def extension_for_mime(mime: str) -> str:
    return ALLOWED_MIMES.get(mime, "")


def api_get(params: dict[str, str]) -> dict[str, Any]:
    query = urllib.parse.urlencode({**params, "format": "json"})
    request = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def image_info(page: dict[str, Any]) -> dict[str, Any]:
    return (page.get("imageinfo") or [{}])[0]


def license_for(info: dict[str, Any]) -> tuple[str, str]:
    ext = info.get("extmetadata") or {}
    license_id = meta_value(ext, "License")
    short_name = meta_value(ext, "LicenseShortName")
    return short_name or license_id, meta_value(ext, "LicenseUrl")


def candidates(query: str, limit: int) -> list[dict[str, Any]]:
    payload = api_get(
        {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"filetype:bitmap {query}",
            "gsrnamespace": "6",
            "gsrlimit": str(limit),
            "prop": "imageinfo",
            "iiprop": "url|size|extmetadata|mime",
            "iiurlwidth": str(THUMB_WIDTH),
        }
    )
    pages = payload.get("query", {}).get("pages", {})
    rows = []
    for page in sorted(pages.values(), key=lambda item: item.get("index", 10_000)):
        info = image_info(page)
        ext = info.get("extmetadata") or {}
        short_name, license_url = license_for(info)
        license_id = meta_value(ext, "License")
        rows.append(
            {
                "title": page.get("title", ""),
                "license": short_name,
                "licenseAllowed": license_allowed(license_id, short_name),
                "licenseUrl": normalize_license_url(license_url),
                "mime": info.get("mime", ""),
                "artist": clean_artist(meta_value(ext, "Artist")),
                "description": meta_value(ext, "ImageDescription"),
                "page": info.get("descriptionurl", ""),
            }
        )
    return rows


def fetch_titles(titles: list[str]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for start in range(0, len(titles), 20):
        chunk = titles[start : start + 20]
        payload = api_get(
            {
                "action": "query",
                "titles": "|".join(chunk),
                "prop": "imageinfo",
                "iiprop": "url|size|extmetadata|mime",
                "iiurlwidth": str(THUMB_WIDTH),
            }
        )
        for page in payload.get("query", {}).get("pages", {}).values():
            if "missing" in page:
                continue
            found[page["title"]] = image_info(page)
    return found


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=30) as response:
        declared = response.headers.get("Content-Length")
        if declared and int(declared) > MAX_IMAGE_BYTES:
            raise ValueError(f"thumbnail is larger than {MAX_IMAGE_BYTES} bytes")
        payload = response.read(MAX_IMAGE_BYTES + 1)
    if not payload or len(payload) > MAX_IMAGE_BYTES:
        raise ValueError(f"thumbnail is empty or larger than {MAX_IMAGE_BYTES} bytes")
    return payload


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_records(plan: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, bytes], list[str]]:
    """Return prepared records, local bytes by relative path, and blocking errors."""
    errors: list[str] = []
    berry_ids = [berry["id"] for berry in load_json(ROOT / "data" / "berries.json")["berries"]]
    planned = plan.get("images", [])
    plan_ids = [item.get("berryId", "") for item in planned]
    if len(plan_ids) != len(set(plan_ids)):
        errors.append("image-plan: duplicate berryId")
    if set(plan_ids) != set(berry_ids):
        missing = sorted(set(berry_ids) - set(plan_ids))
        extra = sorted(set(plan_ids) - set(berry_ids))
        errors.append(f"image-plan: missing {missing}; unknown {extra}")
    for item in planned:
        for field in ("berryId", "file", "caption"):
            if not item.get(field):
                errors.append(f"image-plan: {item.get('berryId', '?')} missing {field}")
    if errors:
        return [], {}, errors

    infos = fetch_titles([item["file"] for item in planned])
    records: list[dict[str, Any]] = []
    blobs: dict[str, bytes] = {}
    retrieved = plan["meta"]["retrieved"]
    for item in planned:
        pid = item["berryId"]
        info = infos.get(item["file"])
        if info is None:
            errors.append(f"{pid}: Commons file not found: {item['file']}")
            continue
        ext = info.get("extmetadata") or {}
        short_name, license_url = license_for(info)
        license_id = meta_value(ext, "License")
        mime = info.get("mime", "")
        artist = clean_artist(meta_value(ext, "Artist"))
        if not license_allowed(license_id, short_name):
            errors.append(f"{pid}: license {short_name or license_id} is not allowed")
        canonical_url = normalize_license_url(license_url)
        if not canonical_url.startswith("https://creativecommons.org/"):
            errors.append(f"{pid}: license URL is missing or not Creative Commons")
        if not artist:
            errors.append(f"{pid}: Commons artist metadata is empty")
        suffix = extension_for_mime(mime)
        if not suffix:
            errors.append(f"{pid}: unsupported image MIME {mime}")
            continue
        thumb_url = info.get("thumburl")
        if not thumb_url:
            errors.append(f"{pid}: Commons did not return a thumbnail")
            continue
        try:
            payload = download(thumb_url)
        except Exception as exc:  # noqa: BLE001 - preparation tool reports all bad files together
            errors.append(f"{pid}: download failed: {exc}")
            continue
        path = f"images/{pid}.{suffix}"
        blobs[path] = payload
        records.append(
            {
                "berryId": pid,
                "caption": item["caption"].strip(),
                "file": path,
                "commonsTitle": info.get("title", item["file"]),
                "commonsPage": info.get("descriptionurl", ""),
                "originalUrl": info.get("url", ""),
                "sourceDescription": meta_value(ext, "ImageDescription"),
                "artist": artist,
                "credit": meta_value(ext, "Credit"),
                "license": short_name,
                "licenseUrl": normalize_license_url(license_url),
                "retrieved": retrieved,
                "sha256": hashlib.sha256(payload).hexdigest(),
                "mime": mime,
                "width": int(info.get("thumbwidth") or info.get("width") or 0),
                "height": int(info.get("thumbheight") or info.get("height") or 0),
            }
        )
    return records, blobs, errors


def prepare(plan_path: Path, apply: bool) -> int:
    plan = load_json(plan_path)
    records, blobs, errors = build_records(plan)
    if errors:
        print("IMAGE PREPARATION FAILED:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    output = {"meta": plan["meta"], "images": records}
    rendered = json.dumps(output, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    if not apply:
        print(f"DRY RUN: would write {len(records)} images and data/images.json")
        for record in records:
            print(f"  {record['berryId']}: {record['file']} · {record['license']} · {record['artist']}")
        return 0
    (ROOT / "images").mkdir(exist_ok=True)
    for path, payload in blobs.items():
        (ROOT / path).write_bytes(payload)
    (ROOT / "data" / "images.json").write_text(rendered, encoding="utf-8")
    print(f"PREPARED OK: {len(records)} images, {len(blobs)} local files, data/images.json")
    return 0


def cmd_candidates(args: argparse.Namespace) -> int:
    rows = candidates(args.query, args.limit)
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def cmd_prepare(args: argparse.Namespace) -> int:
    return prepare(ROOT / "data" / "image-plan.json", args.apply)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    search = sub.add_parser("candidates", help="print Commons search candidates as JSON")
    search.add_argument("--query", required=True)
    search.add_argument("--limit", type=int, default=8)
    search.set_defaults(func=cmd_candidates)
    prep = sub.add_parser("prepare", help="prepare local thumbnails and attribution JSON")
    prep.add_argument("--apply", action="store_true", help="write files; default is a dry run")
    prep.set_defaults(func=cmd_prepare)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
