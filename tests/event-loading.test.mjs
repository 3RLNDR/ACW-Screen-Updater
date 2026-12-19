import test from "node:test";
import assert from "node:assert/strict";
import eventLoading from "../public/event-loading.js";
const { createEventLoader, fetchJson, loadVideoConfig } = eventLoading;

const payload = { fetchedAt: "2026-12-19T10:00:00Z", items: [{ title: "Live show", isClass: false }] };
const response = (body) => ({ ok: true, json: async () => body });
function storage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value)
  };
}
function loader(fetchImpl, store = storage()) {
  return createEventLoader({
    url: "https://example.test/acw/events.json",
    storage: store, fetchImpl, timeoutMs: 30, retryDelays: []
  });
}

test("successful loading saves the validated payload", async () => {
  const store = storage();
  const events = loader(async () => response(payload), store);
  assert.deepEqual((await events.load()).payload, payload);
  assert.deepEqual(loader(async () => { throw Error("offline"); }, store).getCurrent(), payload);
});

test("network failure retains the last live events and shares overlapping requests", async () => {
  let calls = 0;
  let fail = false;
  const events = loader(async () => {
    calls++;
    if (fail) throw Error("offline");
    return response(payload);
  });
  await events.load();
  fail = true;
  const first = events.load(true);
  const second = events.load(true);
  assert.equal(first, second);
  const result = await first;
  assert.deepEqual(result.payload, payload);
  assert.equal(result.source, "cached");
  assert.equal(calls, 2);
});

test("a stalled response body times out and retries are bounded", async () => {
  let calls = 0;
  await assert.rejects(fetchJson("https://example.test", {
    fetchImpl: async () => {
      calls++;
      return { ok: true, json: () => new Promise(() => {}) };
    },
    timeoutMs: 15, retryDelays: [0, 0]
  }), /timed out/i);
  assert.equal(calls, 3);
});

test("malformed responses never replace or cache valid events", async () => {
  const store = storage();
  let body = payload;
  const events = loader(async () => response(body), store);
  await events.load();
  for (body of [null, {}, { items: [null] }, { items: [{ title: 5 }] }, { items: [], lastError: "scrape failed" }]) {
    const result = await events.load();
    assert.equal(result.source, "cached");
    assert.deepEqual(result.payload, payload);
  }
  assert.deepEqual(loader(async () => response({}), store).getCurrent(), payload);
});

test("a valid empty list is shown as empty and can recover after restart", async () => {
  const store = storage();
  const events = loader(async () => response({ items: [] }), store);
  assert.deepEqual((await events.load()).payload.items, []);
  const restarted = loader(async () => { throw Error("offline"); }, store);
  assert.deepEqual((await restarted.load()).payload.items, []);
  assert.equal((await restarted.load()).source, "cached");
});

test("video configuration failure does not prevent event loading", async () => {
  const events = loader(async () => response(payload));
  const video = loadVideoConfig("https://example.test/screen-config.txt", {
    fetchImpl: async () => { throw Error("offline"); }, timeoutMs: 15, retryDelays: []
  });
  assert.deepEqual((await events.load()).payload, payload);
  await assert.rejects(video, /offline/);
});

test("a transient failure is retried and a later success is returned", async () => {
  let calls = 0;
  const result = await fetchJson("https://example.test", {
    fetchImpl: async () => {
      if (++calls === 1) throw Error("temporary failure");
      return response(payload);
    },
    timeoutMs: 100, retryDelays: [0]
  });
  assert.deepEqual(result, payload);
  assert.equal(calls, 2);
});

test("unusable storage and invalid cached data do not prevent loading", async () => {
  const broken = {
    getItem() { throw Error("disabled"); },
    setItem() { throw Error("full"); }
  };
  assert.deepEqual((await loader(async () => response(payload), broken).load()).payload, payload);
  const corrupt = { getItem: () => '{"items":[null]}' };
  const events = loader(async () => { throw Error("offline"); }, corrupt);
  assert.equal(events.getCurrent(), null);
  assert.equal((await events.load()).source, "unavailable");
});
