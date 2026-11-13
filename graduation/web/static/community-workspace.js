(() => {
  const workspace = document.getElementById('community-workspace');
  if (!workspace) return;
  let pending;
  // Page-local, bounded snapshots of successful, unfiltered server fragments.
  // Keys include the full result URL and query, never just a community number.
  // No storage survives reload; failed searches must remain retryable.
  const fragments = new Map();
  const maxEntries = 20, maxBytes = 2 * 1024 * 1024, maxAge = 5 * 60 * 1000;
  let cacheBytes = 0;
  function cacheKey(url) {
    const key = new URL(url, location.href);
    key.hash = ''; key.searchParams.delete('partial');
    if (!key.searchParams.has('view')) key.searchParams.set('view', 'communities');
    key.searchParams.sort();
    return key.href;
  }
  function discard(key) {
    const entry = fragments.get(key);
    if (entry) { cacheBytes -= entry.bytes; fragments.delete(key); }
  }
  function remember(key, html, root) {
    if (root.querySelector('[data-retrieval-status="search_unavailable"]')) return;
    const bytes = new Blob([html]).size;
    if (bytes > maxBytes) return;
    discard(key);
    fragments.set(key, {html, bytes, expires: Date.now() + maxAge}); cacheBytes += bytes;
    while (fragments.size > maxEntries || cacheBytes > maxBytes) discard(fragments.keys().next().value);
  }
  function recall(key) {
    const entry = fragments.get(key);
    if (!entry) return null;
    if (entry.expires <= Date.now()) { discard(key); return null; }
    fragments.delete(key); fragments.set(key, entry);
    return entry.html;
  }
  function highlight(reveal = false) {
    const id = workspace.querySelector('#selected-community').dataset.selectedCommunity;
    workspace.querySelectorAll('.community-choice').forEach(link => {
      if (link.dataset.community === id) link.setAttribute('aria-current', 'true');
      else link.removeAttribute('aria-current');
    });
    // Only navigation reveals a hidden selection. Collapsing never changes it.
    const current = workspace.querySelector('.community-choice[aria-current]');
    const list = current?.closest('#all-communities');
    if (reveal && list) list.open = true;
  }
  async function choose(url, push = true) {
    pending?.abort(); pending = new AbortController();
    const active = pending;
    const target = new URL(url, location.href); target.hash = '#selected-community';
    const request = new URL(target); request.searchParams.set('partial', 'community');
    const slot = document.getElementById('community-selection');
    slot.setAttribute('aria-busy', 'true');
    try {
      const key = cacheKey(target);
      let html = recall(key);
      const cached = html !== null;
      if (!cached) {
        const response = await fetch(request, {signal: active.signal});
        if (!response.ok) throw new Error('Community unavailable');
        html = await response.text();
      }
      if (active !== pending) return;
      const fragment = new DOMParser().parseFromString(html, 'text/html');
      if (!fragment.querySelector('#selected-community')) throw new Error('Invalid response');
      if (!cached) remember(key, html, fragment);
      slot.replaceChildren(...fragment.body.childNodes);
      window.mountSecurityMeaning(); window.mountSampleCommunityGraph();
      if (push) history.pushState({}, '', target);
      highlight(true);
      if (matchMedia('(max-width: 1023px)').matches) slot.scrollIntoView({block:'start',behavior:'auto'});
    } catch (error) {
      if (active !== pending) return;
      if (error.name !== 'AbortError') location.assign(target);
    } finally { if (active === pending) { slot.removeAttribute('aria-busy'); pending = null; } }
  }
  workspace.addEventListener('click', event => {
    const link = event.target.closest('.community-choice');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey || event.button) return;
    event.preventDefault();
    if (!pending && link.dataset.community === workspace.querySelector('#selected-community').dataset.selectedCommunity) {
      document.dispatchEvent(new CustomEvent('securedroid:clear-api-selection')); return;
    }
    choose(link.href);
  });
  window.addEventListener('popstate', () => choose(location.href, false));
  highlight(new URL(location.href).searchParams.has('community'));
})();
