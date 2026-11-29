// Browser binding for the static berry table. All decisions live in core.js;
// this module only fetches the committed JSON and binds DOM events.
import { BASES, buildSearchText, buildViewUrl, flagUrl, matchesFilters, nutrientsForBasis, resolveViewState, statusInfo } from "./core.js";

const REPO = "baseline0/berries";
const BASIS_LABELS = {
  [BASES.PER_100G]: "Per 100 g",
  [BASES.PER_SERVING]: "Per 175 mL serving",
};

function el(doc, tag, attrs = {}, children = []) {
  const node = doc.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "html") node.innerHTML = value;
    else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key.startsWith("aria-")) node.setAttribute(key, String(value));
    else if (value !== null && value !== undefined && value !== false) node.setAttribute(key, value === true ? "" : String(value));
  }
  const list = Array.isArray(children) ? children.flat(Infinity) : [children];
  for (const child of list) if (child) node.append(child);
  return node;
}

function fmt(value, unit = "") {
  if (value === null || value === undefined || !Number.isFinite(value)) return "not reported";
  return `${value}${unit ? ` ${unit}` : ""}`;
}

function imageFigure(doc, image) {
  if (!image) return null;
  const creditParts = [
    doc.createTextNode(`Photo: ${image.artist}. `),
    el(doc, "a", { href: image.commonsPage, rel: "noopener noreferrer", text: "Commons file" }),
    doc.createTextNode(" · "),
    el(doc, "a", { href: image.licenseUrl, rel: "noopener noreferrer", text: image.license }),
    doc.createTextNode(" · "),
    el(doc, "a", { href: "image-credits.html", text: "All image credits" }),
  ];
  if (image.credit) creditParts.push(el(doc, "span", { class: "credit-note", text: ` Credit: ${image.credit}.` }));
  return el(doc, "figure", { class: "detail-figure" }, [
    el(doc, "img", {
      src: image.file,
      alt: image.caption,
      loading: "lazy",
      width: image.width,
      height: image.height,
    }),
    el(doc, "figcaption", {}, [
      el(doc, "span", { class: "caption", text: image.caption }),
      el(doc, "span", { class: "credit-line" }, creditParts),
    ]),
  ]);
}

function defaultFetchJson(url) {
  return fetch(url).then((response) => {
    if (!response.ok) throw new Error(`Could not load ${url} (${response.status})`);
    return response.json();
  });
}

export async function initApp({ document: doc = globalThis.document, fetchJson = defaultFetchJson, location = globalThis.location, history = globalThis.history } = {}) {
  const root = doc.getElementById("app");
  if (!root) throw new Error("missing #app element");
  const [data, imageData] = await Promise.all([
    fetchJson("data/berries.json"),
    fetchJson("data/images.json"),
  ]);
  const byId = new Map(data.berries.map((berry) => [berry.id, berry]));
  const imagesById = new Map(imageData.images.map((image) => [image.berryId, image]));
  const searchText = new Map(data.berries.map((berry) => [berry.id, buildSearchText(berry)]));
  const state = resolveViewState(new URLSearchParams(location.search), { berries: data.berries });

  root.replaceChildren();
  const controls = el(doc, "section", { class: "controls", "aria-label": "Filters and display basis" }, [
    el(doc, "label", { class: "field", for: "berry-search", text: "Search berries" }),
    el(doc, "input", {
      id: "berry-search",
      type: "search",
      value: state.query,
      placeholder: "e.g. blueberry, Rubus, canned",
      oninput: (event) => {
        state.query = event.target.value;
        syncUrl();
        renderGrid();
      },
    }),
    el(doc, "label", { class: "field", for: "group-filter", text: "Genus row" }),
    selectFor(doc, "group-filter", ["all", ...data.groups], state.group, (value) => {
      state.group = value;
      syncUrl();
      renderGrid();
    }),
    el(doc, "label", { class: "field", for: "category-filter", text: "Category" }),
    selectFor(doc, "category-filter", ["all", "berry", "berry-product"], state.category, (value) => {
      state.category = value;
      syncUrl();
      renderGrid();
    }),
    el(doc, "div", { class: "basis", role: "group", "aria-label": "Nutrition basis" }, [
      el(doc, "span", { class: "field", text: "Show values" }),
      ...[BASES.PER_100G, BASES.PER_SERVING].map((basis) =>
        el(doc, "button", {
          type: "button",
          class: "basis-button",
          "data-basis": basis,
          "aria-pressed": state.basis === basis,
          text: BASIS_LABELS[basis],
          onclick: () => {
            state.basis = basis;
            syncUrl();
            renderBasisButtons();
            renderPanel();
          },
        }),
      ),
    ]),
  ]);
  const grid = el(doc, "div", { id: "grid", class: "grid", role: "grid", "aria-label": "Berry table: rows are genera, columns are nutrient dimensions" });
  const count = el(doc, "p", { class: "count", "aria-live": "polite" });
  const panel = el(doc, "aside", { id: "detail", class: "detail", "aria-live": "polite" });
  root.append(controls, count, grid, panel);

  function selectFor(documentRef, id, values, selected, onChange) {
    return el(documentRef, "select", { id, onchange: (event) => onChange(event.target.value) }, values.map((value) =>
      el(documentRef, "option", { value, selected: value === selected, text: value === "all" ? "All" : value.replace("-", " ") }),
    ));
  }

  function syncUrl(replace = true) {
    const query = buildViewUrl(state);
    const url = `${location.pathname}${query}${location.hash ?? ""}`;
    if (replace) history.replaceState(null, "", url);
    else history.pushState(null, "", url);
  }

  function visibleBerries() {
    return data.berries.filter((berry) => matchesFilters(berry, state, searchText.get(berry.id)));
  }

  function renderBasisButtons() {
    root.querySelectorAll(".basis-button").forEach((button) => {
      button.setAttribute("aria-pressed", button.dataset.basis === state.basis);
    });
  }

  function selectBerry(id) {
    if (state.berryId === id) return;
    state.berryId = id;
    syncUrl(false);
    renderGrid();
    renderPanel();
  }

  function renderGrid() {
    const visible = visibleBerries();
    const selectedVisible = visible.some((berry) => berry.id === state.berryId);
    count.textContent = `${visible.length} of ${data.berries.length} records shown · rows are genus groups, columns are nutrient dimensions`;
    grid.replaceChildren();
    for (const group of data.groups) {
      const inGroup = visible.filter((berry) => berry.map.group === group);
      if (!inGroup.length) continue;
      const rowCount = Math.ceil(inGroup.length / data.columns.length);
      for (let rowIndex = 0; rowIndex < rowCount; rowIndex += 1) {
        const row = el(doc, "div", { class: "grid-row", role: "row" });
        if (rowIndex === 0) row.append(el(doc, "div", { class: "row-label", text: group }));
        else row.append(el(doc, "div", { class: "row-label", "aria-hidden": "true" }));
        for (const column of data.columns) {
          const berry = inGroup[rowIndex * data.columns.length + data.columns.indexOf(column)];
          const cell = el(doc, "div", { class: "cell", role: "gridcell" });
          if (!berry) {
            cell.append(el(doc, "span", { class: "empty", "aria-hidden": "true", text: "—" }));
          } else {
            const selected = berry.id === state.berryId;
            const image = imagesById.get(berry.id);
            const button = el(doc, "button", {
              type: "button",
              class: `berry-cell${selected ? " selected" : ""}`,
              "data-berry": berry.id,
              "aria-pressed": selected,
              "aria-label": `${berry.commonName}, ${berry.scientificName}, ${column.label}`,
              onclick: () => selectBerry(berry.id),
            }, [
              image ? el(doc, "img", {
                class: "thumb",
                src: image.file,
                alt: "",
                loading: "lazy",
                width: 32,
                height: 32,
              }) : null,
              el(doc, "span", { class: "symbol", "aria-hidden": "true", text: berry.map.symbol }),
              el(doc, "span", { class: "name", text: berry.commonName }),
            ]);
            cell.append(button);
          }
          row.append(cell);
        }
        grid.append(row);
      }
    }
    if (!visible.length) grid.append(el(doc, "p", { class: "empty-state", text: "No records match these filters." }));
    if (!selectedVisible && visible.length) state.berryId = visible[0].id;
  }

  function renderPanel() {
    const berry = byId.get(state.berryId);
    panel.replaceChildren();
    if (!berry) {
      panel.append(el(doc, "p", { text: "Choose a berry to see its cited nutrient profile." }));
      return;
    }
    const values = nutrientsForBasis(berry.nutrition, state.basis, berry.serving.grams);
    const info = statusInfo(berry.quality.status);
    const basisLabel = state.basis === BASES.PER_SERVING
      ? `per ${berry.serving.volumeMl} mL (derived)`
      : "per 100 g (as published)";
    const neutral = `At ${basisLabel}, this record reports ${fmt(values.fiber, "g")} fibre, ${fmt(values.vitaminC, "mg")} vitamin C and ${fmt(values.potassium, "mg")} potassium. Values are for ${berry.preparation}.`;
    const rows = [
      ["Energy", fmt(values.energyKcal, "kcal"), fmt(values.energyKj, "kJ")],
      ["Protein", fmt(values.protein, "g"), ""],
      ["Carbohydrate", fmt(values.carbohydrate, "g"), ""],
      ["Total sugars", fmt(values.sugars, "g"), ""],
      ["Fibre", fmt(values.fiber, "g"), ""],
      ["Calcium", fmt(values.calcium, "mg"), ""],
      ["Iron", fmt(values.iron, "mg"), ""],
      ["Magnesium", fmt(values.magnesium, "mg"), ""],
      ["Phosphorus", fmt(values.phosphorus, "mg"), ""],
      ["Potassium", fmt(values.potassium, "mg"), ""],
      ["Sodium", fmt(values.sodium, "mg"), ""],
      ["Zinc", fmt(values.zinc, "mg"), ""],
      ["Folate (DFE)", fmt(values.folateDfe, "µg"), ""],
      ["Vitamin C", fmt(values.vitaminC, "mg"), ""],
    ];
    const table = el(doc, "table", { class: "nutrients" }, [
      el(doc, "caption", { text: BASIS_LABELS[state.basis] }),
      el(doc, "thead", {}, [el(doc, "tr", {}, [el(doc, "th", { text: "Nutrient" }), el(doc, "th", { text: "Amount" })])]),
      el(doc, "tbody", {}, [rows.map(([name, amount, extra]) =>
        el(doc, "tr", {}, [el(doc, "th", { scope: "row", text: name }), el(doc, "td", { text: extra ? `${amount} (${extra})` : amount })]),
      )]),
    ]);
    panel.append(
      el(doc, "h2", { text: berry.commonName }),
      imageFigure(doc, imagesById.get(berry.id)),
      el(doc, "p", { class: "scientific", text: `${berry.scientificName} · ${berry.form} · ${berry.preparation}` }),
      el(doc, "p", { class: `status ${info.cls}`, text: `${info.label}: ${info.meaning}` }),
      el(doc, "p", { class: "summary-line", text: neutral }),
      el(doc, "h3", { text: "Why positioned here" }),
      el(doc, "p", { class: "why", text: berry.map.why }),
      table,
      el(doc, "p", { class: "serving-note", text: `Serving basis: ${berry.serving.volumeMl} mL = ${berry.serving.grams} g (${berry.serving.derivation}). Health Canada's fruit table uses 125 mL for most fruit; 175 mL here is a display convention. Per-serving numbers are derived, not independently reported by USDA.` }),
      el(doc, "h3", { text: "Source and review" }),
      el(doc, "ul", { class: "links" }, [
        el(doc, "li", {}, el(doc, "a", { href: berry.source.url, rel: "noopener noreferrer", text: `USDA FDC record ${berry.source.fdcId}` })),
        el(doc, "li", {}, el(doc, "a", { href: "data-provenance.html", text: "Data provenance" })),
        el(doc, "li", {}, el(doc, "a", { href: flagUrl(berry, REPO), rel: "noopener noreferrer", text: "Flag a correction" })),
      ]),
      el(doc, "p", { class: "image-note", text: "Images are illustrative Commons photographs; they are not part of the USDA nutrient record. The caption and licence are listed above and on the image credits page." }),
      el(doc, "p", { class: "disclaimer", text: "This page reports nutrient values only. It does not give medical advice, rank foods by health effect, or make disease claims." }),
    );
  }

  renderGrid();
  renderBasisButtons();
  renderPanel();

  doc.defaultView?.addEventListener?.("popstate", () => {
    const next = resolveViewState(new URLSearchParams(location.search), { berries: data.berries });
    Object.assign(state, next);
    doc.getElementById("berry-search").value = state.query;
    doc.getElementById("group-filter").value = state.group;
    doc.getElementById("category-filter").value = state.category;
    renderBasisButtons();
    renderGrid();
    renderPanel();
  });

  return { state, data, renderGrid, renderPanel };
}
