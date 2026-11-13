"use strict";

// Temporary observer: never starts/restarts playback without the diagnostic button.
// No network requests, persistence, preference changes or backend integration.
(() => {
  if (new URLSearchParams(location.search).get("debugMotion") !== "1") return;
  const expectedVersion = "methodology-flow/2026-11-03-reentry-2";
  const reduced = matchMedia("(prefers-reduced-motion: reduce)");
  const record = {version: null, scriptURL: null, initialization: "not-started",
    state: "waiting", reason: "script-not-started", terminal: null, errors: [], history: []};
  let probe, replay, panel;
  const states = {waiting: "대기", running: "실행", complete: "완료", skipped: "생략", error: "오류"};
  const reasons = {
    "script-not-started": "애니메이션 코드 실행 표식 없음 (로드·차단 여부 확인)",
    "initializing": "코드 실행 중 · 초기화 진행",
    "waiting-for-visual-entry": "시각화 영역의 충분한 화면 진입 대기",
    "visual-left-viewport": "시각화 전체가 화면 밖으로 벗어나 다음 진입 준비",
    "visual-entry": "화면 진입 조건 충족 · 순차 재생",
    "timeline-finished": "모든 단계의 타임라인 종료",
    "intersection-observer-unavailable": "IntersectionObserver 미지원으로 자동 모션 생략",
    "visualization-not-found": "실제 시각화 DOM을 찾지 못함",
    "runtime-error": "코드 오류로 정적 완성 화면 표시",
    "script-load-failed": "애니메이션 파일을 불러오지 못함",
    "explicit-debug-reset": "진단 버튼으로 숨김 초기 상태 복원",
    "explicit-debug-replay": "진단 버튼으로 화면 진입 조건만 우회",
    "document-hidden-paused": "탭이 숨겨져 진행 시간 일시 정지",
    "document-visible-resumed": "탭이 다시 보여 이어 재생",
    "mobile-stage-scrolled-past": "모바일에서 재생 시작 후 지나간 단계 완료 처리",
    "watchdog-recovery": "프레임 루프 지연으로 복구 타이머가 현재 단계 완료 처리",
    "static-fallback": "정적 완성 화면 대체 처리"
  };
  function snapshot() {
    const root = document.querySelector("[data-method-flow]");
    const script = [...document.scripts].find(s => s.src.includes("/methodology-flow.js"));
    let controller = null;
    try { controller = probe?.() || null; } catch (error) { controller = {probeError: String(error)}; }
    return {
      diagnosticVersion: "motion-debug/2026-11-03-1", url: location.href,
      expectedVersion, loadedVersion: record.version, scriptURL: record.scriptURL || script?.src || null,
      versionMatches: record.version === expectedVersion, initialization: record.initialization,
      reducedMotion: reduced.matches, visibility: document.visibilityState,
      viewport: {width: innerWidth, height: innerHeight, scrollY, devicePixelRatio},
      userAgent: navigator.userAgent, state: record.state, reason: record.reason,
      terminal: record.terminal, rootFound: Boolean(root),
      targetCount: root?.querySelectorAll("[data-method-stage]").length || 0,
      rootState: root?.dataset.flowState || null, rootFallback: root?.dataset.flowFallback || null,
      controller, panels: [...(root?.querySelectorAll(".method-panel") || [])].map(el => {
        const css = getComputedStyle(el);
        return {classes: el.className, opacity: css.opacity, transform: css.transform,
          display: css.display, visibility: css.visibility, inlineStyle: el.getAttribute("style")};
      }),
      errors: record.errors, history: record.history
    };
  }
  function report(state, reason, detail = "") {
    const changed = record.state !== state || record.reason !== reason || record.detail !== detail;
    Object.assign(record, {state, reason, detail});
    if (state === "error" && record.initialization !== "success") record.initialization = "failed";
    if (state === "complete" || state === "skipped" || state === "error") record.terminal = {state, reason, detail};
    if (changed) {
      record.history.push({ms: Math.round(performance.now()), state, reason, detail,
        reducedMotion: reduced.matches, visibility: document.visibilityState, scrollY});
      if (record.history.length > 40) record.history.shift();
    }
    render();
  }
  function error(value) {
    record.errors.push(String(value?.stack || value));
    if (record.errors.length > 10) record.errors.shift();
  }
  window.SecureDroidMotionDebug = {
    loaded(version, scriptURL) {
      Object.assign(record, {version, scriptURL, initialization: "starting"});
      report("waiting", "initializing");
    },
    initialized() { record.initialization = "success"; },
    connect(read, reset) { probe = read; replay = reset; },
    report, error, snapshot
  };
  // Registered in the head BEFORE the animation script, including load errors.
  window.addEventListener("error", event => {
    const file = event.target?.src || event.filename || "";
    error(event.error || event.message || `Resource load failed: ${file}`);
    if (file.includes("methodology-flow.js")) report("error", event.target?.src ? "script-load-failed" : "runtime-error");
    else render();
  }, true);
  window.addEventListener("unhandledrejection", event => { error(event.reason); render(); });

  function render() {
    if (!panel) return;
    const data = snapshot();
    const set = (key, value) => {
      const node = panel.querySelector(`[data-motion-value="${key}"]`);
      if (node.textContent !== value) node.textContent = value;
    };
    set("url", data.url);
    set("version", data.loadedVersion || "미실행 · 실행 버전 확인 불가");
    const init = {"not-started": "시작 표식 없음", starting: "진행 중", success: "성공", failed: "실패"};
    set("init", `${init[data.initialization]} · 모션 준비 ${data.controller?.armed ? "예" : "아니오"}`);
    set("reduced", data.reducedMotion ? "reduce = true" : "reduce = false (no-preference)");
    set("policy", data.controller?.motionPolicy === "methodology-entry-always" ? "Methodology 등장만 모션 감소와 관계없이 자동 실행 · 설정 저장 없음" : "확인 대기");
    set("visibility", data.visibility);
    const names = ["지구", "분석", "점검"];
    const targets = data.controller?.targets?.map(t => `${names[t.index]}: ${t.found ? "발견" : "없음"} / 화면 ${t.inViewport ? "안" : "밖"} / 충분한 진입 ${t.enoughVisible ? "예" : "아니오"}`).join("\n");
    set("targets", `${data.targetCount}/3개 · 관찰자 ${data.controller?.observerAttached ? "연결" : "비활성"}\n${targets || "진입 상태 확인 불가"}`);
    set("state", `${states[data.state]} · ${data.rootState || "DOM 상태 없음"} · 재생 ${data.controller?.runs || 0}회 / 초기화 ${data.controller?.resets || 0}회`);
    set("reason", reasons[data.reason] || data.reason);
    set("terminal", data.terminal ? `${states[data.terminal.state]}: ${reasons[data.terminal.reason] || data.terminal.reason}` : "아직 없음");
    set("mode", data.controller?.manualPlayback ? "명시적 진단 재생" : "스크롤 진입 자동 재생");
    for (let i = 0; i < 4; i++) {
      const style = data.panels[i];
      set(`panel${i}`, style ? `${style.opacity}\n${style.transform}` : "요소 없음");
    }
    set("extra", JSON.stringify({expectedVersion, versionMatches: data.versionMatches,
      scriptURL: data.scriptURL, viewport: data.viewport, errors: data.errors, history: data.history}, null, 2));
    panel.querySelector("[data-motion-replay]").disabled = typeof replay !== "function";
  }
  document.addEventListener("DOMContentLoaded", () => {
    panel = document.getElementById("motion-debug");
    if (!panel) return;
    const feedback = panel.querySelector('[data-motion-value="feedback"]');
    panel.querySelector("[data-motion-replay]").addEventListener("click", () => {
      feedback.textContent = "숨김 초기 상태부터 같은 타임라인을 재생합니다.";
      replay?.();
    });
    const copy = panel.querySelector("[data-motion-copy]");
    copy.disabled = false;
    copy.addEventListener("click", async () => {
      const text = JSON.stringify(snapshot(), null, 2);
      try {
        await navigator.clipboard.writeText(text);
        feedback.textContent = "진단 결과를 복사했습니다. 재생이 보였는지도 함께 알려주세요.";
      } catch {
        const area = panel.querySelector("[data-motion-copy-text]");
        area.hidden = false; area.value = text; area.focus(); area.select();
        feedback.textContent = "아래 선택된 진단 결과를 직접 복사해 주세요.";
      }
    });
    render();
    setInterval(render, 100);
  }, {once: true});
})();
