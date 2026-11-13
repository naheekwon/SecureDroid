(() => {
  let cleanup = () => {};
  window.mountSecurityMeaning = () => {
  cleanup();
  const panel = document.getElementById("security-meaning");
  if (!panel) return;
  const documents = JSON.parse(document.getElementById("meaning-api-data").textContent);
  const primary = document.getElementById("meaning-primary");
  const secondary = document.getElementById("meaning-secondary");
  const more = document.getElementById("meaning-more");
  const cards = [...panel.querySelectorAll(".meaning-check")];
  const candidates = [...panel.querySelectorAll(".meaning-candidates li[data-api-indices]")];
  const filter = panel.querySelector(".meaning-api-filter");
  const empty = panel.querySelector(".meaning-empty");
  const restingEmpty = empty.textContent;
  function update(id) {
    const matching = cards.filter(card => id === null || JSON.parse(card.dataset.apiIndices).includes(id));
    cards.forEach(card => { card.hidden = !matching.includes(card); });
    matching.forEach((card, index) => (index < 3 ? primary : secondary).append(card));
    more.hidden = matching.length <= 3;
    document.getElementById("meaning-more-count").textContent = Math.max(0, matching.length - 3);
    empty.hidden = matching.length > 0;
    empty.textContent = id === null ? restingEmpty : panel.dataset.retrievalStatus
      ? (panel.dataset.retrievalStatus === 'search_unavailable' ? restingEmpty : '이 API의 공식 설명과 충분히 연결되는 보안 점검 근거를 찾지 못했습니다.')
      : documents[id]?.security_mapping === 'no_specific_recommendation'
      ? '이 API는 위에 설명한 일반 기능으로 분류됩니다. 이 관측만으로 별도 보안 점검을 추천하지 않습니다.'
      : '이 API의 기능 설명은 위에서 확인할 수 있습니다. 직접 연결한 보안 점검 규칙은 아직 없습니다.';
    panel.querySelectorAll('[data-reference-api-indices]').forEach(source => {
      source.hidden = id !== null && !JSON.parse(source.dataset.referenceApiIndices).includes(id);
    });
    document.querySelectorAll('[data-function-api-indices]').forEach(row => {
      row.classList.toggle('is-related', id !== null && JSON.parse(row.dataset.functionApiIndices).includes(id));
    });
    candidates.forEach(card => { card.hidden = id !== null && !JSON.parse(card.dataset.apiIndices).includes(id); });
    const candidateSection = panel.querySelector(".meaning-candidates");
    if (candidateSection) candidateSection.hidden = !candidates.some(card => !card.hidden);
    filter.hidden = id === null;
    if (id !== null) {
      const doc = documents[id];
      const node = JSON.parse(document.getElementById("sample-graph-data").textContent).nodes.find(node => node.id === id);
      document.getElementById("meaning-api-name").textContent = node?.name || `API #${id}`;
      document.getElementById("meaning-api-fact").textContent = doc?.fact || "이 API에는 확인된 기능 설명이 아직 연결되지 않았습니다.";
      const source = document.getElementById("meaning-api-source");
      source.hidden = !doc;
      if (doc) source.href = doc.url;
    }
    const families = new Set(matching.flatMap(card => JSON.parse(card.dataset.families || "[]")));
    panel.querySelectorAll("[data-source-family]").forEach(badge => { badge.hidden = !families.has(badge.dataset.sourceFamily); });
  }
  const controller = new AbortController();
  document.addEventListener("securedroid:api-selection", event => update(event.detail.id), {signal:controller.signal});
  document.getElementById("meaning-reset").addEventListener("click", () => {
    document.dispatchEvent(new CustomEvent("securedroid:clear-api-selection"));
    update(null);
  });
  function revealAnchor() {
    const target = document.getElementById(location.hash.slice(1));
    if (target && panel.contains(target)) {
      const disclosure = target.closest("details");
      if (disclosure) disclosure.open = true;
      target.scrollIntoView({block: "start"});
    }
  }
  window.addEventListener("hashchange", revealAnchor, {signal:controller.signal});
  cleanup = () => controller.abort();
  revealAnchor();
  };
  window.mountSecurityMeaning();
})();
