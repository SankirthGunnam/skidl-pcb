import { useEffect, useRef } from "react";
import { contentBox, sanitizeSvg, viewSrc } from "./lib.js";

const svgCache = new Map();
const boxCache = new Map();

async function svgMarkup(item) {
  const key = viewSrc(item);
  if (svgCache.has(key)) return svgCache.get(key);
  const response = await fetch(key, { cache: "no-store" });
  const markup = sanitizeSvg(await response.text());
  svgCache.set(key, markup);
  return markup;
}

export default function Thumb({ item }) {
  const host = useRef(null);

  useEffect(() => {
    const node = host.current;
    if (!node || !item) return undefined;
    let cancelled = false;

    async function paint() {
      if (!item.url.endsWith(".svg")) {
        node.replaceChildren();
        const image = document.createElement("img");
        image.alt = "";
        image.src = viewSrc(item);
        node.append(image);
        return;
      }
      const markup = await svgMarkup(item);
      if (cancelled || !node.isConnected) return;
      node.innerHTML = markup;
      const svg = node.querySelector("svg");
      if (!svg) return;
      const key = viewSrc(item);
      let box = boxCache.get(key);
      if (!box) {
        box = contentBox(svg);
        boxCache.set(key, box);
      }
      const view = svg.viewBox.baseVal;
      svg.style.width = view.width + "px";
      svg.style.height = view.height + "px";
      if (!node.clientWidth || !node.clientHeight || !box.width || !box.height) return;
      const scale = Math.min(node.clientWidth / box.width, node.clientHeight / box.height);
      const x = (node.clientWidth - box.width * scale) / 2 - box.x * scale;
      const y = (node.clientHeight - box.height * scale) / 2 - box.y * scale;
      svg.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    }

    paint().catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [item]);

  return <span className="thumb" ref={host} />;
}
