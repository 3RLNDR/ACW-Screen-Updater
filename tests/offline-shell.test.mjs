import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

test("the offline shell serves the Pages subdirectory without intercepting event requests", async () => {
  const handlers = {};
  const saved = new Map();
  const scope = "https://example.test/acw/";
  const cache = {
    async addAll(urls) {
      for (const request of urls) saved.set(request.url, new Response(`cached ${request.url}`));
    },
    async put(key, response) { saved.set(key, response); },
    async match(key) { return saved.get(key)?.clone(); }
  };
  const self = {
    registration: { scope },
    addEventListener: (name, handler) => { handlers[name] = handler; },
    skipWaiting: async () => {},
    clients: { claim: async () => {} }
  };
  let offline = false;
  const context = vm.createContext({
    self, URL, Request, AbortController, setTimeout, clearTimeout,
    caches: { open: async () => cache },
    fetch: async () => {
      if (offline) throw Error("offline");
      return new Response("network");
    }
  });
  vm.runInContext(fs.readFileSync(new URL("../public/sw.js", import.meta.url), "utf8"), context);
  let install;
  handlers.install({ waitUntil: (promise) => { install = promise; } });
  await install;
  offline = true;
  let result;
  handlers.fetch({
    request: new Request(`${scope}fullscreen.html?theme=midnight`),
    respondWith: (promise) => { result = promise; }
  });
  assert.equal(await (await result).text(), `cached ${scope}fullscreen.html`);
  result = undefined;
  handlers.fetch({
    request: new Request(`${scope}events.json`),
    respondWith: (promise) => { result = promise; }
  });
  assert.equal(result, undefined);
});
