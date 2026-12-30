/**
 * Client-side cover art manager.
 * Fetches art bytes over same-origin API with Authorization bearer header,
 * converts to Object URLs, and caches in memory and IndexedDB.
 * Extracts dominant palette color from the active cover art.
 */
import { store } from "./dom.js";

const MEMORY_CACHE = new Map();
const DB_NAME = "cadence_art_cache";
const STORE_NAME = "covers";

let dbPromise = null;

function getDB() {
  if (!dbPromise) {
    dbPromise = new Promise((resolve) => {
      if (!window.indexedDB) {
        resolve(null);
        return;
      }
      try {
        const req = indexedDB.open(DB_NAME, 1);
        req.onupgradeneeded = (e) => {
          const db = e.target.result;
          if (!db.objectStoreNames.contains(STORE_NAME)) {
            db.createObjectStore(STORE_NAME);
          }
        };
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => resolve(null);
      } catch (e) {
        resolve(null);
      }
    });
  }
  return dbPromise;
}

export async function getCoverArtUrl(ratingKey, size = 300, title = "", artist = "", strict = false) {
  if (!ratingKey) return null;
  const cacheKey = `${ratingKey}_${size}${strict ? "_s" : ""}`;

  if (MEMORY_CACHE.has(cacheKey)) {
    return MEMORY_CACHE.get(cacheKey);
  }

  // Check IndexedDB
  const db = await getDB();
  if (db) {
    try {
      const blob = await new Promise((resolve) => {
        const tx = db.transaction(STORE_NAME, "readonly");
        const getReq = tx.objectStore(STORE_NAME).get(cacheKey);
        getReq.onsuccess = () => resolve(getReq.result);
        getReq.onerror = () => resolve(null);
      });
      if (blob instanceof Blob) {
        // Purge legacy/failed SVG placeholders from cache
        if (blob.type === "image/svg+xml" || blob.size < 700) {
          try {
            const delTx = db.transaction(STORE_NAME, "readwrite");
            delTx.objectStore(STORE_NAME).delete(cacheKey);
          } catch (e) {}
        } else {
          const url = URL.createObjectURL(blob);
          MEMORY_CACHE.set(cacheKey, url);
          return url;
        }
      }
    } catch (e) {}
  }

  // Fetch from server
  const key = store.get("cadence.key") || "";
  try {
    const qs = new URLSearchParams({
      rating_key: String(ratingKey),
      size: String(size),
    });
    if (strict) qs.set("fallback", "none");
    if (title) qs.set("title", title);
    if (artist) qs.set("artist", artist);

    const res = await fetch(`/api/art?${qs.toString()}`, {
      headers: { Authorization: "Bearer " + key },
    });
    if (!res.ok) return null;
    const blob = await res.blob();

    // Cache actual cover art (never cache SVGs permanently)
    if (blob.type !== "image/svg+xml" && blob.size >= 700 && db) {
      try {
        const tx = db.transaction(STORE_NAME, "readwrite");
        tx.objectStore(STORE_NAME).put(blob, cacheKey);
      } catch (e) {}
    }
    const url = URL.createObjectURL(blob);
    MEMORY_CACHE.set(cacheKey, url);
    return url;
  } catch (e) {
    return null;
  }
}

/**
 * Samples the image to extract dominant color and set --dynamic-accent.
 */
export function extractDominantColor(imgEl) {
  if (!imgEl || !imgEl.complete || imgEl.naturalWidth === 0) return;
  try {
    const canvas = document.createElement("canvas");
    canvas.width = 10;
    canvas.height = 10;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return;
    ctx.drawImage(imgEl, 0, 0, 10, 10);
    const data = ctx.getImageData(0, 0, 10, 10).data;

    let r = 0, g = 0, b = 0, count = 0;
    for (let i = 0; i < data.length; i += 4) {
      const pr = data[i], pg = data[i + 1], pb = data[i + 2];
      // Skip extreme darks and extreme whites
      const lum = 0.299 * pr + 0.587 * pg + 0.114 * pb;
      if (lum > 20 && lum < 235) {
        r += pr;
        g += pg;
        b += pb;
        count++;
      }
    }
    if (count > 0) {
      r = Math.round(r / count);
      g = Math.round(g / count);
      b = Math.round(b / count);
      const root = document.documentElement.style;
      root.setProperty("--dynamic-accent", `rgb(${r}, ${g}, ${b})`);
      root.setProperty("--dynamic-accent-glow", `rgba(${r}, ${g}, ${b}, 0.25)`);
    }
  } catch (e) {}
}

const pendingArtLoads = new WeakMap();
const artObserver = (typeof IntersectionObserver !== "undefined")
  ? new IntersectionObserver((entries, obs) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      const fn = pendingArtLoads.get(entry.target);
      obs.unobserve(entry.target);
      pendingArtLoads.delete(entry.target);
      if (fn) fn();
    }
  }, { rootMargin: "220px 0px" })
  : null;

export function attachArt(containerEl, ratingKey, size = 80, title = "", artist = "") {
  if (!containerEl || !ratingKey) return;
  const load = () => {
    getCoverArtUrl(ratingKey, size, title, artist).then((url) => {
      if (url && containerEl.isConnected) {
        const img = document.createElement("img");
        img.src = url;
        img.alt = title ? `Cover for ${title}` : "Cover Art";
        img.loading = "lazy";
        img.onload = () => {
          if (containerEl.isConnected) containerEl.replaceChildren(img);
        };
      }
    });
  };
  if (artObserver) {
    pendingArtLoads.set(containerEl, load);
    artObserver.observe(containerEl);
  } else {
    load();
  }
}
