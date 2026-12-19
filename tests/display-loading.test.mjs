import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import loading from "../public/event-loading.js";
import { buildStaticPlaylist, findSlideIndex } from "../public/slideshow-playlist.mjs";

function element() {
  const children = [];
  return {
    dataset: {}, style: {}, hidden: false, textContent: "", children,
    classList: { add() {}, toggle() {} },
    setAttribute() {}, removeAttribute() {}, addEventListener() {}, remove() {},
    appendChild(child) { children.push(child); },
    querySelector() { return element(); },
    pause() {}, load() {}, play() { return Promise.resolve(); },
    content: { cloneNode: () => ({ querySelector: () => element() }) }
  };
}

function display(file, fetchImpl, store = new Map()) {
  const elements = new Map();
  const document = {
    body: { dataset: {}, setAttribute() {} },
    querySelector(selector) {
      if (selector === "#keepAliveVideo" || selector === "#keepAlivePulse") return null;
      if (!elements.has(selector)) elements.set(selector, element());
      return elements.get(selector);
    },
    createElement: element, dispatchEvent() {}
  };
  const storage = {
    getItem: (key) => store.get(key) ?? null,
    setItem: (key, value) => store.set(key, value)
  };
  const options = { fetchImpl, timeoutMs: 2000, retryDelays: [] };
  const window = {
    location: new URL(`https://example.test/acw/${file === "app.js" ? "index" : "fullscreen"}.html`),
    dispatchEvent() {},
    AcwDisplayOptions: {
      shouldIncludeClasses: () => true,
      buildFullscreenUrl: (href) => new URL("./fullscreen.html", href)
    },
    AcwEventLoading: {
      safeStorage: () => storage, registerOfflineShell() {}, resolveAssetUrl: loading.resolveAssetUrl,
      validateVideoConfig: loading.validateVideoConfig,
      createEventLoader: (args) => loading.createEventLoader({ ...args, ...options }),
      loadVideoConfig: (url) => loading.loadVideoConfig(url, options)
    }
  };
  let timerId = 0;
  const context = vm.createContext({
    window, document, URL, URLSearchParams, Event, buildStaticPlaylist, findSlideIndex,
    setTimeout: () => ++timerId, clearTimeout() {}, setInterval: () => ++timerId, clearInterval() {},
    requestAnimationFrame() {}, console
  });
  let source = fs.readFileSync(new URL(`../public/${file}`, import.meta.url), "utf8");
  if (file === "fullscreen.js") source = source.replace(/^import .*;\s*/, "");
  vm.runInContext(source, context);
  return { elements, run: (code) => vm.runInContext(code, context) };
}

const response = (body) => ({ ok: true, json: async () => body });
const tick = () => new Promise((resolve) => setImmediate(resolve));

test("fullscreen renders events before video configuration finishes and keeps them on failure", async () => {
  let failVideo;
  const video = new Promise((_, reject) => { failVideo = reject; });
  let offline = false;
  const view = display("fullscreen.js", async (url) => {
    if (url.includes("screen-config.txt")) return video;
    if (offline) throw Error("offline");
    return response({ items: [{ title: "Live show", link: "https://example.test/show" }] });
  });
  await tick();
  assert.equal(view.elements.get("#slideTitle").textContent, "Live show");
  failVideo(Error("offline"));
  await view.run("refreshRequest");
  offline = true;
  await view.run("loadEvents(true)");
  assert.equal(view.elements.get("#slideTitle").textContent, "Live show");
});

test("dashboard restores saved events immediately and reports a failed connection", async () => {
  const store = new Map();
  const first = display("app.js", async () => response({
    items: [{ title: "Live show", isClass: false }], fetchedAt: "2026-12-19T10:00:00Z"
  }), store);
  await first.run("eventsRequest");
  const restarted = display("app.js", async () => { throw Error("offline"); }, store);
  assert.equal(restarted.elements.get("#eventCount").textContent, "1");
  await restarted.run("eventsRequest");
  assert.equal(restarted.run("state.items[0].title"), "Live show");
  assert.match(restarted.elements.get("#sourceStatus").textContent, /Showing saved events/);
});

test("fullscreen keeps the current slide and timer when refreshed events move", async () => {
  const first = { title: "First", link: "https://example.test/first" };
  const second = { title: "Second", link: "https://example.test/second" };
  let items = [first, second];
  const view = display("fullscreen.js", async (url) => response(
    url.includes("screen-config.txt") ? { videos: [] } : { items }
  ));
  await view.run("refreshRequest");
  view.run("renderSlide(1)");
  const timer = view.run("state.rotateTimer");
  items = [second, first];
  await view.run("loadEvents(true)");
  assert.equal(view.run("state.currentIndex"), 0);
  assert.equal(view.run("state.rotateTimer"), timer);
  assert.equal(view.elements.get("#slideTitle").textContent, "Second");
});

test("a late video configuration starts rotation for a single event", async () => {
  let completeVideo;
  const video = new Promise((resolve) => { completeVideo = resolve; });
  const view = display("fullscreen.js", async (url) => url.includes("screen-config.txt")
    ? video : response({ items: [{ title: "Live show" }] }));
  await tick();
  assert.equal(view.elements.get("#slideTitle").textContent, "Live show");
  completeVideo(response({ videos: [{ title: "Trailer", src: "cache/trailer.mp4" }] }));
  await view.run("refreshRequest");
  assert.equal(view.run("state.items.length"), 2);
  assert.ok(view.run("state.rotateTimer"));
});

test("fullscreen retains the saved video configuration when it cannot be refreshed", async () => {
  const store = new Map();
  const online = display("fullscreen.js", async (url) => response(url.includes("screen-config.txt")
    ? { videos: [{ title: "Trailer", src: "cache/trailer.mp4" }] }
    : { items: [{ title: "Live show" }] }), store);
  await online.run("refreshRequest");
  const offline = display("fullscreen.js", async () => { throw Error("offline"); }, store);
  assert.equal(offline.run("state.items.length"), 2);
  await offline.run("refreshRequest");
  assert.equal(offline.run("state.items[1].title"), "Trailer");
});
