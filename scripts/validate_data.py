#!/usr/bin/env python3
"""Build-time validation for the berry dataset, guidance monitor and feed.

Checks schema shape, source identity, serving basis, required nutrients, plausible
values, duplicates, derivation agreement with the FDC snapshot, and unsupported
health-claim phrases. Nothing here fetches the network.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

try:
    import jsonschema
except ImportError:  # pragma: no cover - gate dependency documented in README
    print("validate_data: jsonschema is required (pip install jsonschema)", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = [
    "anemia",
    "anaemia",
    "lowers cholesterol",
    "lower cholesterol",
    "cures",
    "prevents disease",
    "heart healthy",
    "good for",
    "detox",
    "superfood",
]

NUTRIENT_NUMBERS = {
    "energyKcal": "208",
    "protein": "203",
    "fiber": "291",
    "calcium": "301",
    "iron": "303",
    "magnesium": "304",
    "phosphorus": "305",
    "potassium": "306",
    "sodium": "307",
    "zinc": "309",
    "folateDfe": "435",
    "vitaminC": "401",
}

ALLOWED_IMAGE_LICENSES = {
    "CC0",
    "CC BY 2.0",
    "CC BY 2.5",
    "CC BY 3.0",
    "CC BY 4.0",
    "CC BY-SA 2.0",
    "CC BY-SA 2.5",
    "CC BY-SA 3.0",
    "CC BY-SA 4.0",
}

MIME_MAGIC = {
    "image/jpeg": lambda head: head.startswith(b"\xff\xd8\xff"),
    "image/png": lambda head: head.startswith(b"\x89PNG\r\n\x1a\n"),
    "image/webp": lambda head: head.startswith(b"RIFF") and head[8:12] == b"WEBP",
}


def expected_license_url(license_label: str) -> str:
    if license_label == "CC0":
        return "https://creativecommons.org/publicdomain/zero/1.0/"
    match = re.fullmatch(r"CC BY(?:-SA)? (\d+(?:\.\d+)?)", license_label)
    if not match:
        return ""
    suffix = "by-sa" if "-SA" in license_label else "by"
    return f"https://creativecommons.org/licenses/{suffix}/{match.group(1)}/"


def sniff_mime(path: Path) -> str:
    head = path.read_bytes()[:32]
    for mime, predicate in MIME_MAGIC.items():
        if predicate(head):
            return mime
    return ""


def round_half_up(value: float, digits: int = 1) -> float:
    return float(Decimal(str(value)).quantize(Decimal("1").scaleb(-digits), rounding=ROUND_HALF_UP))


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def errors_from_claims(text: str, where: str) -> list[str]:
    lowered = text.lower()
    return [f"{where}: unsupported phrase '{phrase}'" for phrase in FORBIDDEN if phrase in lowered]


def validate_images(errors: list[str], berry_ids: list[str]) -> None:
    plan = load(ROOT / "data" / "image-plan.json")
    images = load(ROOT / "data" / "images.json")
    plan_schema = load(ROOT / "data" / "schemas" / "image-plan.schema.json")
    images_schema = load(ROOT / "data" / "schemas" / "images.schema.json")
    for validator, payload, name in (
        (jsonschema.Draft7Validator(plan_schema), plan, "image-plan.json"),
        (jsonschema.Draft7Validator(images_schema), images, "images.json"),
    ):
        for issue in validator.iter_errors(payload):
            errors.append(f"{name}: {issue.json_path}: {issue.message}")

    plan_items = plan.get("images", [])
    image_items = images.get("images", [])
    for name, items in (("image-plan.json", plan_items), ("images.json", image_items)):
        ids = [item.get("berryId", "") for item in items]
        if len(ids) != len(set(ids)):
            errors.append(f"{name}: duplicate berryId")
        if set(ids) != set(berry_ids):
            errors.append(f"{name}: berryId set does not match berries.json")

    plan_by_id = {item.get("berryId"): item for item in plan_items}
    for image in image_items:
        pid = image.get("berryId", "?")
        planned = plan_by_id.get(pid)
        if planned:
            if planned.get("file") != image.get("commonsTitle"):
                errors.append(f"{pid}: prepared Commons title differs from image-plan.json")
            if planned.get("caption") != image.get("caption"):
                errors.append(f"{pid}: prepared caption differs from image-plan.json")
        license_label = image.get("license", "")
        if license_label not in ALLOWED_IMAGE_LICENSES:
            errors.append(f"{pid}: image license {license_label!r} is not allowed")
        expected_url = expected_license_url(license_label)
        if expected_url and image.get("licenseUrl", "").rstrip("/") != expected_url.rstrip("/"):
            errors.append(f"{pid}: license URL does not match {license_label}")
        if not image.get("artist"):
            errors.append(f"{pid}: image artist is empty")
        if image.get("retrieved") != plan.get("meta", {}).get("retrieved"):
            errors.append(f"{pid}: image retrieval date differs from the plan")
        errors.extend(errors_from_claims(image.get("caption", ""), f"{pid}.caption"))
        errors.extend(errors_from_claims(image.get("sourceDescription", ""), f"{pid}.sourceDescription"))

        path = ROOT / image.get("file", "")
        if not path.is_file():
            errors.append(f"{pid}: local image file is missing: {image.get('file')}")
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != image.get("sha256"):
            errors.append(f"{pid}: local image SHA-256 differs from images.json")
        actual_mime = sniff_mime(path)
        if actual_mime != image.get("mime"):
            errors.append(f"{pid}: local image bytes are {actual_mime or 'unknown'}, not {image.get('mime')}")
        suffix = Path(image.get("file", "")).suffix.lower()
        expected_suffix = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}.get(actual_mime)
        if expected_suffix and suffix != expected_suffix:
            errors.append(f"{pid}: image extension does not match its bytes")


def validate() -> list[str]:
    errors: list[str] = []
    berries = load(ROOT / "data" / "berries.json")
    snapshot = load(ROOT / "data" / "fdc-snapshot.json")
    sources = load(ROOT / "data" / "sources.json")
    guidance = load(ROOT / "data" / "guidance.json")
    terms = load(ROOT / "data" / "guidance-terms.json")
    berry_schema = load(ROOT / "data" / "schemas" / "berry.schema.json")
    guidance_schema = load(ROOT / "data" / "schemas" / "guidance.schema.json")

    for validator, payload, name in (
        (jsonschema.Draft7Validator(berry_schema), berries, "berries.json"),
        (jsonschema.Draft7Validator(guidance_schema), guidance, "guidance.json"),
    ):
        for issue in validator.iter_errors(payload):
            errors.append(f"{name}: {issue.json_path}: {issue.message}")

    source_ids = {source["id"] for source in sources["sources"]}
    for source in sources["sources"]:
        for key in ("title", "publisher", "url", "retrieved", "use"):
            if not source.get(key):
                errors.append(f"sources.json: {source.get('id', '?')} missing {key}")
        if not source.get("url", "").startswith("https://"):
            errors.append(f"sources.json: {source.get('id')} URL is not https")
    if terms["sourceId"] not in source_ids:
        errors.append("guidance-terms.json: sourceId is not in sources.json")

    snapshot_digest = hashlib.sha256((ROOT / "data" / "fdc-snapshot.json").read_bytes()).hexdigest()
    if berries["meta"]["sourceSnapshotSha256"] != snapshot_digest:
        errors.append("berries.json: source snapshot digest mismatch")
    records = {record["fdcId"]: record for record in snapshot["foodRecords"]}
    if len(records) != len(snapshot["foodRecords"]):
        errors.append("fdc-snapshot.json: duplicate FDC IDs")

    ids: set[str] = set()
    symbols: set[str] = set()
    columns = {column["id"] for column in berries["columns"]}
    for berry in berries["berries"]:
        pid = berry["id"]
        if pid in ids:
            errors.append(f"{pid}: duplicate id")
        ids.add(pid)
        if berry["map"]["symbol"] in symbols:
            errors.append(f"{pid}: duplicate map symbol")
        symbols.add(berry["map"]["symbol"])
        if berry["map"]["group"] not in berries["groups"]:
            errors.append(f"{pid}: map group not declared")
        if berry["map"]["column"] not in columns:
            errors.append(f"{pid}: map column not declared")
        if f"({berry['scientificName']})" not in berry["map"]["why"] and berry["scientificName"] not in berry["map"]["why"]:
            errors.append(f"{pid}: why-position does not name the scientific name")
        if not re.match(r"^https://api\.nal\.usda\.gov/fdc/v1/food/\d+\?api_key=DEMO_KEY$", berry["quality"]["sourceUrl"]):
            errors.append(f"{pid}: correction link source is not an FDC URL")
        for field in ("commonName", "preparation", "form", "sourceDescription", "map"):
            errors.extend(errors_from_claims(json.dumps(berry[field], ensure_ascii=False), f"{pid}.{field}"))

        record = records.get(berry["source"]["fdcId"])
        if record is None:
            errors.append(f"{pid}: FDC ID absent from source snapshot")
            continue
        nutrients = {n["number"]: n["amount"] for n in record["foodNutrients"]}
        for key, number in NUTRIENT_NUMBERS.items():
            expected = nutrients.get(number)
            actual = berry["nutrition"].get(key)
            if expected is None or actual is None or abs(float(expected) - float(actual)) > 1e-9:
                errors.append(f"{pid}: {key} does not match the FDC snapshot")
        if record["description"] != berry["sourceDescription"]:
            errors.append(f"{pid}: source description changed")
        description = record["description"].lower()
        if not re.search(r"berr(y|ies)|currant|cranberry|boysenberry|loganberry|gooseberry|mulberry|pie filling", description):
            errors.append(f"{pid}: source record is not a berry or berry product")
        if berry["category"] != ("berry-product" if berry["form"] in {"prepared product", "juice"} else "berry"):
            errors.append(f"{pid}: category does not match the declared form")
        cups = [p["gramWeight"] for p in record["foodPortions"] if "cup" in (p["measure"] or "").lower()]
        if not cups or abs(round_half_up(cups[0] * 0.75, 1) - berry["serving"]["grams"]) > 1e-9:
            errors.append(f"{pid}: serving grams do not derive from the USDA 1-cup portion")
        if berry["serving"]["basis"] != "derived" or berry["serving"]["volumeMl"] != 175:
            errors.append(f"{pid}: serving basis is not the documented 175 mL derivation")
        reference = berry["serving"].get("hcReference")
        if reference:
            scaled = round_half_up(reference["grams"] * 175 / 125, 1)
            if abs(scaled - reference["scaled175Grams"]) > 1e-9:
                errors.append(f"{pid}: Health Canada cross-check is not scaled from 125 mL to 175 mL")
            if abs(reference["scaled175Grams"] - berry["serving"]["grams"]) / berry["serving"]["grams"] > 0.15:
                errors.append(f"{pid}: Health Canada cross-check differs from the derived serving by more than 15%")
            if not reference["source"].startswith("https://www.canada.ca/"):
                errors.append(f"{pid}: Health Canada cross-check source is not a canada.ca URL")

    for item in guidance["items"]:
        if item["summaryStatus"] == "summary-reviewed" and not item["summary"]:
            errors.append(f"{item['url']}: reviewed item has no summary")
        if item["summaryStatus"] == "summary-pending" and item["summary"]:
            errors.append(f"{item['url']}: pending item has a summary")
        errors.extend(errors_from_claims(item["summary"], item["url"]))

    feed = ET.parse(ROOT / "feed.xml").getroot()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    summaries = [node.text or "" for node in feed.findall("a:entry/a:summary", ns)]
    if not summaries:
        errors.append("feed.xml: no entries")
    pending = {item["url"] for item in guidance["items"] if item["summaryStatus"] == "summary-pending"}
    feed_ids = {node.text or "" for node in feed.findall("a:entry/a:id", ns)}
    for url in pending & feed_ids:
        errors.append(f"feed.xml: publishes unreviewed guidance item {url}")
    for summary in summaries:
        errors.extend(errors_from_claims(summary, "feed.xml"))
    validate_images(errors, [berry["id"] for berry in berries["berries"]])
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    errors = validate()
    if errors:
        print("VALIDATION FAILED:")
        for error in errors:
            print(f"  - {error}")
        raise SystemExit(1)
    print(
        f"VALIDATION OK: {len(load(ROOT / 'data' / 'berries.json')['berries'])} berries, "
        f"{len(load(ROOT / 'data' / 'images.json')['images'])} attributed images, "
        "feed well-formed, no unsupported claims"
    )


if __name__ == "__main__":
    main()
