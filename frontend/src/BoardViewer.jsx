import { useEffect, useRef, useState } from "react";
import { contentBox, sanitizeSvg, viewLabel, viewSrc } from "./lib.js";

function fitBox(viewport, box, phone) {
  if (!box.imageW || !box.imageH || !viewport.clientWidth || !viewport.clientHeight) return null;
  const image = { x: 0, y: 0, width: box.imageW, height: box.imageH };
  const content = box.content && box.content.width && box.content.height ? box.content : image;
  const pad = phone ? 12 : 36;
  const vw = viewport.clientWidth;
  const vh = viewport.clientHeight;
  const scaleFor = (target) => Math.min((vw - pad * 2) / target.width, (vh - pad * 2) / target.height);
  let target = content;
  let fitScale = scaleFor(content);
  if (box.imageW * fitScale > vw - 8 || box.imageH * fitScale > vh - 8) {
    target = image;
    fitScale = scaleFor(image);
  }
  return {
    fitScale,
    scale: fitScale,
    x: vw / 2 - (target.x + target.width / 2) * fitScale,
    y: vh / 2 - (target.y + target.height / 2) * fitScale,
  };
}

export default function BoardViewer({ item, indexLabel, fitToken, onStep }) {
  const viewportRef = useRef(null);
  const stageRef = useRef(null);
  const viewRef = useRef({ scale: 1, fitScale: 1, x: 0, y: 0, fitted: true, imageW: 0, imageH: 0, content: null });
  const pointers = useRef(new Map());
  const pan = useRef(null);
  const pinch = useRef(null);
  const [zoomLabel, setZoomLabel] = useState("100%");
  const [fitted, setFitted] = useState(true);
  const [ready, setReady] = useState(false);
  const source = item ? viewSrc(item) : "";
  const kind = item ? item.group : "";
  const title = item ? viewLabel(item) : "No view";

  function paint() {
    const stage = stageRef.current;
    const view = viewRef.current;
    if (!stage) return;
    stage.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`;
    const pct = view.fitScale ? Math.round((view.scale / view.fitScale) * 100) : 100;
    setZoomLabel(pct + "%");
    setFitted(view.fitted);
  }

  function fit() {
    const viewport = viewportRef.current;
    const view = viewRef.current;
    if (!viewport || !view.imageW || !view.imageH) return;
    const phone = viewport.clientWidth > 0 && viewport.clientWidth < 900;
    const next = fitBox(viewport, view, phone);
    if (!next) return;
    view.fitScale = next.fitScale;
    view.scale = next.scale;
    view.x = next.x;
    view.y = next.y;
    view.fitted = true;
    paint();
  }

  function zoomAt(factor, clientX, clientY) {
    const viewport = viewportRef.current;
    const view = viewRef.current;
    if (!viewport) return;
    const rect = viewport.getBoundingClientRect();
    const px = clientX - rect.left;
    const py = clientY - rect.top;
    const min = Math.max(0.05, view.fitScale * 0.2);
    const max = Math.max(8, view.fitScale * 16);
    const next = Math.min(max, Math.max(min, view.scale * factor));
    if (next === view.scale) return;
    const ratio = next / view.scale;
    view.x = px - (px - view.x) * ratio;
    view.y = py - (py - view.y) * ratio;
    view.scale = next;
    view.fitted = false;
    paint();
  }

  function zoomBy(factor) {
    const viewport = viewportRef.current;
    if (!viewport) return;
    const rect = viewport.getBoundingClientRect();
    zoomAt(factor, rect.left + rect.width / 2, rect.top + rect.height / 2);
  }

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return undefined;
    if (!source) {
      stage.replaceChildren();
      stage.style.display = "none";
      setReady(false);
      return undefined;
    }
    let cancelled = false;
    const token = source;
    stage.style.display = "block";
    stage.classList.toggle("dark-art", kind === "3D");

    async function load() {
      if (item.url.endsWith(".png")) {
        const image = new Image();
        image.alt = title;
        await new Promise((resolve, reject) => {
          image.onload = resolve;
          image.onerror = reject;
          image.src = token;
        });
        if (cancelled) return;
        const view = viewRef.current;
        view.imageW = image.naturalWidth;
        view.imageH = image.naturalHeight;
        view.content = { x: 0, y: 0, width: view.imageW, height: view.imageH };
        image.style.width = view.imageW + "px";
        image.style.height = view.imageH + "px";
        stage.replaceChildren(image);
        setReady(true);
        requestAnimationFrame(fit);
        return;
      }
      const response = await fetch(token, { cache: "no-store" });
      const markup = sanitizeSvg(await response.text());
      if (cancelled) return;
      stage.innerHTML = markup;
      const svg = stage.querySelector("svg");
      if (!svg) {
        setReady(false);
        return;
      }
      const box = svg.viewBox.baseVal;
      svg.removeAttribute("width");
      svg.removeAttribute("height");
      svg.style.width = box.width + "px";
      svg.style.height = box.height + "px";
      const view = viewRef.current;
      view.imageW = box.width;
      view.imageH = box.height;
      view.content = contentBox(svg);
      setReady(true);
      requestAnimationFrame(fit);
    }

    load().catch(() => {
      if (!cancelled) setReady(false);
    });
    return () => {
      cancelled = true;
    };
  }, [source, kind, title]);

  useEffect(() => {
    if (!ready) return undefined;
    const viewport = viewportRef.current;
    if (!viewport) return undefined;
    const observer = new ResizeObserver(() => {
      if (viewRef.current.fitted) fit();
    });
    observer.observe(viewport);
    if (viewRef.current.fitted) requestAnimationFrame(fit);
    return () => observer.disconnect();
  }, [ready, fitToken]);

  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport) return undefined;

    function onWheel(event) {
      event.preventDefault();
      zoomAt(Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY);
    }

    function span() {
      const points = [...pointers.current.values()];
      if (points.length < 2) return 0;
      return Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
    }

    function onDown(event) {
      if (!viewRef.current.imageW) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      viewport.setPointerCapture(event.pointerId);
      if (pointers.current.size >= 2) {
        pan.current = null;
        pinch.current = { span: span() };
        viewport.classList.remove("panning");
        return;
      }
      const view = viewRef.current;
      pan.current = { x: event.clientX, y: event.clientY, ox: view.x, oy: view.y };
      viewport.classList.add("panning");
    }

    function onMove(event) {
      if (!pointers.current.has(event.pointerId)) return;
      pointers.current.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (pinch.current && pointers.current.size >= 2) {
        const next = span();
        if (pinch.current.span > 0 && next > 0) {
          const points = [...pointers.current.values()];
          zoomAt(next / pinch.current.span, (points[0].x + points[1].x) / 2, (points[0].y + points[1].y) / 2);
        }
        pinch.current.span = next;
        return;
      }
      if (!pan.current) return;
      const view = viewRef.current;
      view.x = pan.current.ox + (event.clientX - pan.current.x);
      view.y = pan.current.oy + (event.clientY - pan.current.y);
      view.fitted = false;
      paint();
    }

    function onUp(event) {
      if (event && event.pointerId != null) pointers.current.delete(event.pointerId);
      if (pointers.current.size < 2) pinch.current = null;
      if (pointers.current.size === 0) {
        pan.current = null;
        viewport.classList.remove("panning");
      }
    }

    viewport.addEventListener("wheel", onWheel, { passive: false });
    viewport.addEventListener("pointerdown", onDown);
    viewport.addEventListener("pointermove", onMove);
    viewport.addEventListener("pointerup", onUp);
    viewport.addEventListener("pointercancel", onUp);
    return () => {
      viewport.removeEventListener("wheel", onWheel);
      viewport.removeEventListener("pointerdown", onDown);
      viewport.removeEventListener("pointermove", onMove);
      viewport.removeEventListener("pointerup", onUp);
      viewport.removeEventListener("pointercancel", onUp);
    };
  }, []);

  return (
    <section className="viewer">
      <div className="viewer-bar">
        <button type="button" className="icon-button" title="Previous view" aria-label="Previous view" onClick={() => onStep(-1)}>‹</button>
        <div className="viewer-title">{title}</div>
        <span className="view-count">{indexLabel}</span>
        <button type="button" className="icon-button" title="Next view" aria-label="Next view" onClick={() => onStep(1)}>›</button>
        <button type="button" className="icon-button zoom-control" title="Zoom out" aria-label="Zoom out" onClick={() => zoomBy(1 / 1.25)}>−</button>
        <div className="zoom-readout">{zoomLabel}</div>
        <button type="button" className="icon-button zoom-control" title="Zoom in" aria-label="Zoom in" onClick={() => zoomBy(1.25)}>+</button>
        <button type="button" className={fitted ? "active" : ""} title="Fit the view" onClick={fit}>Fit</button>
      </div>
      <div className="viewport" ref={viewportRef} onDoubleClick={fit}>
        <div id="stage" ref={stageRef} />
        {!ready ? <div className="empty">Waiting for a board view.</div> : null}
      </div>
    </section>
  );
}
