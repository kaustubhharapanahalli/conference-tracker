// The theme switch: System (follow the operating system), Light or Dark.
// tokens.css holds both themes; dark follows prefers-color-scheme unless
// <html data-theme="light|dark"> forces one. The inline script in index.html's
// <head> applies the saved choice before first paint, so nothing flashes.

/** Choices in display order; System is the default. */
export const THEMES = [["system", "System"], ["light", "Light"], ["dark", "Dark"]];
/** localStorage key; the inline <head> script reads the same key. */
export const THEME_KEY = "conftrack.theme";

/** A stored value as a choice; anything unknown means System. */
export const parseTheme = (x) => (THEMES.some(([k]) => k === x) ? x : "system");

/** The data-theme value for a choice, or null to follow the operating system. */
export const themeAttr = (t) => (t === "light" || t === "dark" ? t : null);

/** The saved choice; storage that is missing or refuses access reads as System. */
export function readTheme(storage) {
  try {
    return parseTheme(storage ? storage.getItem(THEME_KEY) : null);
  } catch {
    return "system";
  }
}

/** Save a choice. System is the default, so it is stored as nothing. Never throws. */
export function saveTheme(storage, t) {
  try {
    if (parseTheme(t) === "system") storage.removeItem(THEME_KEY);
    else storage.setItem(THEME_KEY, t);
  } catch {
    // Private modes may refuse storage; the choice then lasts until reload.
  }
}

/** Set or clear <html data-theme>. */
export function applyTheme(t, root = document.documentElement) {
  const a = themeAttr(parseTheme(t));
  if (a) root.dataset.theme = a;
  else delete root.dataset.theme;
}

/**
 * Put a "Theme" select into `host` (the footer) and wire it up.
 * Returns the select, so callers and tests can find it.
 */
export function mountThemeSwitch(host, storage = globalThis.localStorage) {
  if (!host || host.querySelector("#theme")) return host && host.querySelector("#theme");
  const current = readTheme(storage);
  const sel = document.createElement("select");
  sel.id = "theme";
  for (const [k, label] of THEMES) {
    const o = document.createElement("option");
    o.value = k;
    o.textContent = label;
    o.selected = k === current;
    sel.append(o);
  }
  sel.addEventListener("change", () => {
    saveTheme(storage, sel.value);
    applyTheme(sel.value);
  });
  const lab = document.createElement("label");
  lab.className = "theme-pick";
  lab.append("Theme ", sel);
  const p = document.createElement("p");
  p.className = "theme-row";
  p.append(lab);
  host.prepend(p);
  applyTheme(current);
  return sel;
}
