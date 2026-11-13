"use strict";

const lookupRulesElement = document.getElementById("sample-lookup-rules");
if (lookupRulesElement) {
  const rules = JSON.parse(lookupRulesElement.textContent);
  const input = document.getElementById("sample-number");
  const allowed = rules.allowed_ids === null ? null : new Set(rules.allowed_ids);
  function validateSampleNumber() {
    input.setCustomValidity("");
    if (input.validity.badInput || !/^-?[0-9]+$/.test(input.value)) {
      input.setCustomValidity(rules.integer_error);
    } else {
      const id = Number(input.value);
      if (!Number.isSafeInteger(id) || id < rules.first || id > rules.last || (allowed && !allowed.has(id))) {
        input.setCustomValidity(rules.range_error);
      }
    }
  }
  input.addEventListener("input", validateSampleNumber);
  input.addEventListener("invalid", validateSampleNumber);
  input.form.addEventListener("submit", event => {
    validateSampleNumber();
    if (!input.checkValidity()) {
      event.preventDefault();
      input.reportValidity();
    }
  });
}

document.querySelectorAll("[data-busy-form]").forEach(form => {
  form.addEventListener("submit", event => {
    if (form.getAttribute("aria-busy") === "true") {
      event.preventDefault();
      return;
    }
    form.setAttribute("aria-busy", "true");
    form.querySelector("button[type=submit]").disabled = true;
    form.querySelector(".busy-status").hidden = false;
  });
  window.addEventListener("pageshow", () => {
    form.removeAttribute("aria-busy");
    form.querySelector("button[type=submit]").disabled = false;
    form.querySelector(".busy-status").hidden = true;
  });
});

const dataElement = document.getElementById("sensitivity-data");
function expandDetails(target) {
  for (let current = target; current; current = current.parentElement) {
    if (current.tagName === "DETAILS") current.open = true;
  }
  return target;
}
function openAnchorDetails() {
  let id;
  try { id = decodeURIComponent(location.hash.slice(1)); } catch { return null; }
  return expandDetails(document.getElementById(id));
}
document.addEventListener("click", event => {
  const link = event.target.closest("a[href^='#']");
  if (!link || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  try { expandDetails(document.getElementById(decodeURIComponent(link.hash.slice(1)))); } catch { /* Ignore malformed anchors. */ }
});
window.addEventListener("hashchange", () => {
  const target = openAnchorDetails();
  if (target) requestAnimationFrame(() => target.scrollIntoView({ block: "start" }));
});
openAnchorDetails();
const communityChoices = [...document.querySelectorAll("[data-community-choice]")];
function chooseCommunity(id) {
  document.querySelectorAll("[data-community]").forEach(section => { section.hidden = section.dataset.community !== id; });
  communityChoices.forEach(link => {
    if (link.dataset.communityChoice === id) link.setAttribute("aria-current", "true");
    else link.removeAttribute("aria-current");
  });
}
function revealCommunityAnchor() {
  const target = openAnchorDetails();
  const section = target?.closest("[data-community]");
  if (section) chooseCommunity(section.dataset.community);
}
if (communityChoices.length) {
  chooseCommunity(communityChoices[0].dataset.communityChoice);
  revealCommunityAnchor();
  window.addEventListener("hashchange", revealCommunityAnchor);
  communityChoices.forEach(link => link.addEventListener("click", event => {
    event.preventDefault();
    chooseCommunity(link.dataset.communityChoice);
    const remainder = link.closest(".remaining-communities");
    if (remainder) remainder.open = false;
    history.pushState(null, "", link.hash);
    openAnchorDetails()?.scrollIntoView({ block: "start", behavior: "instant" });
  }));
}
if (dataElement) {
  const data = JSON.parse(dataElement.textContent);
  const groups = new Map(data.groups.map(group => [group.group_id, group]));
  const choices = [...document.querySelectorAll("[data-group-choice]")];
  function choose(id) {
    document.querySelectorAll("[data-group]").forEach(section => { section.hidden = section.dataset.group !== id; });
    choices.forEach(link => {
      if (link.dataset.groupChoice === id) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    });
  }
  choices.forEach(link => link.addEventListener("click", event => {
    event.preventDefault();
    choose(link.dataset.groupChoice);
    history.replaceState(null, "", link.hash);
    openAnchorDetails();
    document.getElementById(`group-${link.dataset.groupChoice}`).scrollIntoView({ block: "start" });
  }));
  const fromHash = location.hash.replace("#group-", "");
  const firstComputed = data.groups.find(group => group.change)?.group_id;
  if (choices.length) choose(groups.has(fromHash) ? fromHash : firstComputed || choices[0].dataset.groupChoice);
  document.querySelectorAll("[data-investigation-group]").forEach(link => link.addEventListener("click", event => {
    event.preventDefault();
    choose(link.dataset.investigationGroup);
    history.replaceState(null, "", link.hash);
    document.getElementById(`group-${link.dataset.investigationGroup}`).scrollIntoView({ block: "start" });
  }));
  function revealGroupAnchor() {
    const target = openAnchorDetails();
    const section = target?.closest("[data-group]");
    if (section) choose(section.dataset.group);
  }
  window.addEventListener("hashchange", revealGroupAnchor);
  revealGroupAnchor();

  document.querySelectorAll("[data-comparison]").forEach(element => {
    const group = groups.get(element.dataset.comparison);
    if (!group || group.comparison.status !== "ok" || !window.d3) return;
    function draw() {
      const width = element.clientWidth;
      if (!width) return;
      const height = 190, left = 34, right = width - 16, top = 30, bottom = 155;
      const values = group.comparison.draws.map(item => item.delta_signed);
      const observed = group.change.delta_signed;
      let [low, high] = d3.extent([...values, observed, 0]);
      const padding = Math.max((high - low) * .06, 1e-6);
      low -= padding; high += padding;
      const x = d3.scaleLinear().domain([low, high]).range([left, right]);
      const bins = d3.bin().domain(x.domain()).thresholds(14)(values);
      const y = d3.scaleLinear().domain([0, d3.max(bins, bin => bin.length) || 1]).nice().range([bottom, top]);
      element.replaceChildren();
      const svg = d3.select(element).append("svg").attr("viewBox", `0 0 ${width} ${height}`).attr("aria-hidden", "true");
      svg.selectAll("rect").data(bins).join("rect").attr("x", bin => x(bin.x0) + 1).attr("y", bin => y(bin.length))
        .attr("width", bin => Math.max(0, x(bin.x1) - x(bin.x0) - 2)).attr("height", bin => bottom - y(bin.length)).attr("fill", "#697870");
      svg.append("g").attr("transform", `translate(0,${bottom})`).call(d3.axisBottom(x).ticks(width < 420 ? 3 : 5).tickFormat(d3.format("+.3f")));
      svg.append("g").attr("transform", `translate(${left},0)`).call(d3.axisLeft(y).ticks(3).tickFormat(d3.format("d")));
      svg.selectAll(".domain, .tick line").attr("stroke", "#39463f");
      svg.selectAll(".tick text").attr("fill", "#a8b5ad").attr("font-size", 10);
      svg.append("line").attr("x1", x(observed)).attr("x2", x(observed)).attr("y1", top).attr("y2", bottom).attr("stroke", "#f1f5f2").attr("stroke-width", 1.5);
      svg.append("text").attr("x", Math.max(left + 48, Math.min(right - 48, x(observed)))).attr("y", 16)
        .attr("text-anchor", "middle").attr("fill", "#f1f5f2").attr("font-size", 11).text("선택 집합 ΔD");
    }
    new ResizeObserver(draw).observe(element);
    draw();
  });
}
