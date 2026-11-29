import test from "node:test";
import assert from "node:assert/strict";
import {
  BASES,
  DEFAULT_BERRY,
  buildSearchText,
  buildViewUrl,
  energyKj,
  flagUrl,
  matchesFilters,
  nutrientsForBasis,
  resolveViewState,
  statusInfo,
} from "../../core.js";

const berries = [
  { id: DEFAULT_BERRY, commonName: "Strawberries", category: "berry", map: { group: "Fragaria", symbol: "01.01" } },
  { id: "blueberry-raw", commonName: "Blueberries", category: "berry", scientificName: "Vaccinium corymbosum", aliases: ["highbush blueberry"], map: { group: "Vaccinium", symbol: "05.01" } },
];

test("resolveViewState drops unknown berry ids and normalises basis", () => {
  const state = resolveViewState(new URLSearchParams("berry=not-a-berry&basis=nope"), { berries });
  assert.equal(state.berryId, DEFAULT_BERRY);
  assert.equal(state.basis, BASES.PER_100G);
  assert.equal(state.category, "all");
});

test("resolveViewState keeps a known deep link", () => {
  const state = resolveViewState(new URLSearchParams("berry=blueberry-raw&basis=serving&q=highbush"), { berries });
  assert.equal(state.berryId, "blueberry-raw");
  assert.equal(state.basis, BASES.PER_SERVING);
  assert.equal(state.query, "highbush");
});

test("buildViewUrl omits defaults and round-trips", () => {
  const url = buildViewUrl({ berryId: "blueberry-raw", basis: BASES.PER_SERVING, query: "", category: "all", group: "all" });
  assert.equal(url, "?berry=blueberry-raw&basis=serving");
  const state = resolveViewState(new URLSearchParams(url), { berries });
  assert.equal(state.berryId, "blueberry-raw");
  assert.equal(buildViewUrl(resolveViewState(new URLSearchParams(), { berries })), "");
});

test("serving conversion scales every nutrient and labels energy in kJ", () => {
  const nutrition = { energyKcal: 32, protein: 0.67, vitaminC: 58.8, sodium: 1 };
  const per100 = nutrientsForBasis(nutrition, BASES.PER_100G, 174);
  assert.equal(per100.protein, 0.67);
  assert.equal(per100.energyKj, 134);
  const perServing = nutrientsForBasis(nutrition, BASES.PER_SERVING, 174);
  assert.equal(perServing.protein, 1.17);
  assert.equal(perServing.vitaminC, 102.31);
  assert.equal(perServing.sodium, 1.74);
  assert.equal(perServing.energyKj, 233);
  assert.equal(energyKj(null), null);
});

test("filters and search text include aliases and genus group", () => {
  const text = buildSearchText(berries[1]);
  assert.match(text, /highbush blueberry/);
  assert.match(text, /vaccinium/);
  assert.equal(matchesFilters(berries[1], { query: "HIGHBUSH", category: "all", group: "all" }, text), true);
  assert.equal(matchesFilters(berries[1], { query: "", category: "berry", group: "all" }, text), true);
  assert.equal(matchesFilters(berries[1], { query: "", category: "berry-product", group: "all" }, text), false);
  assert.equal(matchesFilters(berries[1], { query: "", category: "all", group: "Fragaria" }, text), false);
});

test("flagUrl carries the source and status, URL-encoded", () => {
  const url = flagUrl(
    { commonName: "Strawberries", id: DEFAULT_BERRY, quality: { fdcId: 167762, status: "agent-extracted", sourceUrl: "https://fdc.nal.usda.gov/food-details/167762/nutrients" } },
    "baseline0/berries",
  );
  assert.match(url, /^https:\/\/github\.com\/baseline0\/berries\/issues\/new\?/);
  assert.match(url, /167762/);
  assert.match(decodeURIComponent(url), /agent-extracted/);
});

test("statusInfo falls back to unaudited", () => {
  assert.equal(statusInfo("unknown").label, "Unaudited");
  assert.equal(statusInfo("human-verified").label, "Verified");
});
