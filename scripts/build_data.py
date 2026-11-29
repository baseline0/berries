#!/usr/bin/env python3
"""Build data/berries.json from the version-controlled FDC field snapshot.

Read-only with --check; writes the derived dataset with --apply. Every number in
nutrition comes from data/fdc-snapshot.json; this script never calls the network.
Serving grams are derived as 75% of the USDA 1-cup portion (175 mL ~ 3/4 US cup)
and compared with Health Canada's published fruit measures where a comparable
food exists. Health Canada uses 125 mL for most fruit; that difference is stated
on the site. Derived values are labelled as derived in the output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "data" / "fdc-snapshot.json"
SELECTION = ROOT / "data" / "selection.json"
OUTPUT = ROOT / "data" / "berries.json"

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
OPTIONAL_NUTRIENT_NUMBERS = {"carbohydrate": "205", "sugars": "269"}

COLUMNS = [
    {
        "id": "fiber",
        "label": "Fibre density",
        "nutrientKey": "fiber",
        "description": "Highest relative dietary fibre density per 100 g among the five shown dimensions.",
    },
    {
        "id": "potassium",
        "label": "Potassium density",
        "nutrientKey": "potassium",
        "description": "Highest relative potassium density per 100 g among the five shown dimensions.",
    },
    {
        "id": "vitamin-c",
        "label": "Vitamin C density",
        "nutrientKey": "vitaminC",
        "description": "Highest relative vitamin C density per 100 g among the five shown dimensions.",
    },
    {
        "id": "folate",
        "label": "Folate density",
        "nutrientKey": "folateDfe",
        "description": "Highest relative folate (DFE) density per 100 g among the five shown dimensions.",
    },
    {
        "id": "sodium-low",
        "label": "Lower sodium",
        "nutrientKey": "sodium",
        "invert": True,
        "description": "Lowest relative sodium density per 100 g among the five shown dimensions. This is a comparison within this table, not a health claim.",
    },
]


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def round_half_up(value: float, digits: int = 1) -> float:
    quant = Decimal("1").scaleb(-digits)
    return float(Decimal(str(value)).quantize(quant, rounding=ROUND_HALF_UP))


def canonical_bytes(obj: dict) -> bytes:
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n").encode("utf-8")


def percentile_ranks(records: list[dict]) -> dict[str, dict[str, float]]:
    ranks: dict[str, dict[str, float]] = {}
    for column in COLUMNS:
        key = column["nutrientKey"]
        sign = -1 if column.get("invert") else 1
        ordered = sorted(records, key=lambda r: (sign * r["nutrition"][key], r["id"]))
        last = max(len(ordered) - 1, 1)
        ranks[column["id"]] = {r["id"]: idx / last for idx, r in enumerate(ordered)}
    return ranks


def build() -> dict:
    snapshot = load_json(SNAPSHOT)
    selection = load_json(SELECTION)
    by_id = {r["fdcId"]: r for r in snapshot["foodRecords"]}
    if len(by_id) != len(snapshot["foodRecords"]):
        raise ValueError("duplicate FDC IDs in snapshot")

    berries: list[dict] = []
    for item in selection["berries"]:
        record = by_id.get(item["fdcId"])
        if record is None:
            raise ValueError(f"selected FDC ID {item['fdcId']} missing from snapshot")
        nutrients = {n["number"]: n["amount"] for n in record["foodNutrients"]}
        missing = [name for name, number in NUTRIENT_NUMBERS.items() if number not in nutrients]
        if missing:
            raise ValueError(f"{item['id']}: missing nutrients {missing}")
        nutrition = {name: nutrients[number] for name, number in NUTRIENT_NUMBERS.items()}
        for name, number in OPTIONAL_NUTRIENT_NUMBERS.items():
            if number in nutrients:
                nutrition[name] = nutrients[number]
        cups = [p["gramWeight"] for p in record["foodPortions"] if "cup" in (p["measure"] or "").lower()]
        if not cups:
            raise ValueError(f"{item['id']}: no USDA 1-cup portion; cannot document a 175 mL serving")
        cup_grams = cups[0]
        serving_grams = round_half_up(cup_grams * 0.75, 1)
        if not 20 <= serving_grams <= 300:
            raise ValueError(f"{item['id']}: implausible serving grams {serving_grams}")
        category = "berry-product" if item["form"] in {"prepared product", "juice"} else "berry"
        serving = {
            "volumeMl": 175,
            "grams": serving_grams,
            "basis": "derived",
            "derivation": "75% of the USDA 1-cup portion (175 mL is about 3/4 of a US cup); Health Canada's fruit table uses 125 mL for most fruit",
            "usdaCupGrams": cup_grams,
            "conventionSource": "https://www.canada.ca/en/health-canada/services/food-nutrition/healthy-eating/nutrient-data/nutrient-value-some-common-foods-2008.html",
        }
        if "hcReference" in item:
            serving["hcReference"] = item["hcReference"]
        berries.append(
            {
                "id": item["id"],
                "commonName": item["commonName"],
                "scientificName": item["scientificName"],
                "aliases": item["aliases"],
                "category": category,
                "form": item["form"],
                "preparation": item["preparation"],
                "sourceDescription": record["description"],
                "source": {
                    "system": "USDA FoodData Central",
                    "dataset": "SR Legacy",
                    "fdcId": item["fdcId"],
                    "url": f"https://api.nal.usda.gov/fdc/v1/food/{item['fdcId']}?api_key=DEMO_KEY",
                    "retrieved": snapshot["metadata"]["retrieval_date"],
                },
                "serving": serving,
                "nutrition": nutrition,
                "quality": {
                    "status": "agent-extracted",
                    "fdcId": item["fdcId"],
                    "sourceUrl": f"https://api.nal.usda.gov/fdc/v1/food/{item['fdcId']}?api_key=DEMO_KEY",
                },
                "map": {"group": item["group"], "column": None, "symbol": None, "why": None},
            }
        )

    ranks = percentile_ranks(berries)
    symbols = {column["id"]: f"{idx + 1:02d}" for idx, column in enumerate(COLUMNS)}
    used: dict[str, int] = {}
    for berry in berries:
        column = max(COLUMNS, key=lambda c: ranks[c["id"]][berry["id"]])
        column_id = column["id"]
        used[column_id] = used.get(column_id, 0) + 1
        symbol = f"{symbols[column_id]}.{used[column_id]:02d}"
        berry["map"] = {
            "group": berry["map"]["group"],
            "column": column_id,
            "symbol": symbol,
            "why": (
                f"Grouped under {berry['map']['group']} from the recorded scientific name "
                f"{berry['scientificName']}. Placed in the {column['label'].lower()} column because "
                f"it has the {column['description'][0].lower()}{column['description'][1:]}"
            ),
            "rankPercentile": round(ranks[column_id][berry["id"]], 3),
        }

    digest = hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest()
    if not digest or not snapshot["metadata"]["source_sha256"]:
        raise ValueError("missing source digests")
    return {
        "meta": {
            "title": "Periodic Table of Berries — curated nutrient dataset",
            "datasetVersion": "0.1.0",
            "generatedBy": "scripts/build_data.py",
            "sourceSnapshot": "data/fdc-snapshot.json",
            "sourceSnapshotSha256": digest,
            "sourceZipSha256": snapshot["metadata"]["source_sha256"],
            "sourceRetrieved": snapshot["metadata"]["retrieval_date"],
            "basis": "All nutrition values are per 100 g as published; per-175 mL values are derived at runtime from serving.grams.",
            "recordCount": len(berries),
        },
        "columns": COLUMNS,
        "groups": sorted({p["map"]["group"] for p in berries}),
        "berries": berries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write data/berries.json (default: check only)")
    args = parser.parse_args()
    data = build()
    content = canonical_bytes(data)
    if args.apply:
        OUTPUT.write_bytes(content)
        print(f"wrote {OUTPUT.relative_to(ROOT)}: {data['meta']['recordCount']} berries")
    elif not OUTPUT.exists():
        print(f"CHECK: {OUTPUT.relative_to(ROOT)} does not exist (run with --apply)")
    elif OUTPUT.read_bytes() != content:
        print(f"CHECK FAILED: {OUTPUT.relative_to(ROOT)} is stale; run scripts/build_data.py --apply")
        raise SystemExit(1)
    else:
        print(f"CHECK OK: {OUTPUT.relative_to(ROOT)} matches the snapshot and selection")


if __name__ == "__main__":
    main()
