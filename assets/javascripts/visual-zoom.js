(() => {
  "use strict";

  if (window.__phosVisualZoomInitialized) return;
  window.__phosVisualZoomInitialized = true;

  const MIN_ZOOM = 0.5;
  const MAX_ZOOM = 4;
  const ZOOM_STEP = 0.25;
  const visualStates = new WeakMap();
  let activeVisual = null;
  let returnFocus = null;
  const pointers = new Map();
  let pinchStart = null;

  const button = (label, title, text, action) => {
    const element = document.createElement("button");
    element.type = "button";
    element.setAttribute("aria-label", label);
    element.title = title;
    element.textContent = text;
    element.addEventListener("click", action);
    return element;
  };

  const dialog = document.createElement("dialog");
  dialog.className = "phos-zoom-dialog";
  dialog.setAttribute("aria-label", "Expanded visual viewer");

  const toolbar = document.createElement("div");
  toolbar.className = "phos-zoom-toolbar";
  toolbar.setAttribute("role", "toolbar");
  toolbar.setAttribute("aria-label", "Visual zoom controls");

  const stage = document.createElement("div");
  stage.className = "phos-zoom-stage";
  stage.tabIndex = 0;
  stage.setAttribute("role", "region");
  stage.setAttribute("aria-label", "Expanded visual; use arrow keys to pan and plus or minus to zoom");

  const status = document.createElement("output");
  status.setAttribute("aria-live", "polite");
  status.setAttribute("aria-label", "Current zoom level");

  const zoomOut = button("Zoom out", "Zoom out", "−", () => changeZoom(-ZOOM_STEP));
  const zoomIn = button("Zoom in", "Zoom in", "+", () => changeZoom(ZOOM_STEP));
  const reset = button("Reset zoom", "Reset zoom", "↺", () => setZoom(1, true));
  const fullscreen = button("Toggle fullscreen", "Toggle fullscreen viewer", "⛶", toggleFullscreen);
  const close = button("Close expanded viewer", "Close expanded viewer", "×", closeDialog);
  toolbar.append(zoomOut, zoomIn, reset, status, fullscreen, close);
  dialog.append(toolbar, stage);
  document.body.append(dialog);

  function getState(target) {
    if (!visualStates.has(target)) visualStates.set(target, { zoom: 1 });
    return visualStates.get(target);
  }

  function setZoom(value, resetPosition = false) {
    if (!activeVisual) return;
    const next = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value));
    const previous = activeVisual.state.zoom;
    const ratio = next / previous;
    activeVisual.state.zoom = next;
    const visual = stage.firstElementChild;
    if (visual) visual.style.transform = `scale(${next})`;
    stage.classList.toggle("is-pannable", next > 1);
    status.value = `${Math.round(next * 100)}%`;
    status.textContent = status.value;
    if (resetPosition) {
      stage.scrollTo({ left: 0, top: 0, behavior: "auto" });
    } else if (ratio !== 1) {
      stage.scrollLeft *= ratio;
      stage.scrollTop *= ratio;
    }
  }

  function changeZoom(delta) {
    if (activeVisual) setZoom(activeVisual.state.zoom + delta);
  }

  function uniquifySvgIds(svg) {
    if (!(svg instanceof SVGElement)) return;
    const prefix = `phos-zoom-${globalThis.crypto?.randomUUID?.() || Date.now()}`;
    const elements = [svg, ...svg.querySelectorAll("[id]")];
    const ids = new Map();
    elements.forEach((element) => {
      const oldId = element.getAttribute("id");
      if (oldId) {
        const newId = `${prefix}-${oldId}`;
        ids.set(oldId, newId);
        element.setAttribute("id", newId);
      }
    });
    const rewrite = (value) => value
      .replace(/url\(#([^)]+)\)/g, (match, id) => ids.has(id) ? `url(#${ids.get(id)})` : match)
      .replace(/^#(.+)$/, (match, id) => ids.has(id) ? `#${ids.get(id)}` : match);
    [svg, ...svg.querySelectorAll("*")].forEach((element) => {
      [...element.attributes].forEach((attribute) => {
        if (attribute.value.includes("url(#") || attribute.name === "href" || attribute.name === "xlink:href") {
          element.setAttribute(attribute.name, rewrite(attribute.value));
        }
        if (attribute.name === "aria-labelledby" || attribute.name === "aria-describedby") {
          element.setAttribute(attribute.name, attribute.value.split(/\s+/).map((id) => ids.get(id) || id).join(" "));
        }
      });
      if (element.tagName.toLowerCase() === "style") element.textContent = rewrite(element.textContent);
    });
  }

  function openViewer(target, trigger) {
    const source = target.querySelector("svg") || target.querySelector("img") || target;
    const rect = source.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    activeVisual = { target, state: getState(target) };
    returnFocus = trigger;
    const clone = source.cloneNode(true);
    uniquifySvgIds(clone);
    clone.classList.add("phos-zoom-visual");
    clone.removeAttribute("id");
    clone.style.width = `${rect.width}px`;
    clone.style.height = `${rect.height}px`;
    clone.style.transform = `scale(${activeVisual.state.zoom})`;
    stage.replaceChildren(clone);
    stage.scrollTo({ left: 0, top: 0, behavior: "auto" });
    dialog.showModal();
    setZoom(activeVisual.state.zoom);
    close.focus();
  }

  function closeDialog() {
    if (dialog.open) dialog.close();
  }

  function toggleFullscreen() {
    if (document.fullscreenElement) {
      document.exitFullscreen?.();
    } else if (dialog.classList.contains("is-expanded")) {
      dialog.classList.remove("is-expanded");
    } else if (dialog.requestFullscreen) {
      dialog.requestFullscreen().catch(() => dialog.classList.add("is-expanded"));
    } else {
      dialog.classList.add("is-expanded");
    }
  }

  dialog.addEventListener("close", () => {
    stage.replaceChildren();
    pointers.clear();
    pinchStart = null;
    activeVisual = null;
    if (returnFocus?.isConnected) returnFocus.focus({ preventScroll: true });
    returnFocus = null;
  });

  function addTrigger(target, type, description) {
    if (target.dataset.phosZoomReady === "true") return;
    target.dataset.phosZoomReady = "true";
    const trigger = button(
      `Open ${type} in expanded viewer${description ? `: ${description}` : ""}`,
      `Open ${type} in expanded viewer`,
      "⤢",
      () => openViewer(target, trigger),
    );
    trigger.className = "phos-zoom-trigger";
    target.append(trigger);
  }

  function enhanceImage(image) {
    if (image.dataset.phosZoomReady === "true") return;
    const alt = (image.getAttribute("alt") || "").trim();
    const source = image.getAttribute("src") || "";
    if (!alt || /(?:logo|favicon|social|touch|icon)(?:[-_.\/]|$)/i.test(source)) return;

    let subject = image;
    const anchor = image.closest("a");
    if (anchor && anchor.parentElement?.closest(".md-typeset")) subject = anchor;

    const wrapper = document.createElement("span");
    wrapper.className = "phos-zoomable-image";
    subject.before(wrapper);
    wrapper.append(subject);
    image.dataset.phosZoomReady = "true";
    addTrigger(wrapper, "image", alt);
  }

  function enhanceRenderedDiagram(node) {
    const diagram = node.matches?.(".md-typeset .mermaid")
      ? node
      : node.closest?.(".md-typeset .mermaid");
    if (diagram) enhanceDiagram(diagram);
  }

  function enhanceDiagram(container) {
    if (container.dataset.phosZoomReady === "true") return;
    if (!container.querySelector("svg")) return;
    container.classList.add("phos-zoomable-diagram");
    addTrigger(container, "diagram", "Mermaid");
  }

  function scan(root = document) {
    if (root.nodeType === Node.ELEMENT_NODE && root.matches?.("img")) enhanceImage(root);
    root.querySelectorAll?.(".md-typeset img").forEach(enhanceImage);
    if (root.nodeType === Node.ELEMENT_NODE && root.matches?.(".md-typeset .mermaid")) enhanceDiagram(root);
    root.querySelectorAll?.(".md-typeset .mermaid").forEach(enhanceDiagram);
  }

  stage.addEventListener("pointerdown", (event) => {
    if (!activeVisual || event.target.closest(".phos-zoom-toolbar")) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    stage.setPointerCapture?.(event.pointerId);
    if (pointers.size === 2) {
      const [first, second] = [...pointers.values()];
      pinchStart = {
        distance: Math.hypot(first.x - second.x, first.y - second.y),
        zoom: activeVisual.state.zoom,
      };
      stage.classList.remove("is-panning");
    } else if (activeVisual.state.zoom > 1) {
      stage.classList.add("is-panning");
    }
  });

  stage.addEventListener("pointermove", (event) => {
    if (!pointers.has(event.pointerId) || !activeVisual) return;
    const previous = pointers.get(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size >= 2 && pinchStart) {
      const [first, second] = [...pointers.values()];
      const distance = Math.hypot(first.x - second.x, first.y - second.y);
      if (pinchStart.distance > 0) setZoom(pinchStart.zoom * distance / pinchStart.distance);
      return;
    }
    if (activeVisual.state.zoom > 1) {
      stage.scrollLeft -= event.clientX - previous.x;
      stage.scrollTop -= event.clientY - previous.y;
    }
  });

  const endPan = (event) => {
    pointers.delete(event.pointerId);
    if (stage.hasPointerCapture?.(event.pointerId)) stage.releasePointerCapture(event.pointerId);
    pinchStart = null;
    stage.classList.toggle("is-panning", pointers.size === 1 && activeVisual?.state.zoom > 1);
  };
  stage.addEventListener("pointerup", endPan);
  stage.addEventListener("pointercancel", endPan);
  stage.addEventListener("keydown", (event) => {
    if (!activeVisual) return;
    if (event.key === "+" || event.key === "=") changeZoom(ZOOM_STEP);
    else if (event.key === "-") changeZoom(-ZOOM_STEP);
    else if (event.key === "0") setZoom(1, true);
    else if (event.key.startsWith("Arrow")) {
      const direction = { ArrowLeft: [-48, 0], ArrowRight: [48, 0], ArrowUp: [0, -48], ArrowDown: [0, 48] }[event.key];
      stage.scrollBy({ left: direction[0], top: direction[1] });
    } else return;
    event.preventDefault();
  });

  const observer = new MutationObserver((records) => {
    for (const record of records) {
      if (record.type === "childList") record.addedNodes.forEach((node) => {
        if (node.nodeType === Node.ELEMENT_NODE) {
          scan(node);
          enhanceRenderedDiagram(node);
        }
      });
      if (record.target.nodeType === Node.ELEMENT_NODE) enhanceRenderedDiagram(record.target);
    }
  });

  function initialize() {
    scan();
    observer.observe(document.body, { childList: true, subtree: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initialize, { once: true });
  } else {
    initialize();
  }
  if (window.document$?.subscribe) window.document$.subscribe(initialize);
})();
