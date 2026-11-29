// Pure logic for the berry table: view state, serving conversion, nutrient formatting and correction links.
// No DOM, no storage, no network, and no side effects on import. app.js binds this to the page.
// Pattern: periodic-table-inspector/core.js, but selection and basis are URL state from the start.

export const STATUS = {
  "human-verified": {
    label: "Verified",
    cls: "status-human-verified",
    meaning: "A person has checked every displayed value against its cited source.",
  },
  "agent-extracted": {
    label: "Sourced, not yet checked",
    cls: "status-agent-extracted",
    meaning: "Taken from a cited USDA or Health Canada record. No person has checked it yet.",
  },
  unaudited: {
    label: "Unaudited",
    cls: "status-unaudited",
    meaning: "No check has been made. Treat the value as unverified.",
  },
  disputed: {
    label: "Disputed",
    cls: "status-disputed",
    meaning: "Under review. The panel links to the open correction.",
  },
};

export const BASES = Object.freeze({ PER_100G: "100g", PER_SERVING: "serving" });
export const DEFAULT_BERRY = "strawberry-raw";

export function statusInfo(status) {
  return STATUS[status] ?? STATUS.unaudited;
}

export function isEmpty(value) {
  return value === null || value === undefined || value === "" || (Array.isArray(value) && value.length === 0);
}

export function round(value, digits = 2) {
  if (!Number.isFinite(value)) return null;
  const factor = 10 ** digits;
  return Math.round(value * factor) / factor;
}

// Energy is stored as kcal per 100 g. kJ uses the standard 4.184 conversion, made explicit in the UI.
export function energyKj(kcal) {
  return Number.isFinite(kcal) ? round(kcal * 4.184, 0) : null;
}

// Scale the canonical per-100 g nutrient block to the chosen basis. Serving grams come from the
// source record (75% of its USDA 1-cup weight for the site's 175 mL display view).
export function nutrientsForBasis(nutrition, basis, servingGrams) {
  const factor = basis === BASES.PER_SERVING && Number.isFinite(servingGrams) ? servingGrams / 100 : 1;
  const out = {};
  for (const [key, value] of Object.entries(nutrition)) {
    out[key] = Number.isFinite(value) ? round(value * factor, 2) : null;
  }
  out.energyKj = energyKj(out.energyKcal);
  return out;
}

export function buildSearchText(berry) {
  return [
    berry.commonName,
    berry.id,
    berry.scientificName,
    berry.category,
    berry.form,
    berry.preparation,
    berry.map?.group ?? "",
    berry.map?.symbol ?? "",
    ...(berry.aliases ?? []),
  ]
    .filter(Boolean)
    .join(" | ")
    .toLowerCase();
}

export function matchesFilters(berry, filters, searchText) {
  if (filters.category && filters.category !== "all" && berry.category !== filters.category) return false;
  if (filters.group && filters.group !== "all" && berry.map?.group !== filters.group) return false;
  return !filters.query || searchText.includes(filters.query.toLowerCase().trim());
}

// URL is the shareable state. Precedence: explicit query value, then fallback. Unknown ids are dropped
// rather than silently selecting a different food. A view is fully described by its query string.
export function resolveViewState(params, { berries = [], defaultBerry = DEFAULT_BERRY } = {}) {
  const ids = new Set(berries.map((berry) => berry.id));
  const requested = params.get("berry");
  const berryId = requested && ids.has(requested) ? requested : ids.has(defaultBerry) ? defaultBerry : (berries[0]?.id ?? null);
  const requestedBasis = params.get("basis");
  const basis = requestedBasis === BASES.PER_SERVING ? BASES.PER_SERVING : BASES.PER_100G;
  return {
    berryId,
    basis,
    query: params.get("q") ?? "",
    category: params.get("category") ?? "all",
    group: params.get("group") ?? "all",
  };
}

// Only non-default values are written, so a shared URL stays short and stable.
export function buildViewUrl(state) {
  const params = new URLSearchParams();
  if (state.berryId && state.berryId !== DEFAULT_BERRY) params.set("berry", state.berryId);
  if (state.basis === BASES.PER_SERVING) params.set("basis", BASES.PER_SERVING);
  if (state.query) params.set("q", state.query);
  if (state.category && state.category !== "all") params.set("category", state.category);
  if (state.group && state.group !== "all") params.set("group", state.group);
  const query = params.toString();
  return query ? `?${query}` : "";
}

// Pre-filled correction issue. The source is carried explicitly so a reviewer does not have to guess.
export function flagUrl(berry, repo) {
  const body = [
    `Berry: ${berry.commonName} (${berry.id})`,
    `FDC ID: ${berry.quality?.fdcId ?? "none"}`,
    `Status shown: ${berry.quality?.status ?? "unaudited"}`,
    "",
    "Value shown (paste the line you dispute):",
    "",
    "Current source:",
    berry.quality?.sourceUrl ?? "- none recorded",
    "",
    "Counter-source (URL, table or record, retrieval date):",
    "",
    "Quote from the source, if short:",
    "",
  ].join("\n");
  const params = new URLSearchParams({
    title: `Correction: ${berry.id}`,
    body,
    labels: "data-correction",
  });
  return `https://github.com/${repo}/issues/new?${params.toString()}`;
}
