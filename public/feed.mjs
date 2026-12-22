// Each host declares its capabilities at the same relative path as the page.
async function readJson(path) {
  const response = await fetch(path, { cache: "no-store", signal: AbortSignal.timeout(60000) });
  if (!response.ok) throw new Error(`Request failed with ${response.status}`);
  return response.json();
}

export async function loadFeed(fullscreen, includeClasses) {
  const config = await readJson("./display-config.json");
  const { mode } = config;
  if (!["static", "events", "slides"].includes(mode)) throw new Error("Unknown display mode");
  const slides = fullscreen && mode === "slides";
  const path = mode === "static" ? "./events.json"
    : `./api/${slides ? "slides" : "events"}?includeClasses=${includeClasses}`;
  const payload = await readJson(path);
  const entries = slides ? payload.slides : payload.items;
  if (!Array.isArray(entries) || entries.some(item => !item?.title ||
      (slides && !["video", "event"].includes(item.type)))) {
    throw new Error("Invalid display data");
  }
  if (!entries.length && payload.lastError) throw new Error(payload.lastError);
  return { config, payload };
}
