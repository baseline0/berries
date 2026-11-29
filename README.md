# Periodic Table of Berries

A static, evidence-based table of 34 berry records: raw, frozen, canned and dried fruits plus four clearly labelled products. Cells are grouped by botanical genus row and placed in nutrient-dimension columns. Each detail panel shows the cited USDA FoodData Central record, a neutral explanation of the placement, and values per 100 g or per 175 mL serving.

No nutrition API is called on page load. The browser reads the committed `data/berries.json` only.

## Local review

```sh
just serve            # http://localhost:8000
just validate         # read-only gate: source checks + jsdom tests
```

The gate needs Python 3 with `jsonschema`, Node 24, and `jsdom` (installed by `just test-js`). Tests are offline; no API key is required.

## Data flow

1. `data/fdc-snapshot.json` — verbatim extracted fields from the cited USDA SR Legacy bulk release, with source URL and SHA-256. `scripts/refresh_snapshot.py --source <local-zip> --sha256 <digest>` rebuilds it reproducibly.
2. `data/selection.json` — curated names, scientific names, genus rows, forms and preparations.
3. `scripts/build_data.py --apply` → `data/berries.json` — canonical per-100 g values, documented 175 mL serving grams, Health Canada fruit-measure cross-checks and column placement.
4. `data/guidance-terms.json` + `data/hc-feed-snapshot.xml` → `scripts/refresh_guidance.py --apply` → `data/guidance.json`. Human-written summaries live in `data/guidance-summaries.json`; unreviewed matches are excluded from the feed.
5. `scripts/generate_feed.py --apply` → `feed.xml`.
6. `data/image-plan.json` — curated CC0/CC BY/CC BY-SA Commons files. `just prepare-images` (owner-gated, network read) → `data/images.json` + `images/*`; `scripts/generate_image_credits.py --apply` → `image-credits.html`.

All generators are read-only by default and print `CHECK OK` / `CHECK FAILED`. `just regenerate` applies them after an intentional source change.

## Editorial boundary

Values are reported, not ranked by health effect. 175 mL is a display convention about three-quarters of a US cup; Health Canada's fruit table uses 125 mL for most fruit, and that difference is stated on the site. The site gives no medical advice and rejects disease claims at build time. A record starts as `Sourced, not yet checked`; only a person can mark it verified. Corrections require a counter-source and retrieval date.

Publishing is deliberately not automated: outward changes require the owner's explicit sign-off.
