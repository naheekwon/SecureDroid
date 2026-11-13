"use strict";

// Re-align a direct/reloaded section link after the Korean font has settled.
// Ordinary menu clicks keep native anchor navigation and reduced-motion behavior.
(() => {
  const hash = location.hash;
  if (!['#overview', '#methodology', '#about'].includes(hash)) return;
  let interrupted = false;
  const interrupt = () => { interrupted = true; };
  const events = ['wheel', 'touchstart', 'pointerdown', 'keydown'];
  events.forEach(name => window.addEventListener(name, interrupt, {passive: true}));
  window.addEventListener('pageshow', async event => {
    await document.fonts.ready;
    requestAnimationFrame(() => {
      if (!event.persisted && !interrupted && location.hash === hash) {
        document.querySelector(hash)?.scrollIntoView({block: 'start', behavior: 'instant'});
      }
      events.forEach(name => window.removeEventListener(name, interrupt));
    });
  }, {once: true});
})();
