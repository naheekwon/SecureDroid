"use strict";

const heroStage = document.querySelector(".hero-stage");
const heroArt = document.querySelector(".hero-art");
const heroFigure = document.querySelector(".hero-figure");
const heroImage = document.querySelector(".hero-base");
const heroLight = document.querySelector(".hero-light");
if (heroStage && heroArt && heroFigure && heroImage && heroLight) {
  const finePointer = window.matchMedia("(hover: hover) and (pointer: fine)");
  let pendingFrame = null;
  let silhouette = null;
  let target = null;
  let light = null;
  let pixelAccessFailed = false;
  const effectsEnabled = () => finePointer.matches && !pixelAccessFailed;

  const resetHero = () => {
    if (pendingFrame !== null) window.cancelAnimationFrame(pendingFrame);
    pendingFrame = null;
    target = null;
    light = null;
    heroLight.classList.remove("is-lit");
    heroFigure.classList.remove("is-hovered");
  };

  const prepareSilhouette = () => {
    if (silhouette || !heroImage.complete || !heroImage.naturalWidth || !effectsEnabled()) return;
    try {
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(heroImage.naturalWidth / 2);
      canvas.height = Math.round(heroImage.naturalHeight / 2);
      const context = canvas.getContext("2d", { willReadFrequently: true });
      if (!context) throw new Error("Canvas pixel access unavailable");
      context.drawImage(heroImage, 0, 0, canvas.width, canvas.height);
      const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
      const { data } = pixels;
      const size = canvas.width * canvas.height;
      const outside = new Uint8Array(size);
      const queue = new Uint32Array(size);
      let head = 0;
      let tail = 0;
      const visit = (index) => {
        if (outside[index]) return;
        const offset = index * 4;
        if (Math.max(data[offset], data[offset + 1], data[offset + 2]) >= 6) return;
        outside[index] = 1;
        queue[tail++] = index;
      };
      // Flood-fill only the dark exterior, keeping enclosed dark metal reactive.
      for (let x = 0; x < canvas.width; x++) {
        visit(x);
        visit(size - canvas.width + x);
      }
      for (let y = 0; y < canvas.height; y++) {
        visit(y * canvas.width);
        visit((y + 1) * canvas.width - 1);
      }
      while (head < tail) {
        const index = queue[head++];
        const x = index % canvas.width;
        if (x > 0) visit(index - 1);
        if (x < canvas.width - 1) visit(index + 1);
        if (index >= canvas.width) visit(index - canvas.width);
        if (index < size - canvas.width) visit(index + canvas.width);
      }
      let minX = canvas.width, minY = canvas.height, maxX = 0, maxY = 0;
      // Use the same silhouette for compositing and the motion's subject-centered origin.
      for (let index = 0; index < size; index++) {
        const offset = index * 4;
        data[offset] = data[offset + 1] = data[offset + 2] = 255;
        data[offset + 3] = outside[index] ? 0 : 255;
        if (!outside[index]) {
          const x = index % canvas.width;
          const y = Math.floor(index / canvas.width);
          minX = Math.min(minX, x);
          maxX = Math.max(maxX, x);
          minY = Math.min(minY, y);
          maxY = Math.max(maxY, y);
        }
      }
      if (maxX <= minX || maxY <= minY) throw new Error("No usable subject silhouette");
      context.putImageData(pixels, 0, 0);
      heroLight.querySelector("img").style.maskImage = `url(${canvas.toDataURL()})`;
      silhouette = { outside, width: canvas.width, height: canvas.height,
        centerX: (minX + maxX) / 2, centerY: (minY + maxY) / 2,
        halfWidth: (maxX - minX) / 2, halfHeight: (maxY - minY) / 2 };
    } catch {
      // The original poster remains usable if pixel access is unavailable.
      silhouette = null;
      pixelAccessFailed = true;
    }
  };

  const updateHero = () => {
    pendingFrame = null;
    if (!target || !effectsEnabled()) return;
    light ??= { ...target };
    light.x += (target.x - light.x) * .22;
    light.y += (target.y - light.y) * .22;
    heroLight.style.setProperty("--light-x", `${light.x.toFixed(2)}px`);
    heroLight.style.setProperty("--light-y", `${light.y.toFixed(2)}px`);
    heroLight.classList.add("is-lit");
    heroFigure.style.setProperty("--hero-x", `${target.dx.toFixed(2)}px`);
    heroFigure.style.setProperty("--hero-y", `${target.dy.toFixed(2)}px`);
    heroFigure.style.setProperty("--hero-roll", `${target.roll.toFixed(3)}deg`);
    heroFigure.classList.add("is-hovered");
    if (Math.abs(target.x - light.x) + Math.abs(target.y - light.y) > .2) {
      pendingFrame = window.requestAnimationFrame(updateHero);
    }
  };

  heroStage.addEventListener("pointermove", (event) => {
    if (event.pointerType !== "mouse" || !effectsEnabled() || !silhouette) return;
    const bounds = heroArt.getBoundingClientRect();
    // Undo the shared motion before hit testing, including during its return transition.
    const transform = new DOMMatrix(getComputedStyle(heroFigure).transform);
    const local = transform.inverse().transformPoint(new DOMPoint(
      event.clientX - bounds.left - bounds.width / 2,
      event.clientY - bounds.top - bounds.height / 2,
    ));
    local.x += bounds.width / 2;
    local.y += bounds.height / 2;
    const imageTransform = new DOMMatrix(getComputedStyle(heroImage).transform);
    const width = heroImage.offsetWidth, height = heroImage.offsetHeight;
    const scale = Math.max(width / heroImage.naturalWidth, height / heroImage.naturalHeight);
    // Also account for the mobile poster's own centering transform and cover crop.
    const imageX = (local.x - heroImage.offsetLeft - imageTransform.m41 + (heroImage.naturalWidth * scale - width) / 2) / scale;
    const imageY = (local.y - heroImage.offsetTop - imageTransform.m42 + (heroImage.naturalHeight * scale - height) / 2) / scale;
    const x = Math.floor(imageX / heroImage.naturalWidth * silhouette.width);
    const y = Math.floor(imageY / heroImage.naturalHeight * silhouette.height);
    if (x < 0 || x >= silhouette.width || y < 0 || y >= silhouette.height || silhouette.outside[y * silhouette.width + x]) {
      resetHero();
      return;
    }
    const clamp = (value) => Math.max(-1, Math.min(1, value));
    const nx = clamp((x - silhouette.centerX) / silhouette.halfWidth);
    const ny = clamp((y - silhouette.centerY) / silhouette.halfHeight);
    target = { x: local.x, y: local.y, dx: nx * 60, dy: ny * 42, roll: nx * 2.4 };
    heroLight.style.setProperty("--light-radius-x", `${220 * scale}px`);
    heroLight.style.setProperty("--light-radius-y", `${280 * scale}px`);
    if (pendingFrame === null) pendingFrame = window.requestAnimationFrame(updateHero);
  });
  ["pointerleave", "pointercancel"].forEach((event) => heroStage.addEventListener(event, resetHero));
  ["blur", "resize"].forEach((event) => window.addEventListener(event, resetHero));
  window.addEventListener("scroll", resetHero, { passive: true });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) resetHero();
  });
  const refreshEffects = () => {
    resetHero();
    prepareSilhouette();
    const enabled = effectsEnabled();
    heroArt.classList.toggle("has-effects", enabled);
    heroArt.dataset.effectsState = pixelAccessFailed ? "pixel-access-unavailable" :
      !finePointer.matches ? "pointer-unavailable" : "enabled";
  };
  finePointer.addEventListener("change", refreshEffects);
  heroImage.addEventListener("load", refreshEffects, { once: true });
  refreshEffects();
}

const reportElement = document.getElementById("report-data");
if (reportElement) {
  const report = JSON.parse(reportElement.textContent);
  const communityButtons = document.querySelectorAll("[data-community-index]");
  communityButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const community = report.communities[Number(button.dataset.communityIndex)];
      communityButtons.forEach((other) => {
        const selected = other === button;
        other.classList.toggle("is-selected", selected);
        other.setAttribute("aria-pressed", String(selected));
      });
      document.getElementById("selected-community").textContent = `C${community.community_id}`;
      document.getElementById("api-profile").textContent = community.semantic_label;
      document.getElementById("api-count").textContent = `${community.active_api_names.length} STORED NAMES / ${community.num_active_apis} ACTIVE APIS`;
      const items = community.active_api_names.map((api) => {
        const item = document.createElement("li");
        const code = document.createElement("code");
        code.textContent = api;
        item.appendChild(code);
        return item;
      });
      const list = document.getElementById("api-list");
      list.replaceChildren(...items);
      list.scrollTop = 0;
    });
  });
}
