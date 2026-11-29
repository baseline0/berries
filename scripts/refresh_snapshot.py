#!/usr/bin/env python3
"""Rebuild the version-controlled FDC field snapshot from a local bulk zip.

The zip is never committed. This script exists so the extraction used to create
data/fdc-snapshot.json is a reviewed, repeatable CLI step rather than a one-off.
Read-only by default; --apply writes the snapshot. The recorded zip SHA-256 and
retrieval date must be supplied and are checked against the file.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "data" / "selection.json"
SNAPSHOT = ROOT / "data" / "fdc-snapshot.json"
NUTRIENT_NUMBERS = {"208", "203", "205", "291", "269", "303", "301", "304", "305", "306", "307", "309", "401", "417", "435", "431", "432"}
SOURCE_URL = "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_json_2018-04.zip"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path, help="local FoodData_Central_sr_legacy_food_json_2018-04.zip")
    parser.add_argument("--sha256", required=True, help="expected sha256 of the zip; recorded in sources.json")
    parser.add_argument("--retrieved", default=date.today().isoformat(), help="retrieval date YYYY-MM-DD")
    parser.add_argument("--apply", action="store_true", help="write data/fdc-snapshot.json (default: check only)")
    args = parser.parse_args()

    payload = args.source.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    if digest != args.sha256:
        raise SystemExit(f"snapshot: expected sha256 {args.sha256}, got {digest}")
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))["berries"]
    ids = [item["fdcId"] for item in selection]
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        name = next(n for n in archive.namelist() if n.endswith(".json"))
        foods = {food["fdcId"]: food for food in json.loads(archive.read(name))["SRLegacyFoods"]}
    missing = [fid for fid in ids if fid not in foods]
    if missing:
        raise SystemExit(f"snapshot: selected FDC IDs missing from zip: {missing}")

    records = []
    for fid in ids:
        food = foods[fid]
        records.append(
            {
                "fdcId": fid,
                "description": food["description"],
                "dataType": food["dataType"],
                "publicationDate": food.get("publicationDate"),
                "foodCategory": food.get("foodCategory"),
                "foodNutrients": [
                    {
                        "number": str(n["nutrient"]["number"]),
                        "name": n["nutrient"]["name"],
                        "unit": n["nutrient"]["unitName"],
                        "amount": n["amount"],
                        "derivation": (n.get("foodNutrientDerivation") or {}).get("description"),
                    }
                    for n in food["foodNutrients"]
                    if str(n["nutrient"]["number"]) in NUTRIENT_NUMBERS
                ],
                "foodPortions": [
                    {"measure": p.get("measureDescription") or p.get("modifier"), "gramWeight": p.get("gramWeight")}
                    for p in food.get("foodPortions", [])
                ],
            }
        )
    out = {
        "metadata": {
            "dataset": "USDA FoodData Central SR Legacy (2018-04 bulk release)",
            "source_url": SOURCE_URL,
            "source_sha256": digest,
            "retrieval_date": args.retrieved,
            "api_spec": "https://fdc.nal.usda.gov/api-spec/fdc_api.html",
            "note": "Fields extracted verbatim from the cited USDA bulk release for the selected FDC IDs. Not a page-derived artifact.",
        },
        "foodRecords": records,
    }
    content = (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if args.apply:
        SNAPSHOT.write_bytes(content)
        print(f"wrote {SNAPSHOT.relative_to(ROOT)}: {len(records)} records")
    elif not SNAPSHOT.exists():
        print(f"CHECK: {SNAPSHOT.relative_to(ROOT)} does not exist (run with --apply)")
    elif SNAPSHOT.read_bytes() == content:
        print(f"CHECK OK: {SNAPSHOT.relative_to(ROOT)} matches the selected fields in {args.source}")
    else:
        print(f"CHECK FAILED: {SNAPSHOT.relative_to(ROOT)} differs from the extracted fields")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
