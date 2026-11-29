import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { JSDOM } from "jsdom";
import { initApp } from "../../app.js";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const html = readFileSync(join(root, "index.html"), "utf8");
const data = JSON.parse(readFileSync(join(root, "data/berries.json"), "utf8"));
const imageData = JSON.parse(readFileSync(join(root, "data/images.json"), "utf8"));

function mount(search = "", hash = "") {
  const dom = new JSDOM(html, { url: "https://example.test/index.html" + search + hash });
  const calls = [];
  const location = {
    search,
    hash,
    pathname: "/index.html",
  };
  const history = {
    replaceState: (_state, _title, url) => calls.push(["replace", url]),
    pushState: (_state, _title, url) => calls.push(["push", url]),
  };
  const fetchJson = async (url) => {
    if (url === "data/berries.json") return data;
    if (url === "data/images.json") return imageData;
    assert.fail(`unexpected fetch: ${url}`);
  };
  return { dom, calls, async ready() { return initApp({ document: dom.window.document, fetchJson, location, history }); } };
}

test("renders every selected record with genus rows and a cited default panel", async () => {
  const page = mount();
  const app = await page.ready();
  const doc = page.dom.window.document;
  assert.equal(doc.querySelectorAll(".berry-cell").length, data.berries.length);
  assert.equal(doc.querySelectorAll(".berry-cell .thumb").length, data.berries.length);
  assert.ok(doc.querySelectorAll(".row-label").length >= data.groups.length);
  const selected = doc.querySelector(".berry-cell.selected");
  assert.equal(selected.dataset.berry, app.state.berryId);
  const panel = doc.getElementById("detail");
  assert.match(panel.textContent, /Strawberries/);
  assert.match(panel.textContent, /USDA FDC record 167762/);
  assert.match(panel.textContent, /Why positioned here/);
  assert.match(panel.textContent, /Values are for raw/);
});

test("panel shows a local thumbnail with photographer and licence links", async () => {
  const page = mount();
  const app = await page.ready();
  const doc = page.dom.window.document;
  const image = imageData.images.find((item) => item.berryId === app.state.berryId);
  const figure = doc.querySelector("#detail .detail-figure");
  assert.ok(figure);
  assert.equal(figure.querySelector("img").getAttribute("src"), image.file);
  assert.equal(figure.querySelector("img").getAttribute("alt"), image.caption);
  assert.ok(figure.textContent.includes(`Photo: ${image.artist}`));
  assert.ok(figure.textContent.includes(image.license));
  const links = [...figure.querySelectorAll("a")].map((link) => link.href);
  assert.ok(links.includes(image.commonsPage));
  assert.ok(links.includes(image.licenseUrl));
  assert.ok(links.some((href) => href.endsWith("image-credits.html")));
});

test("clicking a cell changes selection and writes a shareable URL", async () => {
  const page = mount();
  await page.ready();
  const doc = page.dom.window.document;
  doc.querySelector('[data-berry="blueberry-raw"]').click();
  assert.match(doc.getElementById("detail").textContent, /Blueberries/);
  assert.equal(page.calls.at(-1)[0], "push");
  assert.equal(page.calls.at(-1)[1], "/index.html?berry=blueberry-raw");
  assert.equal(doc.querySelector('[data-berry="blueberry-raw"]').getAttribute("aria-pressed"), "true");
});

test("basis toggle converts values without reloading and updates the URL", async () => {
  const page = mount();
  const app = await page.ready();
  const doc = page.dom.window.document;
  doc.querySelector('[data-basis="serving"]').click();
  assert.equal(app.state.basis, "serving");
  assert.match(doc.getElementById("detail").textContent, /At per 175 mL \(derived\)/);
  assert.match(doc.querySelector(".nutrients caption").textContent, /Per 175 mL serving/);
  assert.equal(doc.querySelector('[data-basis="serving"]').getAttribute("aria-pressed"), "true");
  assert.match(page.calls.at(-1)[1], /basis=serving/);
});

test("deep links select the requested berry and serving basis", async () => {
  const page = mount("?berry=blueberry-raw&basis=serving");
  const app = await page.ready();
  const doc = page.dom.window.document;
  assert.equal(app.state.berryId, "blueberry-raw");
  assert.match(doc.getElementById("detail").textContent, /Blueberries/);
  assert.equal(doc.querySelector('[data-basis="serving"]').getAttribute("aria-pressed"), "true");
  assert.match(doc.getElementById("detail").textContent, /derived, not independently reported/);
});

test("filters narrow the grid and keep the count in sync", async () => {
  const page = mount();
  const app = await page.ready();
  const doc = page.dom.window.document;
  const search = doc.getElementById("berry-search");
  search.value = "strawberry";
  search.dispatchEvent(new page.dom.window.Event("input"));
  assert.equal(doc.querySelectorAll(".berry-cell").length, 4);
  assert.equal(app.state.query, "strawberry");
  assert.match(doc.querySelector(".count").textContent, /4 of 34/);
  const group = doc.getElementById("group-filter");
  group.value = "Vaccinium";
  group.dispatchEvent(new page.dom.window.Event("change"));
  assert.equal(doc.querySelectorAll(".berry-cell").length, 0);
  assert.match(doc.querySelector(".empty-state").textContent, /No records match/);
});

test("rendered page contains no disease or health-effect claims", async () => {
  const page = mount();
  await page.ready();
  const text = page.dom.window.document.body.textContent.toLowerCase();
  for (const phrase of ["anemia", "anaemia", "lowers cholesterol", "prevents disease", "detox", "superfood"]) {
    assert.ok(!text.includes(phrase), `unsupported phrase: ${phrase}`);
  }
});
