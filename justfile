import 'just/fleet-recipes.just'

# Static, evidence-based Periodic Table of Berries.
# The gate runs read-only checks; generated files are refreshed only by explicit recipes.

default:
    @just --list

# Read-only: confirm committed data matches its sources and the feed is current.
check-generated:
    python3 scripts/build_data.py
    python3 scripts/refresh_guidance.py
    python3 scripts/generate_feed.py
    python3 scripts/generate_image_credits.py

# Schema, provenance, serving-basis and claim checks. Read-only.
validate-data: check-generated
    python3 scripts/validate_data.py

# Install the test-only jsdom dependency and run browser-logic tests.
test-js:
    npm install --no-audit --no-fund
    npm test

# Full gate used by workspace auto-detection.
validate: validate-data test-js
ci: validate
test: validate

# Regenerate derived files after an intentional source or selection change.
regenerate:
    python3 scripts/build_data.py --apply
    python3 scripts/refresh_guidance.py --apply
    python3 scripts/generate_feed.py --apply
    python3 scripts/generate_image_credits.py --apply
    python3 scripts/validate_data.py

# Rebuild the FDC field snapshot from a local bulk zip. Read-only by default.
# Usage: just refresh-snapshot /path/to/FoodData_Central_sr_legacy_food_json_2018-04.zip <sha256>
refresh-snapshot SOURCE SHA:
    python3 scripts/refresh_snapshot.py --source {{SOURCE}} --sha256 {{SHA}} --retrieved 2026-11-28

# Refresh the Health Canada feed snapshot. Network read plus a written snapshot: owner-gated.
refresh-guidance:
    #!/usr/bin/env bash
    set -euo pipefail
    python3 scripts/refresh_guidance.py
    echo "This replaces data/hc-feed-snapshot.xml and regenerates data/guidance.json + feed.xml."
    read -r -p "Type yes to refresh from Health Canada: " ans
    if [ "$ans" != "yes" ]; then echo "refresh-guidance: cancelled"; exit 1; fi
    just regenerate
    git diff --stat

# Prepare Commons thumbnails and attribution from the curated plan. Network read; owner-gated.
prepare-images:
    #!/usr/bin/env bash
    set -euo pipefail
    python3 scripts/image_sources.py prepare
    echo "This downloads curated thumbnails and replaces data/images.json + image-credits.html."
    read -r -p "Type yes to prepare images from Wikimedia Commons: " ans
    if [ "$ans" != "yes" ]; then echo "prepare-images: cancelled"; exit 1; fi
    python3 scripts/image_sources.py prepare --apply
    python3 scripts/generate_image_credits.py --apply
    python3 scripts/validate_data.py

# Serve locally over HTTP; the page fetches JSON so file:// will not work.
serve PORT="8000":
    python3 -m http.server {{PORT}}

# Show what would be published. Publishing itself is a separate, owner-run action.
publish-preview:
    @echo "Static site: commit on the agent task branch, merge to main, then publish the Pages workflow by hand."
    @echo "No publish recipe exists here: outward changes require the owner's explicit sign-off."
