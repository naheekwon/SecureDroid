"use strict";

// Enhance the native selector only after setup. Its value remains the POST input.
(() => {
  const form = document.querySelector("[data-sample-selection]");
  if (!form) return;
  const picker = form.querySelector("[data-sample-picker]");
  const select = form.querySelector("select[name=sample_index]");
  const fallback = form.querySelector(".sample-number-fallback");
  const toggle = document.getElementById("sample-picker-toggle");
  const valueLabel = document.getElementById("sample-picker-value");
  const panel = document.getElementById("sample-picker-panel");
  const search = document.getElementById("sample-search");
  const list = document.getElementById("sample-options");
  const status = document.getElementById("sample-search-status");
  const rules = JSON.parse(document.getElementById("sample-selection-rules").textContent);
  const allowed = rules.allowed_ids === null ? null : new Set(rules.allowed_ids);
  const records = [...document.querySelectorAll(".result-record[data-sample-id]")];
  const pageIds = [...select.options].map(option => Number(option.value));
  const limit = 80;
  let rows = [], active = -1;
  const label = id => `Sample ${String(id).padStart(5, "0")}`;
  const valid = id => Number.isSafeInteger(id) && id >= rules.first && id <= rules.last && (!allowed || allowed.has(id));

  function syncSelection() {
    valueLabel.textContent = label(select.value);
    records.forEach(record => {
      if (record.dataset.sampleId === select.value) record.dataset.selectedSample = "true";
      else delete record.dataset.selectedSample;
    });
  }
  function setActive(index) {
    active = index;
    [...list.children].forEach((row, i) => row.toggleAttribute("data-active", i === index));
    const row = list.children[index];
    if (!row) { search.removeAttribute("aria-activedescendant"); return; }
    search.setAttribute("aria-activedescendant", row.id);
    // Scroll only the list, without moving the page underneath the popup.
    const y = row.getBoundingClientRect(), box = list.getBoundingClientRect();
    if (y.top < box.top) list.scrollTop -= box.top - y.top;
    else if (y.bottom > box.bottom) list.scrollTop += y.bottom - box.bottom;
  }
  function fitPanel() {
    if (panel.hidden) return;
    const viewport = window.visualViewport;
    const top = viewport?.offsetTop || 0;
    const bottom = top + (viewport?.height || innerHeight);
    const anchor = toggle.getBoundingClientRect();
    const below = bottom - anchor.bottom - 16, above = anchor.top - top - 16;
    const upward = below < 180 && above > below;
    panel.toggleAttribute("data-above", upward);
    panel.style.setProperty("--picker-room", `${Math.max(80, Math.min(360, upward ? above : below))}px`);
  }
  function render() {
    const query = search.value.trim();
    let message = "", invalid = false;
    const ids = [];
    function add(id) { if (valid(id) && !ids.includes(id)) ids.push(id); }
    if (!query) {
      [Number(select.value), ...records.map(record => Number(record.dataset.sampleId)), ...pageIds].forEach(add);
    } else if (!/^[0-9]+$/.test(query) || !Number.isSafeInteger(Number(query))) {
      message = rules.integer_error; invalid = true;
    } else {
      add(Number(query)); // Exact ID first; prefix matches remain selectable.
      const matches = id => String(id).startsWith(query) || String(id).padStart(5, "0").startsWith(query);
      if (allowed) {
        for (const id of allowed) {
          if (matches(id)) add(id);
          if (ids.length > limit) break;
        }
      } else {
        for (let id = rules.first; id <= rules.last; id++) {
          if (matches(id)) add(id);
          if (ids.length > limit) break;
        }
      }
      if (!ids.length) { message = rules.range_error; invalid = true; }
    }
    if (ids.length > limit) message = "번호를 입력해 검색 범위를 좁힐 수 있습니다.";
    rows = ids.slice(0, limit);
    const fragment = document.createDocumentFragment();
    rows.forEach(id => {
      const option = document.createElement("div");
      option.className = "sample-option";
      option.id = `sample-option-${id}`;
      option.dataset.sampleId = String(id);
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", String(String(id) === select.value));
      const text = document.createElement("span");
      text.textContent = label(id);
      option.append(text);
      option.insertAdjacentHTML("beforeend", '<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" focusable="false"><path d="m3 10 4.5 4.5L17 5" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>');
      fragment.append(option);
    });
    list.replaceChildren(fragment);
    list.scrollTop = 0;
    search.setAttribute("aria-invalid", String(invalid));
    status.textContent = message;
    status.hidden = !message;
    setActive(rows.length ? 0 : -1);
    fitPanel();
  }
  function close(restoreFocus = false) {
    panel.hidden = true;
    toggle.setAttribute("aria-expanded", "false");
    search.setAttribute("aria-expanded", "false");
    search.removeAttribute("aria-activedescendant");
    if (restoreFocus) toggle.focus({ preventScroll: true });
  }
  function open(last = false) {
    search.value = "";
    panel.hidden = false;
    toggle.setAttribute("aria-expanded", "true");
    search.setAttribute("aria-expanded", "true");
    render();
    if (last) setActive(rows.length - 1);
    search.focus({ preventScroll: true });
    fitPanel();
  }
  function choose(id) {
    if (!valid(id)) return;
    if (![...select.options].some(option => option.value === String(id))) select.add(new Option(label(id), String(id)));
    select.value = String(id);
    select.dispatchEvent(new Event("change", { bubbles: true }));
    close(true);
  }
  toggle.addEventListener("click", () => panel.hidden ? open() : close());
  toggle.addEventListener("keydown", event => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault(); open(event.key === "ArrowUp");
    }
  });
  search.addEventListener("input", render);
  search.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (rows.length) setActive(Math.max(0, Math.min(rows.length-1, active + (event.key === "ArrowDown" ? 1 : -1))));
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (rows[active] !== undefined) choose(rows[active]);
    }
  });
  picker.addEventListener("keydown", event => {
    if (event.key === "Escape" && !panel.hidden) { event.preventDefault(); close(true); }
  });
  list.addEventListener("pointerdown", event => {
    if (event.pointerType === "mouse") event.preventDefault();
  });
  list.addEventListener("click", event => {
    const option = event.target.closest("[role=option]");
    if (option) choose(Number(option.dataset.sampleId));
  });
  document.addEventListener("pointerdown", event => {
    if (!panel.hidden && !picker.contains(event.target)) close();
  });
  picker.addEventListener("focusout", () => {
    requestAnimationFrame(() => { if (!picker.contains(document.activeElement)) close(); });
  });
  select.addEventListener("change", syncSelection);
  window.addEventListener("resize", fitPanel);
  window.visualViewport?.addEventListener("resize", fitPanel);
  window.addEventListener("pageshow", () => { syncSelection(); close(); });
  syncSelection();
  fallback.querySelector("input").disabled = true;
  fallback.hidden = true;
  select.hidden = true;
  toggle.hidden = false;
  document.getElementById("analysis-sample-label").htmlFor = toggle.id;
})();
