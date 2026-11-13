"use strict";

// Decorative illustration: no sample data, analysis requests or stored settings.
// This entrance intentionally runs even under reduced motion. Its RAF
// timeline sets only this illustration's styles, without changing global media
// rules or relying on CSS transitions. Each visit plays once; only a full visual
// exit rearms playback. No playback state is persisted.
// The unenhanced HTML is the complete picture. Only a successfully armed controller
// hides panels, and every asynchronous entry point fails open to that picture.
(() => {
  // Optional diagnostics are loaded only by ?debugMotion=1. No playback change
  // occurs unless the user explicitly presses its reset/replay button.
  const debug = new URLSearchParams(location.search).get("debugMotion") === "1"
    ? window.SecureDroidMotionDebug : null;
  debug?.loaded("methodology-flow/2026-11-03-reentry-2", document.currentScript?.src);
  const root = document.querySelector("[data-method-flow]");
  if (!root) { debug?.report("error", "visualization-not-found"); return; }
  const stages = [...root.querySelectorAll("[data-method-stage]")];
  const wires = [...root.querySelectorAll("[data-flow-wire]")];
  const svg = root.querySelector(".method-links");
  const globe = stages[0].querySelector("img");
  const source = root.querySelector("[data-flow-source]");
  const narrow = matchMedia("(max-width: 767px)");
  const panels = stages.map(stage => [...stage.querySelectorAll(".method-panel")]);
  const ports = stages.map(stage => [...stage.querySelectorAll(".method-port")]);
  // Stretch the original 1800ms choreography uniformly to 2300ms (+0.5s).
  // Preserve the relative timing of the light, wires and overlapping panels.
  // On mobile only the gaps BETWEEN stages wait for the next visual to enter.
  const durationScale = 2300 / 1800;
  const durations = [200, 850, 750].map(duration => duration * durationScale);
  const touched = new Set();
  const shots = [];
  let observer, active, timer, animation = 0, cursor = 0, armed = false, done = false;
  let frame = 0, nextStart = null, manualPlayback = false;
  let visitStarted = false, runs = 0, resets = 0;

  const clamp = value => Math.max(0, Math.min(1, value));
  const ease = value => 1 - (1 - clamp(value)) ** 3;
  function style(element, property, value) {
    touched.add(element);
    element.style.setProperty(property, String(value));
  }
  function reveal(element, progress, front = false) {
    const value = ease(progress);
    style(element, "opacity", value);
    style(element, "transform", front
      ? `translateY(${16 * (1 - value)}px)`
      : `translateX(${-24 * (1 - value)}px)`);
  }
  function pulse(element, progress) {
    const value = progress > 0 && progress < 1 ? Math.sin(progress * Math.PI) ** 2 : 0;
    style(element, "--flow-pulse", value);
  }
  function clearPlayback() {
    active = null;
    clearTimeout(timer);
    cancelAnimationFrame(animation);
    touched.forEach(element => {
      for (const property of ["opacity", "transform", "stroke-dasharray", "stroke-dashoffset", "--flow-pulse"])
        element.style.removeProperty(property);
    });
    shots.splice(0).forEach(shot => shot.group.remove());
    touched.clear();
  }
  function staticPicture(state = "static", reason = "") {
    done = true;
    armed = false;
    clearPlayback();
    // Keep observing after success so a full exit can rearm the next visit.
    // Errors and unsupported environments still fail open permanently.
    if (state !== "complete") {
      observer?.disconnect();
      observer = null;
      window.removeEventListener("scroll", schedule);
    }
    stages.forEach(stage => { stage.dataset.flowStageState = "complete"; });
    root.dataset.flowState = state;
    if (reason) root.dataset.flowFallback = reason;
    debug?.report(reason === "explicit-debug-reset" ? "waiting" : state === "complete" ? "complete" : reason === "runtime-error" ? "error" : "skipped",
      reason || (state === "complete" ? "timeline-finished" : "static-fallback"));
  }
  function safe(callback) {
    return (...args) => {
      try { callback(...args); }
      catch (error) {
        debug?.error(error);
        staticPicture("static", "runtime-error");
        console.warn("Methodology motion fell back to its static illustration.", error);
      }
    };
  }

  function svgElement(tag, attributes, parent) {
    const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
    parent.append(element);
    return element;
  }
  function makeShots() {
    wires.forEach((wire, index) => {
      const group = svgElement("g", {class: "method-shot", "data-flow-shot": index + 1}, svg);
      const tails = Array.from({length: 10}, (_, segment) => svgElement("path", {
        class: "method-shot-tail", pathLength: 1,
        "stroke-opacity": .65 * (1 - segment / 10) ** 2
      }, group));
      const halo = svgElement("circle", {r: 7, fill: "url(#method-shot-halo)"}, group);
      const core = svgElement("circle", {r: 1.8, fill: "#fff", "data-shot-core": ""}, group);
      shots.push({group, tails, halo, core});
    });
  }
  function shoot(index, progress) {
    const wire = wires[index], shot = shots[index];
    const value = clamp(progress);
    // Dash offset alone can leave a round endpoint visible at progress zero.
    style(wire, "opacity", value > 0 ? 1 : 0);
    style(wire, "stroke-dasharray", "1 1");
    style(wire, "stroke-dashoffset", 1 - value);
    shot.group.classList.toggle("is-active", value > 0 && value < 1);
    if (value <= 0 || value >= 1) return;
    const length = wire.getTotalLength();
    const point = wire.getPointAtLength(length * value);
    for (const light of [shot.halo, shot.core]) {
      light.setAttribute("cx", point.x);
      light.setAttribute("cy", point.y);
    }
    const tail = Math.min(30, length * .22) / length;
    shot.tails.forEach((segment, i) => {
      // Dash windows on the original path keep even the short tail on each bend.
      const start = Math.max(0, value - tail * (i + 1) / 10);
      const end = Math.max(0, value - tail * i / 10);
      segment.setAttribute("d", wire.getAttribute("d"));
      segment.setAttribute("stroke-dasharray", `${end - start} 1`);
      segment.setAttribute("stroke-dashoffset", -start);
      segment.style.display = end > start ? "" : "none";
    });
  }
  function render(index, elapsed) {
    if (index === 0) { pulse(source, elapsed / durations[0]); return; }
    elapsed /= durationScale;
    const arrival = index === 1 ? 300 : 250;
    shoot(index - 1, elapsed / arrival);
    ports[index].forEach(port => style(port, "opacity", elapsed >= arrival ? 1 : 0));
    pulse(ports[index][0], (elapsed - arrival) / 180);
    reveal(panels[index][0], (elapsed - arrival) / 350);
    reveal(panels[index][1], (elapsed - arrival - 200) / 300, true);
  }

  function visible(stage) {
    const rect = stage.getBoundingClientRect();
    const height = Math.max(0, Math.min(innerHeight, rect.bottom) - Math.max(0, rect.top));
    return height >= Math.min(rect.height * .5, innerHeight * .4);
  }
  function visualBounds() {
    // Union of ALL stages, including panels protruding below their containers.
    // On mobile, gaps between stages remain part of the same visual visit.
    const rects = [...stages, ...panels.flat()].map(el => el.getBoundingClientRect());
    return {top: Math.min(...rects.map(rect => rect.top)),
      bottom: Math.max(...rects.map(rect => rect.bottom))};
  }
  function checkEntry() {
    const bounds = visualBounds();
    // Wait beyond the viewport edge to cover soft shadows and boundary jitter.
    // Restart still requires the much larger `visible()` entry threshold.
    if (observer && visitStarted && (bounds.bottom < -32 || bounds.top > innerHeight + 32)) {
      clearPlayback();
      cursor = 0; nextStart = null; done = false; visitStarted = false;
      resets++;
      arm("visual-left-viewport");
    }
    advance();
  }
  function advance() {
    if (!armed || done || active || document.hidden) return;
    while (cursor < stages.length) {
      // Only already-started mobile sequences may skip a stage scrolled past.
      // Visiting About first must NOT mark the unseen desktop sequence complete.
      if (!manualPlayback && narrow.matches && cursor > 0 && stages[cursor].getBoundingClientRect().bottom <= 0) {
        debug?.report("running", "mobile-stage-scrolled-past", String(cursor));
        render(cursor, durations[cursor]);
        stages[cursor++].dataset.flowStageState = "complete";
        continue;
      }
      const entering = manualPlayback || (narrow.matches
        // Reverse entry may leave a sliver of the preceding stage at the top.
        // Run it in order instead of blocking the fully visible next stage.
        ? visible(stages[cursor]) || (stages[cursor].getBoundingClientRect().top < 0 && stages.slice(cursor + 1).some(visible))
        : cursor > 0 || (visible(stages[0]) && visible(stages[1])));
      if (!entering) {
        root.dataset.flowState = "waiting"; nextStart = null;
        debug?.report("waiting", "waiting-for-visual-entry", String(cursor));
        return;
      }
      if (cursor === 0) { visitStarted = true; root.dataset.flowRuns = String(++runs); }
      root.dataset.flowState = ["source", "drift", "security"][cursor];
      stages[cursor].dataset.flowStageState = "running";
      active = {index: cursor, start: nextStart ?? performance.now(), pausedAt: null};
      debug?.report("running", manualPlayback ? "explicit-debug-replay" : "visual-entry", root.dataset.flowState);
      nextStart = null;
      watchdog();
      animation = requestAnimationFrame(safe(tick));
      return;
    }
    staticPicture("complete");
  }
  function completeStage() {
    if (!active || done) return;
    clearTimeout(timer);
    cancelAnimationFrame(animation);
    render(active.index, durations[active.index]);
    stages[active.index].dataset.flowStageState = "complete";
    nextStart = active.start + durations[active.index];
    cursor = active.index + 1;
    active = null;
    advance();
  }
  function tick(now) {
    if (!active || done || active.pausedAt !== null) return;
    const elapsed = now - active.start;
    render(active.index, elapsed);
    if (elapsed >= durations[active.index]) completeStage();
    else animation = requestAnimationFrame(safe(tick));
  }

  function watchdog() {
    // Recover a stalled frame loop, but never complete an animation in a hidden tab.
    clearTimeout(timer);
    timer = setTimeout(safe(() => {
      if (document.hidden) visibility();
      else {
        debug?.report("running", "watchdog-recovery", String(active.index));
        completeStage();
      }
    }), Math.max(0, durations[active.index] - (performance.now() - active.start)) + 800);
  }
  function visibility() {
    if (active) {
      if (document.hidden && active.pausedAt === null) {
        active.pausedAt = performance.now();
        cancelAnimationFrame(animation);
        clearTimeout(timer);
        debug?.report("running", "document-hidden-paused", String(active.index));
      } else if (!document.hidden && active.pausedAt !== null) {
        active.start += performance.now() - active.pausedAt;
        active.pausedAt = null;
        watchdog();
        animation = requestAnimationFrame(safe(tick));
        debug?.report("running", "document-visible-resumed", String(active.index));
      }
    }
    schedule();
  }

  function point(element, bounds) {
    const rect = element.getBoundingClientRect();
    return {x: rect.left + rect.width / 2 - bounds.left, y: rect.top + rect.height / 2 - bounds.top};
  }
  function layout() {
    const bounds = root.getBoundingClientRect();
    if (!bounds.width || !bounds.height) return;
    svg.setAttribute("viewBox", `0 0 ${bounds.width} ${bounds.height}`);
    wires.forEach((wire, index) => {
      const from = point(index ? stages[1].querySelector("[data-flow-out]") : source, bounds);
      const to = point(stages[index + 1].querySelector("[data-flow-in]"), bounds);
      let path;
      if (narrow.matches) {
        // Cross only the empty gap between stages; skirt the headings in the gutters.
        const previous = stages[index].getBoundingClientRect();
        const next = stages[index + 1].closest("article").getBoundingClientRect();
        const turn = Math.min(previous.bottom - bounds.top + 28, next.top - bounds.top - 20);
        const left = -12, right = bounds.width + 12, bend = 10;
        path = `M${from.x} ${from.y} H${right - bend} L${right} ${from.y + bend} V${turn - bend} L${right - bend} ${turn} H${left + bend} L${left} ${turn + bend} V${to.y - bend} L${left + bend} ${to.y} H${to.x}`;
      } else {
        const gap = parseFloat(getComputedStyle(root).columnGap) || 48;
        const turn = to.x - gap / 2;
        path = `M${from.x} ${from.y} H${turn - 9} L${turn + 9} ${to.y} H${to.x}`;
      }
      wire.setAttribute("d", path);
    });
    root.classList.add("has-geometry");
    if (active) render(active.index, (active.pausedAt ?? performance.now()) - active.start);
  }

  function schedule() {
    if (frame) return;
    frame = requestAnimationFrame(safe(() => { frame = 0; layout(); checkEntry(); }));
  }

  function arm(reason = "waiting-for-visual-entry") {
    makeShots();
    if (!manualPlayback && !observer) {
      window.addEventListener("scroll", schedule, {passive: true});
      observer = new IntersectionObserver(schedule, {threshold: [0, .25, .5, .75, 1]});
      stages.forEach(stage => observer.observe(stage));
    }
    // Keep the existing timeline and hide only its independently controlled layers.
    panels.forEach(group => group.forEach((panel, i) => reveal(panel, 0, i === 1)));
    ports.flat().forEach(port => style(port, "opacity", 0));
    wires.forEach(wire => {
      style(wire, "opacity", 0);
      style(wire, "stroke-dasharray", "1 1");
      style(wire, "stroke-dashoffset", 1);
    });
    stages.forEach(stage => { stage.dataset.flowStageState = "pending"; });
    root.dataset.flowState = "waiting";
    root.dataset.flowRuns = String(runs);
    armed = true;
    debug?.initialized();
    debug?.report("waiting", manualPlayback ? "explicit-debug-reset" : reason);
    schedule();
  }

  debug?.connect(() => ({
    armed, done, cursor, manualPlayback, narrow: narrow.matches,
    visitStarted, runs, resets, visualBounds: visualBounds(),
    motionPolicy: "methodology-entry-always",
    paused: active?.pausedAt != null,
    observerAttached: Boolean(observer && !manualPlayback),
    targets: stages.map((stage, index) => {
      const rect = stage.getBoundingClientRect();
      return {index, found: stage.isConnected, top: rect.top, bottom: rect.bottom,
        inViewport: rect.bottom > 0 && rect.top < innerHeight, enoughVisible: visible(stage)};
    })
  }), safe(() => {
    staticPicture("static", "explicit-debug-reset");
    cancelAnimationFrame(frame); frame = 0;
    cursor = 0; nextStart = null; done = false; visitStarted = false; manualPlayback = true;
    delete root.dataset.flowFallback;
    layout();
    arm();
  }));

  safe(() => {
    if (window.ResizeObserver) {
      const resize = new ResizeObserver(schedule);
      resize.observe(root);
      stages.forEach(stage => resize.observe(stage));
    }
    window.addEventListener("resize", schedule, {passive: true});
    window.addEventListener("pageshow", schedule);
    globe.addEventListener("load", schedule, {once: true});
    narrow.addEventListener("change", schedule);
    document.addEventListener("visibilitychange", safe(visibility));
    document.fonts?.ready.then(schedule);
    layout();
    debug?.initialized();
    if (!window.IntersectionObserver) {
      staticPicture("static", "intersection-observer-unavailable");
      return;
    }
    arm();
  })();
})();
