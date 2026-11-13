"use strict";

(() => {
  let cleanup = () => {};
  window.mountSampleCommunityGraph = () => {
  cleanup();
  const element = document.getElementById("sample-community-graph");
  const record = document.getElementById("sample-graph-data");
  if (!element || !record || !window.d3) return;
  const data = JSON.parse(record.textContent);
  const svg = d3.select(element);
  const caption = document.getElementById("graph-node-label");
  const restingCaption = caption.textContent;
  const tooltip = document.getElementById("graph-api-tooltip");
  const plot = element.closest(".sample-graph-plot");
  const tooltipName = document.getElementById("graph-tooltip-name");
  const tooltipMeta = document.getElementById("graph-tooltip-meta");
  const tooltipLink = document.getElementById("graph-tooltip-detail");
  const detailUrl = tooltipLink.href;
  const nodes = data.nodes.map(node => ({...node}));
  const edges = data.edges.map(edge => ({...edge}));
  // Sparse panels need less visual tension, not extra links or invented points.
  const sparse = nodes.length <= 20 && edges.length <= nodes.length * 2;
  const edgeTone = sparse ? .7 : 1;
  svg.attr("data-density", sparse ? "sparse" : "dense");
  const byId = new Map(nodes.map(node => [node.id, node]));
  const neighbors = new Map(nodes.map(node => [node.id, new Set()]));
  data.edges.forEach(edge => {
    neighbors.get(edge.source).add(edge.target);
    neighbors.get(edge.target).add(edge.source);
  });
  const representatives = JSON.parse(element.dataset.representatives).filter(id => byId.has(id));
  const maxDegree = d3.max(nodes, node => node.degree) || 1;
  const strength = node => Math.pow(node.degree / maxDegree, 1.2);
  const radius = node => node.visualHub ? 1.4 + 2.8 * Math.sqrt(node.degree / maxDegree) : 1.2 + 1.8 * strength(node);
  const extent = node => radius(node) * 8;
  const interactionExtent = node => extent(node) * 1.4;
  const {createPointLight} = window.SecureDroidLights;
  const lights = {
    faint: createPointLight(false, false, false).toDataURL(),
    silver: createPointLight(false, false).toDataURL(),
    selected: createPointLight(true, false).toDataURL(),
  };
  let selected = null, hovered = null, focused = null;
  let width = 0, height = 0, scale = 1, labelMode = "";

  // Layout real components independently; a distant isolate must not stretch their edges.
  const unseen = new Set(nodes.map(node => node.id)), components = [];
  while (unseen.size) {
    const pending = [unseen.values().next().value], members = [];
    unseen.delete(pending[0]);
    for (let index = 0; index < pending.length; index++) {
      const id = pending[index];
      members.push(byId.get(id));
      neighbors.get(id).forEach(other => {
        if (unseen.delete(other)) pending.push(other);
      });
    }
    components.push({members, r: members.length === 1 ? .45 : Math.sqrt(members.length)});
  }
  components.sort((a, b) => b.members.length - a.members.length || a.members[0].id - b.members[0].id);
  d3.packSiblings(components);
  components.forEach(group => {
    const ids = new Set(group.members.map(node => node.id));
    const localEdges = data.edges.filter(edge => ids.has(edge.source) && ids.has(edge.target)).map(edge => ({...edge}));
    const hub = [...group.members].sort((a, b) => neighbors.get(b.id).size - neighbors.get(a.id).size || b.degree - a.degree || a.id - b.id)[0];
    hub.visualHub = group.members.length > 2;
    const random = d3.randomLcg(.42 + hub.id / 10000);
    const normal = d3.randomNormal.source(random)(0, 1);
    const ranked = [...group.members].sort((a, b) => b.degree - a.degree || a.id - b.id);
    ranked.forEach((node, index) => {
      const spread = (28 + Math.sqrt(group.members.length) * 6) * (.7 + .5 * Math.sqrt(index / Math.max(1, ranked.length - 1)));
      node.anchorX = node.x = normal() * spread;
      node.anchorY = node.y = normal() * spread * .76;
      if (node.visualHub) {
        node.anchorX = node.x = node.fx = 0;
        node.anchorY = node.y = node.fy = 0;
      }
    });
    // Match the home graph's cloud anchors and weak links, not a radial spring layout.
    d3.forceSimulation(group.members).randomSource(random)
      .force("link", d3.forceLink(localEdges).id(node => node.id).distance(38).strength(.008))
      .force("charge", d3.forceManyBody().strength(-4))
      .force("x", d3.forceX(node => node.anchorX).strength(.2))
      .force("y", d3.forceY(node => node.anchorY).strength(.2))
      .force("collision", d3.forceCollide(node => radius(node) + 6).iterations(3))
      .stop().tick(220);
    const cx = d3.mean(group.members, node => node.x), cy = d3.mean(group.members, node => node.y);
    const spread = d3.max(group.members, node => Math.hypot(node.x - cx, node.y - cy)) || 1;
    group.members.forEach(node => {
      const x = group.x + (node.x - cx) / spread * group.r * .84;
      const y = group.y + (node.y - cy) / spread * group.r * .84;
      node.x = x * Math.cos(-.24) - y * Math.sin(-.24);
      node.y = x * Math.sin(-.24) + y * Math.cos(-.24);
      delete node.fx; delete node.fy;
    });
  });
  edges.forEach(edge => { edge.source = byId.get(edge.source); edge.target = byId.get(edge.target); });
  const [minX, maxX] = d3.extent(nodes, node => node.x);
  const [minY, maxY] = d3.extent(nodes, node => node.y);
  const spanX = Math.max(1, maxX - minX), spanY = Math.max(1, maxY - minY);
  nodes.forEach(node => {
    node.u = (node.x - (minX + maxX) / 2) / spanX;
    node.v = (node.y - (minY + maxY) / 2) / spanY;
  });

  const maxWeight = d3.max(edges, edge => edge.weight) || 1;
  const densityDamping = Math.min(1, Math.sqrt(nodes.length * 2 / Math.max(1, edges.length)));
  // A faint under-stroke shares each real edge's exact path; it adds no relationships.
  const softLinks = svg.append("g").attr("class", "sample-edge-softness").attr("aria-hidden", "true")
    .selectAll("path").data(edges).join("path").attr("class", "sample-edge-soft")
    .style("--edge-soft-alpha", edge => (.025 + .02 * Math.sqrt(edge.weight / maxWeight)) * densityDamping * edgeTone);
  const links = svg.append("g").attr("class", "sample-edges").attr("aria-hidden", "true")
    .selectAll("path").data(edges).join("path").attr("class", "sample-edge")
    .style("--edge-alpha", edge => (.28 + .13 * Math.sqrt(edge.weight / maxWeight)) * densityDamping * edgeTone)
    .style("--edge-width", edge => .4 + .16 * Math.sqrt(edge.weight / maxWeight))
    .attr("data-source", edge => edge.source.id).attr("data-target", edge => edge.target.id)
    .attr("data-weight", edge => edge.weight);
  const points = svg.append("g").selectAll("g").data(nodes).join("g")
    .attr("class", "sample-node").attr("tabindex", 0).attr("role", "button")
    .attr("data-node-id", node => node.id).attr("aria-pressed", "false")
    .attr("aria-label", node => `${node.name}, 활성 차수 ${node.degree}, API 선택`)
    .attr("aria-description", node => node.signature);
  points.append("circle").attr("class", "node-hit").attr("r", 12).attr("fill", "transparent");
  // Use exactly the home graph's point-light texture, not shaded solid spheres.
  points.append("image").attr("class", "node-core")
    .attr("x", node => -extent(node)).attr("y", node => -extent(node))
    .attr("width", node => extent(node) * 2).attr("height", node => extent(node) * 2)
    .attr("href", node => node.visualHub || (!sparse && strength(node) > .45) ? lights.silver : lights.faint)
    .attr("opacity", node => sparse ? .58 + .34 * strength(node) : .64 + .36 * strength(node));
  points.append("image").attr("class", "node-focus-light")
    .attr("x", node => -extent(node)).attr("y", node => -extent(node))
    .attr("width", node => extent(node) * 2).attr("height", node => extent(node) * 2)
    .attr("href", lights.selected);
  points.append("title").text(node => node.signature);
  const labels = svg.append("g").attr("class", "sample-labels").attr("aria-hidden", "true");
  const guide = svg.append("path").attr("class", "sample-callout-guide").attr("aria-hidden", "true").attr("display", "none");

  function methodName(node) {
    const pieces = node.name.split(".");
    const method = pieces.pop();
    return method === "<init>" ? `${pieces.pop()}()` : method;
  }
  function intersects(a, b) {
    return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
  }
  function placeLabels() {
    const compact = matchMedia("(max-width: 600px)").matches;
    const ids = [...new Set([selected, ...representatives.slice(0, compact ? 1 : sparse || width < 420 ? 2 : 3)])]
      .filter(id => byId.has(id));
    const occupied = [];
    const labelNodes = labels.selectAll("g").data(ids, id => id).join(enter => {
      const group = enter.append("g");
      group.append("rect").attr("rx", 2);
      group.append("text").attr("x", 5).attr("y", 13);
      return group;
    }).attr("data-label-id", id => id).classed("is-selected", id => id === selected);
    labelNodes.each(function(id) {
      const node = byId.get(id), group = d3.select(this);
      const text = group.select("text").text(methodName(node));
      const maxLength = Math.min(176, width - 24);
      while (text.node().getComputedTextLength() > maxLength && text.text().length > 5) {
        text.text(text.text().replace(/\u2026$/, "").slice(0, -1) + "\u2026");
      }
      const w = Math.ceil(text.node().getComputedTextLength()) + 10, h = 19;
      const candidates = [];
      for (const gap of [11, 24, 40, 60]) {
        for (const [x, y] of [[node.x + gap, node.y - h / 2], [node.x - w - gap, node.y - h / 2],
          [node.x - w / 2, node.y + gap], [node.x - w / 2, node.y - h - gap]]) {
          const box = {x: Math.max(5, Math.min(width - w - 5, x)), y: Math.max(5, Math.min(height - h - 5, y)), w, h};
          const collisions = nodes.filter(other => intersects(box, {
            x: other.x - radius(other) - 3, y: other.y - radius(other) - 3,
            w: radius(other) * 2 + 6, h: radius(other) * 2 + 6
          })).length;
          box.cost = occupied.filter(other => intersects(box, other)).length * 10000 + collisions * 1000 + gap;
          candidates.push(box);
        }
      }
      const box = candidates.sort((a, b) => a.cost - b.cost)[0];
      occupied.push(box);
      group.attr("transform", `translate(${box.x},${box.y})`);
      group.select("rect").attr("width", w).attr("height", h);
    });
  }
  function curvePath(edge) {
    const a = edge.source, b = edge.target, dx = b.x - a.x, dy = b.y - a.y;
    const distance = Math.hypot(dx, dy);
    const seed = ((a.id * 31 + b.id * 17) % 997) / 996;
    const bend = (seed < .5 ? -1 : 1) * (.065 + Math.abs(seed - .5) * .23) * (.55 + .45 * Math.min(1, distance / 140)) * (sparse ? .5 : 1);
    return `M${a.x},${a.y} C${a.x + dx * .3 - dy * bend},${a.y + dy * .3 + dx * bend} ` +
      `${a.x + dx * .7 - dy * bend * .8},${a.y + dy * .7 + dx * bend * .8} ${b.x},${b.y}`;
  }
  function position() {
    links.attr("d", curvePath);
    softLinks.attr("d", curvePath);
    points.attr("transform", node => `translate(${node.x},${node.y})`);
    // Transparent hit circles must not cover a neighboring node's visible center.
    // The SVG fallback below assigns the remaining nearby space to the closest API.
    points.select(".node-hit").attr("r", node => Math.min(12,
      (d3.min(nodes.filter(other => other !== node), other => Math.hypot(other.x - node.x, other.y - node.y)) ?? 25) * .48));
    placeLabels();
  }
  function updateTooltip() {
    const node = byId.get(hovered ?? focused ?? selected);
    tooltip.hidden = !node;
    plot.classList.toggle("is-inspecting", Boolean(node));
    guide.attr("display", "none");
    if (!node) return;
    tooltipName.textContent = node.name;
    tooltipMeta.textContent = `C${data.community_id} / ${nodes.length} APIs / ${neighbors.get(node.id).size} links`;
    tooltip.title = node.signature;
    tooltip.dataset.nodeId = node.id;
    const target = new URL(detailUrl);
    target.hash = `api-${node.id}`;
    tooltipLink.href = target.href;
    tooltip.setAttribute("aria-label", `${node.name}, ${tooltipMeta.textContent}, API \uc0c1\uc138`);
    tooltipLink.setAttribute("aria-label", `${node.name} API \uc0c1\uc138`);
    tooltipLink.tabIndex = selected !== null ? 0 : -1;
    tooltipLink.style.pointerEvents = selected !== null ? "auto" : "none";
    const boxWidth = tooltip.offsetWidth, boxHeight = tooltip.offsetHeight;
    const gap = radius(node) + 22;
    // Prefer nearby empty space; never cover the inspected node or leave the panel.
    const candidates = [
      [node.x + gap, node.y - boxHeight - 12], [node.x - gap - boxWidth, node.y - boxHeight - 12],
      [node.x + gap, node.y + 12], [node.x - gap - boxWidth, node.y + 12],
      [node.x - boxWidth / 2, node.y - boxHeight - gap], [node.x - boxWidth / 2, node.y + gap],
      [8, 8], [width - boxWidth - 8, 8], [8, height - boxHeight - 8], [width - boxWidth - 8, height - boxHeight - 8]
    ].map(([x, y]) => {
      const box = {x: Math.max(8, Math.min(width - boxWidth - 8, x)), y: Math.max(8, Math.min(height - boxHeight - 8, y)), w: boxWidth, h: boxHeight};
      box.cost = Math.hypot(box.x + box.w / 2 - node.x, box.y + box.h / 2 - node.y) * .05;
      nodes.forEach(other => {
        const padding = radius(other) + (other === node ? 8 : 3);
        if (intersects(box, {x: other.x - padding, y: other.y - padding, w: padding * 2, h: padding * 2})) {
          box.cost += other === node ? 100000 : 10 + strength(other) * 8;
        }
        const action = {x: box.x + box.w - 38, y: box.y + box.h / 2 - 12, w: 24, h: 24};
        if (intersects(action, {x: other.x - padding, y: other.y - padding, w: padding * 2, h: padding * 2})) box.cost += 10000;
      });
      return box;
    }).sort((a, b) => a.cost - b.cost);
    const box = candidates[0];
    tooltip.style.left = `${box.x}px`;
    tooltip.style.top = `${box.y}px`;
    const endX = Math.max(box.x, Math.min(box.x + box.w, node.x));
    const endY = Math.max(box.y, Math.min(box.y + box.h, node.y));
    const distance = Math.hypot(endX - node.x, endY - node.y);
    if (distance > radius(node) + 10) {
      const start = (radius(node) + 7) / distance;
      guide.attr("display", null).attr("d", `M${node.x + (endX - node.x) * start},${node.y + (endY - node.y) * start} L${endX},${endY}`);
    }
  }
  let lastMeaningSelection;
  function paint() {
    const active = hovered ?? focused ?? selected;
    const related = neighbors.get(active) || new Set();
    points.classed("is-selected", node => node.id === selected)
      .classed("is-hovered", node => node.id === hovered || node.id === focused)
      .classed("is-neighbor", node => related.has(node.id))
      .classed("is-muted", node => active !== null && node.id !== active && !related.has(node.id))
      .attr("aria-pressed", node => String(node.id === selected));
    for (const strokes of [links, softLinks]) {
      strokes.classed("is-connected", edge => edge.source.id === active || edge.target.id === active)
        .classed("is-muted", edge => active !== null && edge.source.id !== active && edge.target.id !== active);
    }
    const node = byId.get(active);
    caption.textContent = node ? node.name : restingCaption;
    caption.title = node ? node.signature : "";
    placeLabels();
    updateTooltip();
    if (lastMeaningSelection !== selected) {
      lastMeaningSelection = selected;
      document.dispatchEvent(new CustomEvent("securedroid:api-selection", {detail: {id: selected}}));
    }
  }
  function select(node) {
    selected = node.id;
    points.filter(item => item.id === node.id).node().focus({preventScroll: true});
    paint();
  }
  const controller = new AbortController();
  document.addEventListener("securedroid:clear-api-selection", () => {
    selected = null; hovered = null; focused = null;
    paint();
  }, {signal:controller.signal});
  points.on("pointerenter", (event, node) => {
    if (event.pointerType !== "touch") { hovered = node.id; paint(); }
  }).on("pointerleave", event => {
    if (event.relatedTarget && tooltip.contains(event.relatedTarget)) return;
    hovered = null; paint();
  })
    .on("focus", (_, node) => { focused = node.id; paint(); })
    .on("blur", () => { focused = null; paint(); })
    .on("click", (event, node) => { event.stopPropagation(); select(node); })
    .on("keydown", (event, node) => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(node); }
      if (event.key === "Escape") { selected = null; hovered = null; focused = null; paint(); }
    }).call(d3.drag().clickDistance(4).filter(event => event.type !== "touchstart" && !event.button)
      .on("drag", (event, node) => {
        const margin = Math.max(30, interactionExtent(node) + 1);
        node.x = Math.max(margin, Math.min(width - margin, event.x));
        node.y = Math.max(margin, Math.min(height - margin, event.y));
        node.u = (node.x - width / 2) / (spanX * scale);
        node.v = (node.y - height / 2) / (spanY * scale);
        position(); updateTooltip();
      }));
  svg.on("click", event => {
    if (event.target !== element) return;
    const [x, y] = d3.pointer(event, element);
    const nearest = d3.least(nodes, node => Math.hypot(node.x - x, node.y - y));
    if (nearest && Math.hypot(nearest.x - x, nearest.y - y) <= 12) { select(nearest); return; }
    selected = null; hovered = null; focused = null; paint();
  });
  tooltip.addEventListener("pointerleave", () => { hovered = null; paint(); });
  tooltip.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    event.preventDefault();
    selected = null; hovered = null; focused = null;
    element.focus({preventScroll: true});
    paint();
  });
  function resize() {
    const w = Math.round(element.clientWidth), h = Math.round(element.clientHeight);
    const mode = matchMedia("(max-width: 600px)").matches ? "compact" : "full";
    if (!w || !h || (w === width && h === height && mode === labelMode)) return;
    width = w; height = h; labelMode = mode;
    svg.attr("viewBox", `0 0 ${width} ${height}`);
    // Fit the real distribution, including its largest selected light, in one
    // uniform scale. Nodes and labels keep their screen size and original shape.
    scale = Infinity;
    nodes.forEach(node => {
      const margin = Math.max(30, interactionExtent(node) + 12);
      const dx = Math.abs(node.u * spanX), dy = Math.abs(node.v * spanY);
      if (dx) scale = Math.min(scale, Math.max(1, width / 2 - Math.max(36, margin)) / dx);
      if (dy) scale = Math.min(scale, Math.max(1, height / 2 - margin) / dy);
    });
    // A pair or a small component should not expand across the entire panel.
    if (sparse) scale = Math.min(scale, Math.min(380, 160 + Math.max(0, nodes.length - 2) * 20) / Math.max(spanX, spanY));
    if (!Number.isFinite(scale)) scale = 1;
    nodes.forEach(node => {
      const margin = Math.max(30, interactionExtent(node) + 1);
      node.x = Math.max(margin, Math.min(width - margin, width / 2 + node.u * spanX * scale));
      node.y = Math.max(margin, Math.min(height - margin, height / 2 + node.v * spanY * scale));
    });
    position(); paint();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(element);
  // Local webfonts can settle after the first SVG layout. Re-measure labels only;
  // keep the actual node positions and current selection unchanged.
  document.fonts?.ready.then(() => {
    if (!controller.signal.aborted && element.isConnected && width) {
      placeLabels(); updateTooltip();
    }
  });
  matchMedia("(max-width: 600px)").addEventListener("change", resize, {signal:controller.signal});
  cleanup = () => { observer.disconnect(); controller.abort(); };
  };
  window.mountSampleCommunityGraph();
})();
