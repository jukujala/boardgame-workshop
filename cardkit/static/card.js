// cardkit card page script: fit text, then report layout problems.
// The renderer waits for window.__cardkit.ready and reads window.__cardkit.issues.
//
// Games can add steps that run after text fitting and before the checks:
//   window.cardkitHooks = (window.cardkitHooks || []).concat([(card) => { ... }]);
// in a script loaded before this one (game.yaml `script:` or a component's script.js).
//
// URL parameters (set by exports, or by hand in the browser):
//   ?bleed=3.175mm   render with bleed around the face
//   ?safe=3.175mm    report text and icons closer than this to the face edge
//   ?guides          show trim line, safe zone and problems
(function () {
  const issues = [];
  const params = new URLSearchParams(location.search);
  const root = document.documentElement.style;
  if (params.get("bleed")) root.setProperty("--bleed", params.get("bleed"));
  if (params.get("safe")) root.setProperty("--safe", params.get("safe"));
  const checkSafe = !!params.get("safe");

  // Marked by the game as meant to run past the face edge into the bleed.
  const BLEEDS = ".full-bleed, .bleeds";

  function overflows(el) {
    return el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1;
  }

  // Text belonging to this layer, also inside spans, but not inside a nested layer.
  function hasText(el) {
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.textContent.trim() && n.parentElement.closest(".layer") === el) return true;
    }
    return false;
  }

  function fit(el) {
    const style = getComputedStyle(el);
    const start = parseFloat(style.fontSize);
    const minRatio = parseFloat(style.getPropertyValue("--fit-min")) || 0.6;
    let size = start;
    while (overflows(el) && size > start * minRatio) {
      size *= 0.96;
      el.style.fontSize = size + "px";
    }
    if (size < start) el.dataset.fitted = (size / start).toFixed(2);
  }

  function describe(el) {
    const skip = new Set(["text", "fit", "layer", "center", "middle", "at-center", "at-left", "rich", "bleeds"]);
    const cls = [...el.classList].filter((c) => !skip.has(c));
    return el.tagName.toLowerCase() + (cls.length ? "." + cls.join(".") : "");
  }

  function mmToPx(value) {
    const probe = document.createElement("div");
    probe.style.width = value;
    document.body.appendChild(probe);
    const w = probe.getBoundingClientRect().width;
    probe.remove();
    return w;
  }

  function outside(r, box, tol = 0.5) {
    return r.left < box.left - tol || r.top < box.top - tol || r.right > box.right + tol || r.bottom > box.bottom + tol;
  }

  function textRect(el) {
    const range = document.createRange();
    range.selectNodeContents(el);
    return range.getBoundingClientRect();
  }

  function check() {
    const card = document.querySelector(".card");
    const face = card.querySelector(".face");
    const faceBox = face.getBoundingClientRect();

    // Text that does not fit its box.
    const textBoxes = new Set([...face.querySelectorAll(".text, .fit")]);
    for (const el of face.querySelectorAll(".layer")) if (hasText(el)) textBoxes.add(el);
    for (const el of textBoxes) {
      if (overflows(el)) {
        el.dataset.overflow = "1";
        issues.push({ level: "error", message: `text overflows its box: ${describe(el)}` });
      }
    }

    // Anything cut by the face edge, unless it is meant to bleed.
    for (const el of face.querySelectorAll(".layer, img")) {
      if (el.closest(BLEEDS)) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      const t = hasText(el) || el.matches(".text, .fit") ? textRect(el) : null;
      if (outside(r, faceBox) || (t && t.width > 0 && outside(t, faceBox))) {
        el.dataset.clipped = "1";
        issues.push({ level: "error", message: `cut by the card edge: ${describe(el)}` });
      }
    }

    // Safe zone: only when an export asks for one.
    if (checkSafe) {
      const s = mmToPx(getComputedStyle(document.documentElement).getPropertyValue("--safe"));
      const safeBox = { left: faceBox.left + s, top: faceBox.top + s, right: faceBox.right - s, bottom: faceBox.bottom - s };
      for (const el of textBoxes) {
        const r = textRect(el);
        if (r.width > 0 && outside(r, safeBox)) {
          el.dataset.unsafe = "1";
          issues.push({ level: "warning", message: `text outside the safe zone: ${describe(el)}` });
        }
      }
      for (const img of face.querySelectorAll("img")) {
        if (img.closest(BLEEDS)) continue;
        if (outside(img.getBoundingClientRect(), safeBox)) {
          img.dataset.unsafe = "1";
          const layer = img.closest(".layer");
          const where = layer && layer !== img ? `in ${describe(layer)}` : describe(img);
          issues.push({ level: "warning", message: `image outside the safe zone: ${where}` });
        }
      }
    }

    for (const img of card.querySelectorAll("img")) {
      if (!img.complete || img.naturalWidth === 0) {
        issues.push({ level: "error", message: `image failed to load: ${img.getAttribute("src")}` });
      }
    }
  }

  async function run() {
    await document.fonts.ready;
    await Promise.all(
      [...document.images].map((img) =>
        img.complete ? null : new Promise((ok) => { img.onload = img.onerror = ok; })
      )
    );
    document.querySelectorAll(".fit").forEach(fit);
    const card = document.querySelector(".card");
    for (const hook of window.cardkitHooks || []) hook(card);
    check();
    window.__cardkit = { ready: true, issues };
  }

  window.__cardkit = { ready: false, issues };
  if (params.has("guides")) document.body.classList.add("show-guides");
  run();

  // Live reload when served by `cardkit preview`.
  if (location.protocol.startsWith("http") && window.EventSource && window.top === window) {
    new EventSource("/__events").onmessage = () => location.reload();
  }
})();
