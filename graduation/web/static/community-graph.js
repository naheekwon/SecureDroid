"use strict";

(() => {
  const section = document.querySelector(".community-section");
  if (!section) return;
  const canvas = section.querySelector(".community-canvas");
  const atmosphere = section.querySelector(".graph-atmosphere");
  const field = section.querySelector(".graph-field");
  const fallback = section.querySelector(".graph-fallback");
  const tooltip = section.querySelector(".graph-tooltip");
  const targets = section.querySelector(".graph-node-targets");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const graphZoom = 1.07;
  const initialFocusSignature = "Ljavax/crypto/spec/DESKeySpec;.<init>:([B)V";
  let started = false;
  let visible = false;
  let frame = null;
  let nodes = [];
  let links = [];
  let depthOrder = [];
  let selected = null;
  let hovered = null;
  let width = 0, height = 0;
  let time = 0, previousTime = 0;
  let context;
  let atmosphereContext, atmosphereGround, atmosphereFade;
  let atmosphereKey = "";
  let clusterLights = [];
  let lights;
  const adjacency = new Map();
  const communities = new Map();

  function displayNode() { return hovered || selected; }

  const {createPointLight} = window.SecureDroidLights;
  function createHazeTexture(cluster) {
    const texture = document.createElement("canvas");
    const size = 384;
    texture.width = texture.height = size;
    texture.dataset.community = cluster.id;
    const brush = texture.getContext("2d");
    const kernel = document.createElement("canvas");
    kernel.width = kernel.height = 64;
    const kernelBrush = kernel.getContext("2d");
    const falloff = kernelBrush.createRadialGradient(32, 32, 0, 32, 32, 32);
    falloff.addColorStop(0, "rgba(255,255,255,1)");
    falloff.addColorStop(.25, "rgba(255,255,255,.68)");
    falloff.addColorStop(.65, "rgba(255,255,255,.12)");
    falloff.addColorStop(1, "rgba(255,255,255,0)");
    kernelBrush.fillStyle = falloff;
    kernelBrush.fillRect(0, 0, 64, 64);
    brush.globalCompositeOperation = "lighter";
    const kernelSize = size * .42;
    cluster.members.forEach(node => {
      const x = size * (.5 + (node.x - cluster.x) / (cluster.sigmaX * 7.2));
      const y = size * (.5 + (node.y - cluster.y) / (cluster.sigmaY * 7.2));
      brush.globalAlpha = .12 + .18 * Math.sqrt((node.degree + 1) / (cluster.maxDegree + 1));
      brush.drawImage(kernel, x - kernelSize / 2, y - kernelSize / 2, kernelSize, kernelSize);
    });
    const density = brush.getImageData(0, 0, size, size).data;
    let peak = 1;
    for (let i = 3; i < density.length; i += 4) peak = Math.max(peak, density[i]);
    const pixels = brush.createImageData(size, size);
    const hash = (x, y) => {
      let value = Math.imul(x, 374761393) + Math.imul(y, 668265263);
      value = Math.imul(value ^ (value >>> 13), 1274126177);
      return ((value ^ (value >>> 16)) >>> 0) / 4294967295;
    };
    const noise = (x, y) => {
      const ix = Math.floor(x), iy = Math.floor(y);
      const fx = x - ix, fy = y - iy;
      const u = fx * fx * (3 - 2 * fx), v = fy * fy * (3 - 2 * fy);
      const a = hash(ix, iy), b = hash(ix + 1, iy);
      const c = hash(ix, iy + 1), d = hash(ix + 1, iy + 1);
      return (a + (b - a) * u) * (1 - v) + (c + (d - c) * u) * v;
    };
    // A broad node-density envelope holds broken, domain-warped wisps, not a solid halo.
    for (let y = 0; y < size; y++) {
      for (let x = 0; x < size; x++) {
        const index = (y * size + x) * 4;
        const nx = (x - size / 2) / (size / 2), ny = (y - size / 2) / (size / 2);
        const u = x + (noise(x / 86 + cluster.id, y / 93) - .5) * 28 + cluster.id * 41;
        const v = y + (noise(x / 97, y / 81 + cluster.id) - .5) * 28;
        const cloud = noise(u / 58, v / 51) * .25 + noise(u / 27, v / 25) * .25
          + noise(u / 13, v / 12) * .23 + noise(u / 6, v / 5.5) * .17
          + noise(u / 3, v / 2.5) * .1;
        const wisps = Math.pow(Math.max(0, (cloud - .36) * 3.4), 1.7);
        const edge = Math.pow(Math.max(0, 1 - Math.pow(Math.max(Math.abs(nx), Math.abs(ny)), 4)), 2);
        const light = Math.pow(density[index + 3] / peak, .55)
          * wisps * Math.exp(-.4 * (nx * nx + ny * ny)) * edge;
        pixels.data[index] = 148;
        pixels.data[index + 1] = 166;
        pixels.data[index + 2] = 185;
        let alpha = Math.min(90, light * 90);
        // Keep C17's thin wisps intact; soften only its dense cloud highlights.
        if (cluster.id === 17 && alpha > 18) {
          const excess = alpha - 18;
          alpha = 18 + excess / (1 + excess / 55);
        }
        pixels.data[index + 3] = alpha;
      }
    }
    brush.putImageData(pixels, 0, 0);
    return texture;
  }

  function buildClusterLights() {
    const groups = [...communities.keys()].map(id => {
      const members = nodes.filter(node => node.community === id);
      if (members.length < 4) return null;
      const mass = d3.sum(members, node => node.degree);
      const weight = d3.sum(members, node => Math.sqrt(node.degree + 1));
      const x = d3.sum(members, node => node.x * Math.sqrt(node.degree + 1)) / weight;
      const y = d3.sum(members, node => node.y * Math.sqrt(node.degree + 1)) / weight;
      const sigmaX = Math.max(.008, Math.sqrt(d3.sum(members, node => Math.pow(node.x - x, 2) * Math.sqrt(node.degree + 1)) / weight));
      const sigmaY = Math.max(.008, Math.sqrt(d3.sum(members, node => Math.pow(node.y - y, 2) * Math.sqrt(node.degree + 1)) / weight));
      return { id, members, mass, weight, x, y, sigmaX, sigmaY, maxDegree: d3.max(members, node => node.degree) };
    }).filter(Boolean);
    const maxMass = Math.max(1, ...groups.map(group => group.mass));
    clusterLights = groups.map(group => ({
      ...group, strength: Math.pow(group.mass / maxMass, .55),
      primary: group.mass === maxMass, texture: createHazeTexture(group),
    }));
  }

  function prepareAtmosphereGround(top, graphHeight) {
    const key = `${width}:${height}:${top}`;
    if (key === atmosphereKey) return;
    atmosphereKey = key;
    atmosphereGround = document.createElement("canvas");
    atmosphereGround.width = atmosphere.width; atmosphereGround.height = atmosphere.height;
    const brush = atmosphereGround.getContext("2d");
    brush.setTransform(atmosphere.width / width, 0, 0, atmosphere.height / height, 0, 0);
    brush.beginPath(); brush.rect(0, top, width, graphHeight); brush.clip();
    const ground = brush.createRadialGradient(width * .48, top + graphHeight * .52, 0,
      width * .48, top + graphHeight * .52, Math.max(width, graphHeight) * .7);
    ground.addColorStop(0, "rgba(8,11,15,.2)");
    ground.addColorStop(.55, "rgba(5,8,12,.1)");
    ground.addColorStop(1, "rgba(0,0,0,0)");
    brush.fillStyle = ground;
    brush.fillRect(0, top, width, graphHeight);

    // Background dust is noninteractive decoration, separate from all API data and counts.
    const random = d3.randomLcg(.713);
    const count = width < 620 ? 14 : 36;
    for (let i = 0; i < count; i++) {
      const x = (random() * .92 + .04) * width;
      const y = top + (random() * .9 + .05) * graphHeight;
      const radius = .3 + random() * .3;
      const alpha = .09 + random() * .08;
      if (nodes.some(node => Math.hypot(node.x * (width - 24) + 12 - x, top + node.y * graphHeight - y) < 12)) continue;
      brush.fillStyle = `rgba(153,171,187,${alpha})`;
      brush.beginPath(); brush.arc(x, y, radius, 0, Math.PI * 2); brush.fill();
    }
    atmosphereFade = atmosphereContext.createLinearGradient(0, top, 0, top + graphHeight);
    atmosphereFade.addColorStop(0, "rgba(0,0,0,0)");
    atmosphereFade.addColorStop(.08, "rgba(0,0,0,1)");
    atmosphereFade.addColorStop(.9, "rgba(0,0,0,1)");
    atmosphereFade.addColorStop(1, "rgba(0,0,0,0)");
  }

  function drawAtmosphere(top, graphHeight) {
    if (!atmosphereContext) return;
    prepareAtmosphereGround(top, graphHeight);
    const brush = atmosphereContext;
    brush.clearRect(0, 0, width, height);
    brush.save();
    brush.beginPath(); brush.rect(0, top, width, graphHeight); brush.clip();
    brush.drawImage(atmosphereGround, 0, 0, width, height);
    clusterLights.forEach(cluster => {
      const x = d3.sum(cluster.members, node => node.px * Math.sqrt(node.degree + 1)) / cluster.weight;
      const y = d3.sum(cluster.members, node => node.py * Math.sqrt(node.degree + 1)) / cluster.weight;
      const sx = Math.sqrt(d3.sum(cluster.members, node => Math.pow(node.px - x, 2) * Math.sqrt(node.degree + 1)) / cluster.weight);
      const sy = Math.sqrt(d3.sum(cluster.members, node => Math.pow(node.py - y, 2) * Math.sqrt(node.degree + 1)) / cluster.weight);
      const w = Math.max(24, sx * 7.2), h = Math.max(24, sy * 7.2);
      const breath = reduced.matches ? 1 : 1 + (cluster.primary ? .055 : .015)
        * Math.sin(time * Math.PI * 2 / (cluster.primary ? 18 : 26));
      const hazeScale = cluster.primary ? .15 : cluster.id === 1 ? .55 : 1;
      const strength = (.52 + cluster.strength * .3) * breath * hazeScale;
      if (!cluster.primary) {
        brush.globalAlpha = strength * .24;
        brush.drawImage(cluster.texture, x - w * .6, y - h * .6, w * 1.2, h * 1.2);
      }
      brush.globalAlpha = strength;
      brush.drawImage(cluster.texture, x - w * .5, y - h * .5, w, h);
    });
    brush.globalAlpha = 1;
    brush.globalCompositeOperation = "destination-in";
    brush.fillStyle = atmosphereFade;
    brush.fillRect(0, top, width, graphHeight);
    brush.restore();
  }

  function showEvidence(node) {
    section.querySelector("#graph-selection-prompt").hidden = true;
    section.querySelector("#graph-selection-content").hidden = false;
    const split = node.label.indexOf(".") + 1;
    section.querySelector("#graph-selection-title").replaceChildren(
      document.createTextNode(node.label.slice(0, split)), document.createElement("wbr"),
      document.createTextNode(node.label.slice(split)),
    );
    section.querySelector("#graph-selection-detail").textContent = `커뮤니티 C${node.community} · 연결 ${adjacency.get(node.id).size}개`;
    tooltip.querySelector("strong").textContent = node.label;
    tooltip.querySelector("span").textContent = `C${node.community} · 표시 API ${communities.get(node.community)}개 · 연결 ${node.degree}개`;
    tooltip.hidden = false;
  }

  function restoreSelection() {
    hovered = null;
    if (selected) showEvidence(selected);
    else {
      section.querySelector("#graph-selection-prompt").hidden = false;
      section.querySelector("#graph-selection-content").hidden = true;
      tooltip.hidden = true;
    }
    requestFrame();
  }

  function selectNode(node) {
    nodes.forEach(item => { item.button.tabIndex = -1; });
    if (selected) selected.button.setAttribute("aria-pressed", "false");
    selected = node;
    selected.button.tabIndex = 0;
    selected.button.setAttribute("aria-pressed", "true");
    showEvidence(node);
    requestFrame();
  }

  function prepareLayout(payload) {
    nodes = payload.nodes.map(node => ({ ...node }));
    links = payload.links.map(link => ({ ...link }));
    const ranked = [...payload.communities].sort((a, b) => b.shown_api_count - a.shown_api_count || a.id - b.id);
    const anchors = [
      { x: 735, y: 245, spread: 71, depth: .48, angle: -.48 },
      { x: 365, y: 450, spread: 100, depth: .95, angle: .58 },
      { x: 825, y: 650, spread: 78, depth: .62, angle: -.55 },
      { x: 115, y: 690, spread: 53, depth: .28, angle: .35 },
      { x: 470, y: 750, spread: 52, depth: .42, angle: -.7 },
    ];
    const random = d3.randomLcg(.42);
    const normal = d3.randomNormal.source(random)(0, 1);
    nodes.forEach(node => adjacency.set(node.id, new Set()));
    links.forEach(link => {
      adjacency.get(link.source).add(link.target);
      adjacency.get(link.target).add(link.source);
    });
    const maxDegree = Math.max(1, ...nodes.map(node => adjacency.get(node.id).size));
    ranked.forEach((group, index) => {
      communities.set(group.id, group.shown_api_count);
      const anchor = anchors[index] || {
        x: 50 + random() * 950, y: 80 + random() * 740,
        spread: 0, depth: .12 + random() * .43, angle: 0,
      };
      const members = nodes.filter(node => node.community === group.id)
        .sort((a, b) => adjacency.get(b.id).size - adjacency.get(a.id).size || a.id - b.id);
      members.forEach((node, rank) => {
        node.degree = adjacency.get(node.id).size;
        const connected = node.degree > 0 && members.length > 1;
        node.hub = connected && rank === 0;
        node.ambientGlow = connected && rank / members.length < .24;
        const prominence = connected ? Math.sqrt(node.degree / Math.max(1, adjacency.get(members[0].id).size))
          * (.35 + .65 * Math.sqrt(node.degree / maxDegree)) : 0;
        const spread = anchor.spread * (.72 + Math.sqrt(rank / Math.max(1, members.length - 1)) * .5);
        const localX = normal() * spread;
        const localY = normal() * spread * .74;
        node.x = anchor.x + localX * Math.cos(anchor.angle) - localY * Math.sin(anchor.angle);
        node.y = anchor.y + localX * Math.sin(anchor.angle) + localY * Math.cos(anchor.angle);
        node.anchor = [node.x, node.y];
        node.depth = Math.max(.08, Math.min(1, anchor.depth + normal() * .15));
        node.radius = .5 + node.depth * .3 + prominence * 2.7;
        if (node.hub) {
          node.x = node.fx = anchor.x; node.y = node.fy = anchor.y;
          node.radius = 1.2 + Math.sqrt(node.degree / maxDegree) * 4.8;
        }
        node.radius *= 1.12;
        node.opacity = .28 + node.depth * .2 + Math.sqrt(node.degree / maxDegree) * .44;
        if (node.hub) node.opacity = .95;
        node.phase = random() * Math.PI * 2;
        node.focusLight = 0;
        node.neighborLight = 0;
      });
    });
    // Depth is a presentation layer, not a measured API property or a risk score.
    // Use weak forces around irregular cloud positions, avoiding uniformly packed disks.
    d3.forceSimulation(nodes)
      .force("x", d3.forceX(node => node.anchor[0]).strength(.2))
      .force("y", d3.forceY(node => node.anchor[1]).strength(.2))
      .force("charge", d3.forceManyBody().strength(-1.4))
      .force("collide", d3.forceCollide(node => node.radius + 1.4))
      .force("link", d3.forceLink(links).id(node => node.id).distance(38)
        .strength(link => link.source.community === link.target.community ? .002 : .0001))
      .stop().tick(180);
    const [minX, maxX] = d3.extent(nodes, node => node.x);
    const [minY, maxY] = d3.extent(nodes, node => node.y);
    nodes.forEach(node => {
      node.x = .51 + ((node.x - minX) / Math.max(1, maxX - minX) - .5) * .86 * graphZoom;
      node.y = .5 + ((node.y - minY) / Math.max(1, maxY - minY) - .5) * .92 * graphZoom;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "graph-node";
      button.setAttribute("aria-label", `${node.label}, community ${node.community}`);
      button.setAttribute("aria-pressed", "false");
      button.setAttribute("aria-describedby", "graph-tooltip");
      button.dataset.nodeId = node.id;
      button.dataset.degree = node.degree;
      button.dataset.visualRadius = node.radius.toFixed(3);
      button.dataset.depth = node.depth.toFixed(3);
      button.style.zIndex = Math.round(node.depth * 100);
      button.addEventListener("pointerenter", event => {
        if (event.pointerType === "touch") return;
        hovered = node; showEvidence(node); requestFrame();
      });
      button.addEventListener("pointerleave", restoreSelection);
      button.addEventListener("focus", () => { hovered = node; showEvidence(node); requestFrame(); });
      button.addEventListener("blur", restoreSelection);
      button.addEventListener("click", () => selectNode(node));
      button.addEventListener("keydown", event => {
        const steps = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
        if (!(event.key in steps)) return;
        event.preventDefault();
        const index = nodes.indexOf(node);
        const next = nodes[(index + steps[event.key] + nodes.length) % nodes.length];
        node.button.tabIndex = -1;
        next.button.tabIndex = 0;
        next.button.focus({ preventScroll: true });
      });
      button.tabIndex = -1;
      node.button = button;
      targets.append(button);
    });
    depthOrder = [...nodes].sort((a, b) => a.depth - b.depth);
    links.forEach(link => {
      link.depth = (link.source.depth + link.target.depth) / 2;
      link.bend = (random() - .5) * (link.source.community === link.target.community ? .2 : .85);
    });
    links.sort((a, b) => a.depth - b.depth);
    if (atmosphereContext) buildClusterLights();
    const initial = nodes.find(node => node.signature === initialFocusSignature)
      || [...nodes].sort((a, b) => b.degree - a.degree || a.id - b.id)[0];
    initial.button.tabIndex = 0;
  }

  function resize() {
    const bounds = field.getBoundingClientRect();
    width = bounds.width; height = bounds.height;
    const ratio = Math.min(devicePixelRatio || 1, 2);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    if (atmosphereContext) {
      atmosphere.width = canvas.width; atmosphere.height = canvas.height;
      atmosphereContext.setTransform(ratio, 0, 0, ratio, 0, 0);
      atmosphereKey = "";
    }
    requestFrame();
  }

  function draw(timestamp) {
    frame = null;
    if (!nodes.length || !width) return;
    const elapsed = previousTime ? Math.min(timestamp - previousTime, 50) / 1000 : 1 / 60;
    if (!reduced.matches) time += elapsed;
    previousTime = timestamp;
    const focus = displayNode();
    const neighbors = focus ? adjacency.get(focus.id) : new Set();
    context.clearRect(0, 0, width, height);
    const narrow = width < 620;
    const top = section.querySelector(".graph-heading").offsetHeight + (narrow ? 18 : 26);
    const graphHeight = height - top - 22;
    const graphTop = top - (narrow ? 10 : 20);
    const response = reduced.matches ? 1 : 1 - Math.exp(-elapsed / .16);
    nodes.forEach(node => {
      const drift = reduced.matches ? 0 : Math.sin(time * .25 + node.phase) * (1 + node.depth * 2);
      node.px = node.x * (width - 24) + 12 + drift * .3;
      node.py = graphTop + node.y * graphHeight + drift;
      node.button.style.left = `${node.px}px`;
      node.button.style.top = `${node.py}px`;
      node.focusLight += ((focus?.id === node.id ? 1 : 0) - node.focusLight) * response;
      node.neighborLight += ((neighbors.has(node.id) ? 1 : 0) - node.neighborLight) * response;
    });
    drawAtmosphere(graphTop, graphHeight);
    context.globalCompositeOperation = "lighter";
    links.forEach(link => {
      const a = link.source, b = link.target;
      const active = focus && (a.id === focus.id || b.id === focus.id);
      const cross = a.community !== b.community;
      const alpha = active ? .14 + link.depth * .06 : cross ? .018 + link.depth * .027 : .035 + link.depth * .055;
      context.strokeStyle = active ? `rgba(192,220,241,${alpha})` : `rgba(196,207,215,${alpha})`;
      context.lineWidth = active ? .55 : .35 + link.depth * .2;
      context.beginPath();
      context.moveTo(a.px, a.py);
      const dx = b.px - a.px, dy = b.py - a.py;
      context.bezierCurveTo(
        a.px + dx * .3 - dy * link.bend, a.py + dy * .3 + dx * link.bend,
        a.px + dx * .7 - dy * link.bend * .8, a.py + dy * .7 + dx * link.bend * .8,
        b.px, b.py,
      );
      context.stroke();
    });
    context.globalCompositeOperation = "source-over";
    depthOrder.forEach(node => {
      const radius = node.radius * (1 + .4 * node.focusLight) * (narrow ? .75 : 1);
      const sprite = node.focusLight > .01 ? lights.coolHub : node.hub ? lights.whiteHub
        : node.ambientGlow ? lights.silver : lights.white;
      // Community lighting is persistent; hover only adds a local point highlight.
      const extent = radius * 8;
      context.globalAlpha = Math.min(1, node.opacity + (1 - node.opacity) * node.focusLight
        + node.neighborLight * .18 * (1 - node.focusLight));
      context.drawImage(sprite, node.px - extent, node.py - extent, extent * 2, extent * 2);
    });
    context.globalAlpha = 1;
    context.globalCompositeOperation = "source-over";
    if (focus) {
      const box = tooltip.getBoundingClientRect();
      const gap = narrow ? 28 : 64;
      let x = focus.px + gap;
      if (x + box.width > width - 8) x = focus.px - box.width - gap;
      x = Math.max(8, x);
      const y = Math.max(top, Math.min(height - box.height - 8, focus.py - box.height - (narrow ? 24 : 52)));
      tooltip.style.left = `${x}px`;
      tooltip.style.top = `${y}px`;
      const endX = Math.max(x, Math.min(x + box.width, focus.px));
      const endY = y + box.height;
      const distance = Math.hypot(endX - focus.px, endY - focus.py);
      if (distance > 22) {
        context.strokeStyle = "rgba(211,227,238,.38)";
        context.lineWidth = .6;
        context.beginPath();
        context.moveTo(focus.px + (endX - focus.px) * 12 / distance, focus.py + (endY - focus.py) * 12 / distance);
        context.lineTo(endX, endY);
        context.stroke();
      }
    }
    if (visible && !document.hidden && !reduced.matches) frame = requestAnimationFrame(draw);
  }

  function requestFrame() {
    if (context && frame === null) frame = requestAnimationFrame(draw);
  }

  async function start() {
    if (started) return;
    started = true;
    try {
      context = canvas.getContext("2d");
      if (!context || !window.d3) throw new Error("Graph renderer unavailable");
      atmosphereContext = atmosphere?.getContext("2d");
      lights = {
        white: createPointLight(false, false, false), silver: createPointLight(false, false),
        whiteHub: createPointLight(false, true), coolHub: createPointLight(true, true),
      };
      const response = await fetch(section.dataset.graphUrl);
      if (!response.ok) throw new Error("Archive unavailable");
      const payload = await response.json();
      if (payload.mode !== "archived_graph_excerpt" || !payload.nodes.length) throw new Error("Invalid archive");
      section.querySelectorAll("[data-graph-stat]").forEach(element => {
        element.textContent = payload.summary[element.dataset.graphStat].toLocaleString("en-US");
      });
      prepareLayout(payload);
      new ResizeObserver(resize).observe(field);
      resize();
      fallback.hidden = true;
      section.dataset.graphState = "ready";
    } catch (error) {
      fallback.textContent = "저장된 그래프를 불러올 수 없습니다.";
      section.dataset.graphState = "unavailable";
    }
  }

  new IntersectionObserver(entries => {
    visible = entries[0].isIntersecting;
    if (visible) { start(); previousTime = 0; requestFrame(); }
    else if (frame !== null) { cancelAnimationFrame(frame); frame = null; }
  }, { rootMargin: "180px" }).observe(section);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && frame !== null) { cancelAnimationFrame(frame); frame = null; }
    else if (visible) { previousTime = 0; requestFrame(); }
  });
  reduced.addEventListener("change", () => { previousTime = 0; requestFrame(); });
})();
