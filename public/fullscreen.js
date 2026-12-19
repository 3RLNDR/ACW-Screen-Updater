import { buildStaticPlaylist, findSlideIndex } from "./slideshow-playlist.mjs?v=20261219";

const params = new URLSearchParams(window.location.search);
const { shouldIncludeClasses } = window.AcwDisplayOptions;
const { createEventLoader, loadVideoConfig, validateVideoConfig, resolveAssetUrl } = window.AcwEventLoading;
window.AcwEventLoading.registerOfflineShell();
const storage = window.AcwEventLoading.safeStorage();
const isFileProtocol = window.location.protocol === "file:";
const forcedDataMode = document.body.dataset.displayMode;
const dataMode = forcedDataMode || (isFileProtocol ? "preview" : "static");
const includeClasses = shouldIncludeClasses(params);
const slideDelayMs = Math.max(5000, Number.parseInt(params.get("delay") || "15000", 10) || 15000);
const keepAliveMs = Math.max(15000, Number.parseInt(params.get("keepAliveMs") || "30000", 10) || 30000);
const assetBase = window.location.href;
const fullscreenThemeStorageKey = "fullscreenTheme";
const fullscreenTheme = params.get("theme") || storage.getItem(fullscreenThemeStorageKey) || "heritage";

document.body.dataset.fullscreenTheme = fullscreenTheme;
storage.setItem(fullscreenThemeStorageKey, fullscreenTheme);

const state = {
  items: [],
  currentIndex: 0,
  rotateTimer: null,
  refreshTimer: null,
  keepAliveTimer: null,
  progressTimer: null,
  progressStartedAt: 0
};

const refreshMs = 5 * 60 * 1000;
const eventLoader = createEventLoader({ url: buildStaticDataUrl(), storage });
let eventsPayload = null;
let videosPayload = { videos: [] };
let refreshRequest = null;
const videoStorageKey = `acw:videos:v1:${buildStaticVideoUrl()}`;
try {
  const savedVideos = storage.getItem(videoStorageKey);
  if (savedVideos) videosPayload = validateVideoConfig(JSON.parse(savedVideos));
} catch { /* Ignore an invalid saved configuration. */ }

const slideVideo = document.querySelector("#slideVideo");
const slideImage = document.querySelector("#slideImage");
const slidePoster = document.querySelector("#slidePoster");
const slideAvailability = document.querySelector("#slideAvailability");
const slideCategory = document.querySelector("#slideCategory");
const slideCounter = document.querySelector("#slideCounter");
const slideTitle = document.querySelector("#slideTitle");
const slideDate = document.querySelector("#slideDate");
const slideDateNote = document.querySelector("#slideDateNote");
const slideDetails = document.querySelector("#slideDetails");
const slideQrPanel = document.querySelector("#slideQrPanel");
const slideQrImage = document.querySelector("#slideQrImage");
const slideQrLink = document.querySelector("#slideQrLink");
const slideProgress = document.querySelector("#slideProgress");
const slideProgressBar = document.querySelector("#slideProgressBar");
const keepAlivePulse = document.querySelector("#keepAlivePulse");
const keepAliveVideo = document.querySelector("#keepAliveVideo");

function buildStaticDataUrl(force = false) {
  const dataUrl = new URL("./events.json", window.location.href);
  if (force) {
    dataUrl.searchParams.set("_", Date.now().toString());
  }
  return dataUrl.toString();
}

function buildStaticVideoUrl(force = false) {
  const dataUrl = new URL("./screen-config.txt", window.location.href);
  if (force) {
    dataUrl.searchParams.set("_", Date.now().toString());
  }
  return dataUrl.toString();
}

function normalizeAssetUrl(value) {
  return resolveAssetUrl(value, assetBase);
}

function normalizeDisplayText(value) {
  return String(value || "").replace(/Â£/g, "\u00A3").trim();
}

function getValidEventUrl(value) {
  if (!value) {
    return null;
  }

  try {
    const url = new URL(value, window.location.href);
    if (url.protocol !== "http:" && url.protocol !== "https:") {
      return null;
    }
    return url.toString();
  } catch {
    return null;
  }
}

function formatQrLinkLabel(eventUrl) {
  try {
    const url = new URL(eventUrl);
    return `${url.host}${url.pathname === "/" ? "" : url.pathname}`;
  } catch {
    return eventUrl;
  }
}

function updateQrPanel(item) {
  if (!slideQrPanel || !slideQrImage || !slideQrLink) {
    return;
  }

  const eventUrl = getValidEventUrl(item?.link);
  const qrLocalUrl = normalizeAssetUrl(item?.qrLocal);

  if (!eventUrl) {
    slideQrPanel.hidden = true;
    slideQrPanel.dataset.qrStatus = "hidden";
    slideQrImage.hidden = true;
    slideQrImage.removeAttribute("src");
    slideQrImage.alt = "";
    slideQrImage.onload = null;
    slideQrImage.onerror = null;
    slideQrLink.removeAttribute("href");
    slideQrLink.textContent = "";
    return;
  }

  slideQrPanel.hidden = false;
  slideQrImage.alt = `QR code for ${item.title || "event details"}`;
  slideQrLink.href = eventUrl;
  slideQrLink.textContent = formatQrLinkLabel(eventUrl);
  slideQrImage.onload = null;
  slideQrImage.onerror = null;

  if (!qrLocalUrl) {
    slideQrPanel.dataset.qrStatus = "unavailable";
    slideQrImage.hidden = true;
    slideQrImage.removeAttribute("src");
    return;
  }

  slideQrPanel.dataset.qrStatus = "loading";
  slideQrImage.hidden = false;
  slideQrImage.removeAttribute("src");
  slideQrImage.onload = () => {
    slideQrPanel.dataset.qrStatus = "ready";
  };
  slideQrImage.onerror = () => {
    slideQrPanel.dataset.qrStatus = "unavailable";
    slideQrImage.hidden = true;
    slideQrImage.removeAttribute("src");
  };
  slideQrImage.src = qrLocalUrl;
}

function escapeSvgText(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function getTheme(category, isClass) {
  if (isClass) {
    return { start: "#335042", end: "#78a88c", label: "WORKSHOP" };
  }

  switch ((category || "").trim().toLowerCase()) {
    case "theatre and performance":
      return { start: "#64281b", end: "#c66b37", label: "STAGE" };
    case "music":
      return { start: "#18404b", end: "#2f8f98", label: "LIVE" };
    case "comedy":
      return { start: "#6c2440", end: "#d35f59", label: "COMEDY" };
    case "films":
      return { start: "#1f2840", end: "#5369a8", label: "SCREEN" };
    case "exhibitions":
      return { start: "#34553d", end: "#8cb36d", label: "GALLERY" };
    case "special events":
      return { start: "#5b3317", end: "#d2a14c", label: "SPECIAL" };
    case "talks":
      return { start: "#4a312e", end: "#b98267", label: "TALKS" };
    default:
      return { start: "#31463f", end: "#1d2523", label: "EVENT" };
  }
}

function buildFallbackImage(item) {
  const theme = getTheme(item.category, item.isClass);
  const title = escapeSvgText(item.title || "Upcoming event");
  const subtitle = escapeSvgText(item.dateText || "Arts Centre Washington");
  const svg = `
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900">
      <defs>
        <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stop-color="${theme.start}"/>
          <stop offset="100%" stop-color="${theme.end}"/>
        </linearGradient>
      </defs>
      <rect width="1600" height="900" fill="url(#g)"/>
      <circle cx="1410" cy="120" r="260" fill="rgba(255,255,255,0.10)"/>
      <path d="M220 900 L460 0 L560 0 L320 900 Z" fill="rgba(255,255,255,0.08)"/>
      <text x="100" y="140" fill="rgba(255,255,255,0.86)" font-size="42" font-family="Arial, sans-serif" letter-spacing="8">${theme.label}</text>
      <text x="100" y="335" fill="#ffffff" font-size="110" font-weight="700" font-family="Georgia, serif">${title}</text>
      <text x="100" y="415" fill="rgba(255,255,255,0.9)" font-size="44" font-family="Arial, sans-serif">${subtitle}</text>
    </svg>
  `;

  return `data:image/svg+xml;charset=UTF-8,${encodeURIComponent(svg)}`;
}

function getFallbackItems() {
  const items = [
    {
      title: "Wired",
      category: "Theatre and Performance",
      isClass: false,
      dateText: "16 Apr 2026",
      startTime: "7pm",
      cost: "£12",
      status: "",
      meta: ["Suitable for ages 11+"],
      imageLocal: null
    },
    {
      title: "10CCLO",
      category: "Music",
      isClass: false,
      dateText: "17 - 18 Apr 2026",
      startTime: "7:30pm",
      cost: "£18",
      status: "Limited Availability",
      meta: ["Live music performance"],
      imageLocal: null
    },
    {
      title: "Creative Sketchbook Club",
      category: "Adult Workshops and Activities",
      isClass: true,
      dateText: "20 Apr 2026",
      startTime: "6pm",
      cost: "£8",
      status: "",
      meta: ["Weekly creative class"],
      imageLocal: null
    }
  ];

  return items.filter((item) => includeClasses || !item.isClass);
}

function normalizeCompareText(value) {
  return String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "");
}

function isExhibition(item) {
  return normalizeCompareText(item?.category) === "exhibitions";
}

function getExhibitionDateRange(item) {
  const primaryMeta = Array.isArray(item?.meta) ? item.meta.find((value) => String(value || "").trim()) : "";
  return normalizeDisplayText(primaryMeta);
}

function getSlideDateContent(item) {
  const defaultDate = normalizeDisplayText(item?.dateText) || "Date to be confirmed";

  if (!isExhibition(item)) {
    return { primary: defaultDate, note: "" };
  }

  const exhibitionRange = getExhibitionDateRange(item);
  if (!exhibitionRange) {
    return { primary: defaultDate, note: "" };
  }

  return {
    primary: exhibitionRange,
    note: defaultDate ? `Open until ${defaultDate}` : ""
  };
}

function setAvailabilityBadge(status) {
  const normalized = String(status || "").trim().toLowerCase();
  slideAvailability.hidden = true;
  slideAvailability.textContent = "";
  slideAvailability.className = "fullscreen-availability";

  if (normalized === "limited availability") {
    slideAvailability.hidden = false;
    slideAvailability.textContent = "Limited Availability";
    slideAvailability.classList.add("is-limited");
    return;
  }

  if (normalized === "sold out") {
    slideAvailability.hidden = false;
    slideAvailability.textContent = "Sold Out";
    slideAvailability.classList.add("is-sold-out");
  }
}

function fitTitleToFiveLines() {
  slideTitle.style.fontSize = "";
  slideTitle.style.lineHeight = "";

  const titleLength = slideTitle.textContent.trim().length;
  const hasVisibleQr = Boolean(slideQrPanel && !slideQrPanel.hidden);
  const computed = window.getComputedStyle(slideTitle);
  let fontSize = Number.parseFloat(computed.fontSize);

  if (hasVisibleQr && titleLength >= 60) {
    fontSize = Math.min(fontSize, 64);
  }

  if (hasVisibleQr && titleLength >= 80) {
    fontSize = Math.min(fontSize, 56);
  }

  if (titleLength >= 100) {
    fontSize = Math.min(fontSize, 50);
  }

  slideTitle.style.fontSize = `${fontSize}px`;
  slideTitle.style.lineHeight = "0.95";

  let measuredLineHeight = Number.parseFloat(window.getComputedStyle(slideTitle).lineHeight);
  if (!Number.isFinite(measuredLineHeight)) {
    measuredLineHeight = fontSize * 0.95;
  }

  const maxLines = hasVisibleQr ? 4 : 5;
  const maxHeight = measuredLineHeight * maxLines + 2;

  while (slideTitle.offsetHeight > maxHeight && fontSize > 40) {
    fontSize -= 2;
    slideTitle.style.fontSize = `${fontSize}px`;
    slideTitle.style.lineHeight = "0.95";
  }
}

function restartProgressBar(durationMs = slideDelayMs) {
  if (!slideProgress || !slideProgressBar) {
    return;
  }

  const shouldAnimate = state.items.length > 1;
  slideProgress.hidden = !shouldAnimate;
  clearInterval(state.progressTimer);

  if (!shouldAnimate) {
    slideProgressBar.style.width = "100%";
    return;
  }

  state.progressStartedAt = Date.now();
  slideProgressBar.style.width = "2%";

  state.progressTimer = setInterval(() => {
    const elapsed = Date.now() - state.progressStartedAt;
    const progress = Math.max(2, Math.min(100, (elapsed / durationMs) * 100));
    slideProgressBar.style.width = `${progress}%`;
  }, 100);
}

function stopVideoSlide() {
  if (!slideVideo) {
    return;
  }

  slideVideo.pause();
  slideVideo.onended = null;
  slideVideo.onerror = null;
  slideVideo.removeAttribute("src");
  slideVideo.load();
}

function scheduleAdvance(durationMs) {
  clearTimeout(state.rotateTimer);
  restartProgressBar(durationMs);
  if (state.items.length <= 1) {
    return;
  }

  state.rotateTimer = setTimeout(() => {
    const nextIndex = (state.currentIndex + 1) % state.items.length;
    renderSlide(nextIndex);
  }, durationMs);
}

function renderEventSlide(index, item) {
  document.body.setAttribute("data-slide-type", "event");
  stopVideoSlide();
  const imageSource = normalizeAssetUrl(item.imageLocal) || buildFallbackImage(item);
  const theme = getTheme(item.category, item.isClass);

  if (slideVideo) {
    slideVideo.hidden = true;
  }
  slidePoster.style.background = `linear-gradient(135deg, ${theme.start}, ${theme.end})`;
  slidePoster.hidden = false;
  slideImage.hidden = false;
  slideImage.src = imageSource;
  slideImage.alt = item.title || "Event artwork";
  slideImage.onerror = () => {
    slideImage.hidden = true;
    slideImage.removeAttribute("src");
  };

  slideCategory.textContent = item.category || "Event";
  setAvailabilityBadge(item.status);
  slideTitle.textContent = item.title || "Untitled event";
  const dateContent = getSlideDateContent(item);
  slideDate.textContent = dateContent.primary;
  if (slideDateNote) {
    slideDateNote.hidden = !dateContent.note;
    slideDateNote.textContent = dateContent.note;
  }
  slideDetails.innerHTML = "";
  const detailValues = [item.category, item.startTime, item.cost].filter(Boolean);
  detailValues.forEach((value) => {
    const pill = document.createElement("span");
    pill.className = "fullscreen-detail-pill";
    pill.textContent = normalizeDisplayText(value);
    slideDetails.appendChild(pill);
  });
  updateQrPanel(item);
  slideCounter.textContent = `${index + 1} / ${state.items.length}`;
  scheduleAdvance(slideDelayMs);
  requestAnimationFrame(() => fitTitleToFiveLines());
}

function renderVideoSlide(index, item) {
  if (!slideVideo) {
    renderSlide((index + 1) % state.items.length);
    return;
  }

  const videoUrl = normalizeAssetUrl(item.src);
  if (!videoUrl) {
    renderSlide((index + 1) % state.items.length);
    return;
  }

  document.body.setAttribute("data-slide-type", "video");
  slideImage.hidden = true;
  slideImage.removeAttribute("src");
  slidePoster.hidden = true;
  slideVideo.hidden = false;
  slideAvailability.hidden = true;
  slideQrPanel.hidden = true;
  slideQrPanel.dataset.qrStatus = "hidden";
  slideCategory.textContent = "Video";
  slideTitle.textContent = item.title || "Video";
  slideDate.textContent = "Playing now";
  if (slideDateNote) {
    slideDateNote.hidden = true;
    slideDateNote.textContent = "";
  }
  slideDetails.innerHTML = "";
  const detail = document.createElement("span");
  detail.className = "fullscreen-detail-pill";
  detail.textContent = "Video";
  slideDetails.appendChild(detail);
  slideCounter.textContent = `${index + 1} / ${state.items.length}`;
  requestAnimationFrame(() => fitTitleToFiveLines());

  slideVideo.muted = false;
  slideVideo.volume = 1;
  slideVideo.src = videoUrl;
  slideVideo.onended = () => renderSlide((state.currentIndex + 1) % state.items.length);
  slideVideo.onerror = () => renderSlide((state.currentIndex + 1) % state.items.length);
  slideVideo.play().catch(() => {
    renderSlide((state.currentIndex + 1) % state.items.length);
  });

  const durationMs = Math.max(5000, (Number(item.durationSeconds) || 30) * 1000);
  scheduleAdvance(durationMs);
}

function renderSlide(index) {
  if (!state.items.length) {
    return;
  }

  state.currentIndex = index;
  const item = state.items[index];

  if (item.type === "video") {
    renderVideoSlide(index, item);
    return;
  }

  renderEventSlide(index, item);
}

function renderPayload() {
  const previousLength = state.items.length;
  const currentSlide = state.items[state.currentIndex];
  state.items = buildStaticPlaylist(eventsPayload, videosPayload, includeClasses);
  if (!state.items.length) {
    clearTimeout(state.rotateTimer);
    clearInterval(state.progressTimer);
    stopVideoSlide();
    document.body.setAttribute("data-slide-type", "event");
    slideVideo.hidden = true;
    slideImage.hidden = true;
    slidePoster.hidden = true;
    slideQrPanel.hidden = true;
    slideAvailability.hidden = true;
    slideProgress.hidden = true;
    slideCategory.textContent = "Events";
    slideCounter.textContent = "";
    slideTitle.textContent = "No upcoming events";
    slideDate.textContent = "Please check again later.";
    if (slideDateNote) slideDateNote.hidden = true;
    slideDetails.innerHTML = "";
    return;
  }
  const index = findSlideIndex(state.items, currentSlide);
  if (index >= 0 && JSON.stringify(state.items[index]) === JSON.stringify(currentSlide)) {
    state.currentIndex = index;
    slideCounter.textContent = `${index + 1} / ${state.items.length}`;
    // Keep the current slide and its timer running on an unchanged refresh.
    if (previousLength <= 1 && state.items.length > 1) {
      const duration = currentSlide.type === "video"
        ? Math.max(5000, (Number(currentSlide.durationSeconds) || 30) * 1000)
        : slideDelayMs;
      scheduleAdvance(duration);
    } else if (state.items.length <= 1) {
      clearTimeout(state.rotateTimer);
      restartProgressBar();
    }
    return;
  }
  renderSlide(Math.max(0, index));
}

function loadEvents(force = false) {
  if (refreshRequest) return refreshRequest;
  if (dataMode === "preview") {
    eventsPayload = { items: getFallbackItems() };
    renderPayload();
    return Promise.resolve();
  }
  // Each response can update the display as soon as it arrives.
  const events = eventLoader.load(force).then(({ payload, source }) => {
    if (source === "live") {
      eventsPayload = payload;
      renderPayload();
    } else if (!eventsPayload) {
      slideTitle.textContent = "Events unavailable";
      slideDate.textContent = "Reconnecting automatically.";
    }
  });
  const videos = loadVideoConfig(buildStaticVideoUrl(force)).then((payload) => {
    videosPayload = payload;
    storage.setItem(videoStorageKey, JSON.stringify(payload));
    if (eventsPayload) renderPayload();
  }).catch(() => {
    // Retain the last working video configuration during a connection failure.
  });
  refreshRequest = Promise.all([events, videos]).finally(() => { refreshRequest = null; });
  return refreshRequest;
}

function startRefreshLoop() {
  clearInterval(state.refreshTimer);
  state.refreshTimer = setInterval(() => loadEvents(true), refreshMs);
}

function emitKeepAlive() {
  const heartbeat = Date.now().toString();
  ["mousemove", "pointermove", "touchmove"].forEach((eventName) => {
    window.dispatchEvent(new Event(eventName));
    document.dispatchEvent(new Event(eventName));
  });

  if (keepAlivePulse) {
    keepAlivePulse.dataset.heartbeat = heartbeat;
    keepAlivePulse.textContent = heartbeat;
  }
}

function startKeepAliveLoop() {
  clearInterval(state.keepAliveTimer);
  emitKeepAlive();
  state.keepAliveTimer = setInterval(emitKeepAlive, keepAliveMs);
}

async function startKeepAliveVideo() {
  if (!keepAliveVideo || typeof HTMLCanvasElement === "undefined") {
    return;
  }

  const canvas = document.createElement("canvas");
  canvas.width = 2;
  canvas.height = 2;

  const context = canvas.getContext("2d");
  if (!context || typeof canvas.captureStream !== "function") {
    return;
  }

  let frame = 0;
  const drawFrame = () => {
    frame += 1;
    context.fillStyle = frame % 2 === 0 ? "#000000" : "#010101";
    context.fillRect(0, 0, canvas.width, canvas.height);
  };

  drawFrame();
  setInterval(drawFrame, 1000);

  try {
    keepAliveVideo.srcObject = canvas.captureStream(1);
    await keepAliveVideo.play();
  } catch (error) {
    keepAlivePulse.dataset.videoKeepAlive = `failed:${error.message}`;
  }
}

if (dataMode !== "preview" && eventLoader.getCurrent()) {
  eventsPayload = eventLoader.getCurrent();
  renderPayload();
}
loadEvents();
startRefreshLoop();
startKeepAliveLoop();
startKeepAliveVideo();
