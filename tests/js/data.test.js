import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { BASES, nutrientsForBasis } from "../../core.js";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const read = (path) => JSON.parse(readFileSync(join(root, path), "utf8"));
const data = read("data/berries.json");
const snapshot = read("data/fdc-snapshot.json");
const sources = read("data/sources.json");
const guidance = read("data/guidance.json");
const images = read("data/images.json");

test("dataset has a curated 30–40 record count and declared dimensions", () => {
  assert.ok(data.berries.length >= 30 && data.berries.length <= 40);
  assert.equal(data.meta.recordCount, data.berries.length);
  assert.equal(data.columns.length, 5);
  assert.ok(data.groups.length >= 5);
});

test("every value is traceable to one FDC snapshot record", () => {
  const records = new Map(snapshot.foodRecords.map((record) => [record.fdcId, record]));
  const nutrientNumbers = {
    energyKcal: "208", protein: "203", carbohydrate: "205", sugars: "269", fiber: "291",
    calcium: "301", iron: "303", magnesium: "304", phosphorus: "305", potassium: "306",
    sodium: "307", zinc: "309", vitaminC: "401", folateDfe: "435",
  };
  for (const berry of data.berries) {
    const record = records.get(berry.source.fdcId);
    assert.ok(record, `${berry.id} has no source record`);
    assert.equal(berry.sourceDescription, record.description);
    assert.equal(berry.quality.fdcId, berry.source.fdcId);
    assert.equal(berry.source.url, `https://api.nal.usda.gov/fdc/v1/food/${berry.source.fdcId}?api_key=DEMO_KEY`);
    const byNumber = new Map(record.foodNutrients.map((nutrient) => [nutrient.number, nutrient.amount]));
    for (const [key, number] of Object.entries(nutrientNumbers)) {
      assert.equal(berry.nutrition[key], byNumber.get(number), `${berry.id}.${key}`);
    }
  }
});

test("serving is documented as derived from the 175 mL convention", () => {
  for (const berry of data.berries) {
    assert.equal(berry.serving.volumeMl, 175);
    assert.equal(berry.serving.basis, "derived");
    assert.equal(berry.serving.grams, Math.round(berry.serving.usdaCupGrams * 0.75 * 10) / 10);
    assert.match(berry.serving.conventionSource, /^https:\/\/www\.canada\.ca\//);
    assert.ok(berry.serving.derivation.length > 20);
    const perServing = nutrientsForBasis(berry.nutrition, BASES.PER_SERVING, berry.serving.grams);
    const expected = Math.round(berry.nutrition.protein * berry.serving.grams) / 100;
    assert.equal(perServing.protein, expected, `${berry.id} serving should scale by grams/100`);
  }
});

test("Health Canada cross-checks are scaled from published 125 mL fruit measures", () => {
  const checked = data.berries.filter((berry) => berry.serving.hcReference);
  assert.ok(checked.length >= 3);
  for (const berry of checked) {
    const reference = berry.serving.hcReference;
    assert.equal(reference.scaled175Grams, Math.round(reference.grams * 175 / 125 * 10) / 10);
    assert.match(reference.source, /^https:\/\/www\.canada\.ca\//);
  }
});

test("positioning is explained without health rankings", () => {
  const symbols = new Set();
  const forbidden = [/anemia/i, /anaemia/i, /cholesterol/i, /good for/i, /cures?\b/i, /detox/i];
  for (const berry of data.berries) {
    assert.ok(!symbols.has(berry.map.symbol), `duplicate symbol ${berry.map.symbol}`);
    symbols.add(berry.map.symbol);
    assert.match(berry.map.why, new RegExp(berry.scientificName.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    for (const pattern of forbidden) {
      assert.ok(!pattern.test(berry.map.why), `${berry.id}: unsupported claim`);
    }
  }
});

test("each source citation has a URL, publisher and retrieval date", () => {
  assert.ok(sources.sources.length >= 5);
  for (const source of sources.sources) {
    assert.match(source.url, /^https:\/\//);
    assert.ok(source.publisher);
    assert.match(source.retrieved, /^\d{4}-\d{2}-\d{2}$/);
  }
});

test("every berry has one attributed local image with an allowed licence", () => {
  assert.equal(images.images.length, data.berries.length);
  assert.deepEqual(
    images.images.map((image) => image.berryId).sort(),
    data.berries.map((berry) => berry.id).sort(),
  );
  const allowed = [/^CC0$/, /^CC BY(?:-SA)? [0-9]+(?:\.[0-9]+)?$/];
  for (const image of images.images) {
    assert.ok(allowed.some((pattern) => pattern.test(image.license)), `${image.berryId}: ${image.license}`);
    assert.match(image.licenseUrl, /^https:\/\/creativecommons\.org\//);
    assert.match(image.commonsPage, /^https:\/\/commons\.wikimedia\.org\/wiki\/File:/);
    assert.ok(image.artist.length >= 2, `${image.berryId}: artist is missing`);
    const bytes = readFileSync(join(root, image.file));
    assert.equal(createHash("sha256").update(bytes).digest("hex"), image.sha256, `${image.berryId} digest`);
  }
});

test("guidance items never contain an invented reviewed summary", () => {
  for (const item of guidance.items) {
    if (item.summaryStatus === "summary-pending") assert.equal(item.summary, "");
    if (item.summaryStatus === "summary-reviewed") {
      assert.ok(item.summary.length > 10);
      assert.ok(item.reviewedBy && item.reviewedDate);
    }
  }
});
