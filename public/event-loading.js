// Shared by the dashboard and fullscreen page. Kept as a classic script for file previews.
(function (root) {
  function safeStorage() {
    return {
      getItem(key) {
        try { return root.localStorage.getItem(key); } catch { return null; }
      },
      setItem(key, value) {
        try { root.localStorage.setItem(key, value); } catch { /* Storage is optional. */ }
      }
    };
  }

  function registerOfflineShell() {
    try {
      if (root.location?.protocol === "https:" || root.location?.hostname === "localhost") {
        if ("serviceWorker" in root.navigator) {
          root.navigator.serviceWorker.register(new URL("./sw.js", root.location.href))
            .catch(() => { /* Offline shell is optional on unsupported hosts. */ });
        }
      }
    } catch { /* Some browser settings disable service workers. */ }
  }

  function validateEvents(payload) {
    if (!payload || typeof payload !== "object" || payload.lastError ||
        !Array.isArray(payload.items) ||
        (payload.fetchedAt != null && typeof payload.fetchedAt !== "string") ||
        (payload.sourceUrl != null && typeof payload.sourceUrl !== "string")) {
      throw new Error("Invalid event data");
    }
    const textFields = ["category", "dateText", "startTime", "cost", "status",
      "link", "imageLocal", "qrLocal"];
    for (const item of payload.items) {
      if (!item || typeof item !== "object" || Array.isArray(item) ||
          typeof item.title !== "string" || !item.title.trim() ||
          textFields.some((key) => item[key] != null && typeof item[key] !== "string") ||
          (item.isClass != null && typeof item.isClass !== "boolean") ||
          (item.meta != null && (!Array.isArray(item.meta) ||
            item.meta.some((value) => typeof value !== "string")))) {
        throw new Error("Invalid event entry");
      }
    }
    return payload;
  }

  function resolveAssetUrl(value, base) {
    if (!value || typeof value !== "string") return null;
    try {
      const url = new URL(value, base);
      return ["http:", "https:", "data:"].includes(url.protocol) ||
        (url.protocol === "file:" && new URL(base).protocol === "file:") ? url.href : null;
    } catch {
      return null;
    }
  }

  async function fetchJson(url, options = {}) {
    const {
      fetchImpl = root.fetch.bind(root),
      timeoutMs = 8000,
      retryDelays = [500, 1000],
      validate = (value) => value
    } = options;
    let lastError;
    for (let attempt = 0; attempt <= retryDelays.length; attempt++) {
      if (attempt) {
        await new Promise((resolve) => setTimeout(resolve, retryDelays[attempt - 1]));
      }
      const controller = typeof AbortController === "function" ? new AbortController() : null;
      let timer;
      try {
        const timeout = new Promise((_, reject) => {
          timer = setTimeout(() => {
            reject(new Error("Request timed out"));
            if (controller) controller.abort();
          }, timeoutMs);
        });
        const request = (async () => {
          const response = await fetchImpl(url, {
            cache: "no-store",
            ...(controller ? { signal: controller.signal } : {})
          });
          if (!response.ok) throw new Error(`Request failed (${response.status})`);
          return validate(await response.json());
        })();
        return await Promise.race([request, timeout]);
      } catch (error) {
        lastError = error;
      } finally {
        clearTimeout(timer);
      }
    }
    throw lastError;
  }

  function createEventLoader({ url, storage, ...options }) {
    const key = `acw:events:v1:${url}`;
    let current = null;
    let pending = null;
    try {
      const saved = storage && storage.getItem(key);
      if (saved) current = validateEvents(JSON.parse(saved));
    } catch {
      // Storage can be unavailable or contain an invalid old value.
    }

    function load(force = false) {
      if (pending) return pending;
      const requestUrl = new URL(url);
      if (force) requestUrl.searchParams.set("_", Date.now().toString());
      pending = (async () => {
        try {
          const payload = await fetchJson(requestUrl.toString(), { ...options, validate: validateEvents });
          current = payload;
          try {
            if (storage) storage.setItem(key, JSON.stringify(payload));
          } catch {
            // Keep the in-memory copy even if storage is full or disabled.
          }
          return { payload, source: "live" };
        } catch (error) {
          return { payload: current, source: current ? "cached" : "unavailable", error };
        }
      })().finally(() => { pending = null; });
      return pending;
    }

    return { load, getCurrent: () => current };
  }

  function validateVideoConfig(value) {
    if (!value || !Array.isArray(value.videos) || value.videos.some((video) =>
      !video || typeof video.src !== "string" || !video.src.trim() ||
      (video.title != null && typeof video.title !== "string") ||
      (video.id != null && typeof video.id !== "string") ||
      (video.durationSeconds != null && (!Number.isFinite(Number(video.durationSeconds)) ||
        Number(video.durationSeconds) <= 0)))) {
      throw new Error("Invalid video configuration");
    }
    return value;
  }

  function loadVideoConfig(url, options = {}) {
    return fetchJson(url, { ...options, validate: validateVideoConfig });
  }

  const api = { createEventLoader, fetchJson, loadVideoConfig, validateVideoConfig, validateEvents, safeStorage,
    registerOfflineShell, resolveAssetUrl };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.AcwEventLoading = api;
}(globalThis));
