(() => {
  "use strict";

  if (window.__phosMermaidRendererInitialized) return;
  window.__phosMermaidRendererInitialized = true;

  const states = new WeakMap();
  let renderId = 0;
  let configuredScheme = null;
  let renderQueue = Promise.resolve();

  function activeScheme() {
    return document.querySelector("[data-md-color-scheme]")?.getAttribute("data-md-color-scheme") || "default";
  }

  function configure(scheme) {
    if (configuredScheme === scheme) return;
    const dark = scheme === "slate";
    const text = dark ? "#eef6ff" : "#0f172a";
    const line = dark ? "#94A3B8" : "#475569";
    const surface = dark ? "#1e293b" : "#f8fafc";
    const background = dark ? "#10172f" : "#ffffff";

    window.mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      suppressErrorRendering: true,
      theme: "base",
      fontFamily: "system-ui, sans-serif",
      themeVariables: {
        background: "transparent",
        mainBkg: surface,
        primaryColor: surface,
        primaryTextColor: text,
        primaryBorderColor: line,
        secondaryColor: dark ? "#273449" : "#e2e8f0",
        secondaryTextColor: text,
        secondaryBorderColor: line,
        tertiaryColor: dark ? "#162238" : "#f1f5f9",
        tertiaryTextColor: text,
        tertiaryBorderColor: line,
        textColor: text,
        lineColor: line,
        clusterBkg: "transparent",
        clusterBorder: line,
        edgeLabelBackground: background,
        actorBkg: surface,
        actorBorder: line,
        actorTextColor: text,
        actorLineColor: line,
        signalColor: line,
        signalTextColor: text,
        labelBoxBkgColor: surface,
        labelBoxBorderColor: line,
        labelTextColor: text,
        noteBkgColor: dark ? "#273449" : "#fef3c7",
        noteTextColor: text,
        noteBorderColor: line,
      },
    });
    configuredScheme = scheme;
  }

  function showError(block, error, state) {
    if (!state.error) {
      state.error = document.createElement("p");
      state.error.className = "phos-mermaid-error";
      state.error.setAttribute("role", "status");
      state.error.setAttribute("aria-live", "polite");
      (state.output || block).after(state.error);
    }
    const detail = String(error?.message || "unknown syntax or rendering error")
      .replace(/[\u0000-\u001f\u007f]/g, " ")
      .slice(0, 240);
    state.error.textContent = `Mermaid diagram could not be rendered (${detail}). Its source remains available on this page.`;
  }

  async function renderBlock(block, force = false) {
    let state = states.get(block);
    if (!state) {
      state = { pending: null, scheme: null, output: null, error: null, rendered: false };
      states.set(block, state);
    }
    const scheme = activeScheme();
    if (state.pending) return state.pending;
    if (!force && state.rendered && state.scheme === scheme) return;

    const source = block.textContent.trim();
    if (!source) return;

    const pending = (async () => {
      try {
        configure(scheme);
        const id = `phos-mermaid-${++renderId}`;
        const result = await window.mermaid.render(id, source);
        if (!block.isConnected) return;

        let output = state.output;
        if (!output) {
          output = document.createElement("div");
          output.className = "mermaid phos-mermaid-output";
          output.setAttribute("role", "img");
          output.setAttribute("aria-label", "Rendered Mermaid diagram");
          block.after(output);
          state.output = output;
        }
        output.innerHTML = result.svg;
        result.bindFunctions?.(output);
        block.hidden = true;
        block.setAttribute("aria-hidden", "true");
        block.dataset.phosMermaidRendered = "true";
        state.rendered = true;
        state.scheme = scheme;
        state.error?.remove();
        state.error = null;
      } catch (error) {
        block.hidden = false;
        block.removeAttribute("aria-hidden");
        showError(block, error, state);
      } finally {
        state.pending = null;
        if (block.isConnected && state.scheme !== activeScheme() && state.rendered) {
          queueMicrotask(() => { void schedule(block, true); });
        }
      }
    })();
    state.pending = pending;
    return pending;
  }

  function schedule(block, force = false) {
    const queued = renderQueue.then(() => renderBlock(block, force));
    renderQueue = queued.catch(() => {});
    return queued;
  }

  function scan(root = document) {
    const blocks = [];
    if (root.nodeType === Node.ELEMENT_NODE && root.matches?.(".md-typeset pre.mermaid")) blocks.push(root);
    root.querySelectorAll?.(".md-typeset pre.mermaid").forEach((block) => blocks.push(block));
    blocks.forEach((block) => { void schedule(block); });
  }

  const contentObserver = new MutationObserver((records) => {
    records.forEach((record) => record.addedNodes.forEach((node) => {
      if (node.nodeType === Node.ELEMENT_NODE) scan(node);
    }));
  });

  let themeTimer = null;
  const themeObserver = new MutationObserver(() => {
    const scheme = activeScheme();
    if (scheme === configuredScheme) return;
    window.clearTimeout(themeTimer);
    themeTimer = window.setTimeout(() => {
      document.querySelectorAll(".md-typeset pre.mermaid").forEach((block) => {
        void schedule(block);
      });
    }, 80);
  });

  function initialize() {
    scan();
    if (document.body) contentObserver.observe(document.body, { childList: true, subtree: true });
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-md-color-scheme"] });
    if (document.body) themeObserver.observe(document.body, { attributes: true, attributeFilter: ["data-md-color-scheme"] });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize, { once: true });
  } else {
    initialize();
  }
  if (window.document$?.subscribe) window.document$.subscribe(initialize);
})();
