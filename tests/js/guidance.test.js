import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const read = (path) => readFileSync(join(root, path), "utf8");
const guidance = JSON.parse(read("data/guidance.json"));
const terms = JSON.parse(read("data/guidance-terms.json"));
const summaries = JSON.parse(read("data/guidance-summaries.json"));
const feed = read("feed.xml");

test("matcher config declares required, optional and excluded terms", () => {
  assert.ok(terms.requiredAny.length >= 5);
  assert.ok(terms.optionalAny.length >= 3);
  assert.ok(terms.excludedAny.length >= 3);
  assert.ok(terms.minScore >= 1);
  assert.match(terms.feedUrl, /^https:\/\/www\.canada\.ca\//);
  assert.ok(terms.requiredAny.includes("fruit"));
  assert.ok(terms.requiredAny.includes("berry"));
});

test("summary overrides are curated and fully attributed", () => {
  assert.ok(summaries.summaries && typeof summaries.summaries === "object");
  for (const [url, review] of Object.entries(summaries.summaries)) {
    assert.match(url, /^https:\/\//);
    assert.ok(review.summary && review.reviewed_by && review.reviewed_date);
  }
});

test("matched items are discoverable but never silently published", () => {
  for (const item of guidance.items) {
    assert.ok(item.matchedRequiredTerms.length >= 1);
    assert.equal(item.matchedExcludedTerms.length, 0);
    assert.ok(item.score >= terms.minScore);
    if (item.summaryStatus === "summary-pending") {
      assert.equal(item.summary, "");
      assert.ok(!feed.includes(`<id>${item.url}</id>`));
    }
  }
});

test("feed is Atom, well-formed enough for the site, and has a dataset entry", () => {
  assert.match(feed, /^<\?xml version="1\.0" encoding="utf-8"\?>/);
  assert.match(feed, /xmlns="http:\/\/www\.w3\.org\/2005\/Atom"/);
  assert.match(feed, /Berry dataset 0\.1\.0 published/);
});
