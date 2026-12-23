const storageKey = "fullscreenTheme";

export function selectedTheme(params) {
  return params.get("theme") || localStorage.getItem(storageKey) || "acw";
}

export function saveTheme(theme) {
  localStorage.setItem(storageKey, theme);
}
