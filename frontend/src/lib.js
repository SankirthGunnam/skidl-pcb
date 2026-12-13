export const GROUPS = ["All", "Schematic", "Board", "3D"];

export const SIDE_TITLES = {
  projects: "Projects",
  views: "Views",
  checks: "Checks",
  chat: "Chat",
};

export const NOTE_COMMANDS = [
  { name: "error", hint: "Send as error" },
  { name: "warning", hint: "Send as warning" },
  { name: "info", hint: "Send as info" },
  { name: "note", hint: "Send as note" },
  { name: "send", hint: "Send the draft" },
  { name: "clear", hint: "Clear the draft" },
  { name: "open", hint: "Show open notes" },
  { name: "done", hint: "Show done notes" },
  { name: "all", hint: "Show every note" },
  { name: "help", hint: "List commands" },
  { name: "project", hint: "Create a project" },
];

export const SEVERITIES = new Set(["error", "warning", "info", "note"]);

export function isPhone() {
  return window.matchMedia("(max-width: 899px)").matches;
}

export function stored(key, fallback) {
  return localStorage.getItem(key) || fallback;
}

export function allViews(board) {
  const views = (board && board.views) || {};
  return [
    ...(views.schematic || []).map((item) => ({ ...item, group: "Schematic" })),
    ...(views.pcb_2d || []).map((item) => ({ ...item, group: "Board" })),
    ...(views.pcb_3d || []).map((item) => ({ ...item, group: "3D" })),
  ];
}

export function visibleViews(board, group) {
  const items = allViews(board);
  return group === "All" ? items : items.filter((item) => item.group === group);
}

export function currentView(board, group, selected) {
  const items = visibleViews(board, group);
  if (!items.length) return null;
  return items.find((item) => item.url === selected) || items[0];
}

export function viewSrc(item) {
  return item.url + "?t=" + encodeURIComponent(item.mtime || "");
}

export function viewLabel(item) {
  return item.title.startsWith(item.group) ? item.title : item.group + " · " + item.title;
}

export function severityClass(value) {
  const text = String(value || "").toLowerCase();
  if (text === "error") return "error";
  if (text === "warning") return "warning";
  if (text === "clean") return "clean";
  return "info";
}

export function boardSeverity(board) {
  if (!board) return "info";
  if ((board.drc_violations || 0) > 0 || (board.unconnected || 0) > 0 || (board.erc_errors || 0) > 0) return "error";
  if ((board.erc_warnings || 0) > 0) return "warning";
  if (board.drc_violations === 0 && board.erc_errors === 0) return "clean";
  return "info";
}

export function boardProblems(board) {
  if (!board) return [];
  return [
    ...(board.drc_findings || []).map((item) => ({ ...item, source: "DRC" })),
    ...(board.erc_findings || []).map((item) => ({ ...item, source: "ERC" })),
  ];
}

export function viewForProblem(board, item) {
  const views = allViews(board);
  if (item.source === "DRC") {
    return views.find((view) => view.title === "PCB front") || views.find((view) => view.group === "Board") || null;
  }
  const sheet = String(item.sheet || "/");
  const schematics = views.filter((view) => view.group === "Schematic");
  if (sheet === "/" || sheet === "") {
    return schematics.find((view) => !view.title.includes("·")) || schematics[0] || null;
  }
  const leaf = sheet.split("/").filter(Boolean).pop().toLowerCase();
  return schematics.find((view) => view.title.toLowerCase().includes(leaf)) || schematics[0] || null;
}

export async function readError(response) {
  const text = await response.text();
  try {
    const data = JSON.parse(text);
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail) && data.detail[0] && data.detail[0].msg) return data.detail[0].msg;
    if (typeof data.message === "string") return data.message;
  } catch {
    return text;
  }
  return text || "Request failed.";
}

export function sanitizeSvg(text) {
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  if (doc.querySelector("parsererror")) return "";
  doc.querySelectorAll("script, foreignObject").forEach((node) => node.remove());
  doc.querySelectorAll("*").forEach((node) => {
    [...node.attributes].forEach((attr) => {
      const name = attr.name.toLowerCase();
      const value = attr.value.trim().toLowerCase();
      if (name.startsWith("on") || value.startsWith("javascript:")) node.removeAttribute(attr.name);
    });
  });
  const svg = doc.documentElement;
  return svg && svg.tagName.toLowerCase() === "svg" ? svg.outerHTML : "";
}

export function contentBox(svg) {
  const view = svg.viewBox && svg.viewBox.baseVal;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  svg.querySelectorAll("path, rect, text, circle, ellipse, line, polyline, polygon, image").forEach((node) => {
    if (node.closest("defs, clipPath, mask, title, desc")) return;
    if (node.tagName === "rect" && view) {
      const width = Number(node.getAttribute("width"));
      const height = Number(node.getAttribute("height"));
      if (width >= view.width * 0.98 && height >= view.height * 0.98) return;
    }
    let box;
    try {
      box = node.getBBox();
    } catch {
      return;
    }
    if (!box || (!box.width && !box.height)) return;
    minX = Math.min(minX, box.x);
    minY = Math.min(minY, box.y);
    maxX = Math.max(maxX, box.x + box.width);
    maxY = Math.max(maxY, box.y + box.height);
  });
  if (!Number.isFinite(minX) || !view) {
    return { x: 0, y: 0, width: view ? view.width : 1, height: view ? view.height : 1 };
  }
  const pad = Math.max(4, Math.max(maxX - minX, maxY - minY) * 0.06);
  return {
    x: minX - pad,
    y: minY - pad,
    width: Math.max(1, maxX - minX + pad * 2),
    height: Math.max(1, maxY - minY + pad * 2),
  };
}

export function parseDraft(text) {
  const match = String(text || "").trim().match(/^\/([a-z]+)(?:\s+([\s\S]*))?$/i);
  if (!match) return { command: null, text: String(text || "").trim() };
  return { command: match[1].toLowerCase(), text: (match[2] || "").trim() };
}

export function slashQuery(text) {
  const match = text.match(/^\/([a-z]*)$/i);
  return match ? match[1].toLowerCase() : null;
}

export function chatClock(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

export function isChatError(message) {
  if (!message || message.role === "user" || message.partial) return false;
  const text = String(message.text || "");
  return /^(Cursor agent failed|Cursor agent stopped|Cursor agent returned|Cursor agent timed)/i.test(text)
    || /timed out after \d+ seconds/i.test(text);
}

export function errorTitle(text) {
  if (/timed out/i.test(text)) return "Timed out";
  if (/stopped before/i.test(text)) return "Stopped";
  return "Cursor agent failed";
}

function inlineParts(text) {
  const parts = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let last = 0;
  let match;
  while ((match = pattern.exec(text))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("`")) parts.push({ code: token.slice(1, -1) });
    else parts.push({ strong: token.slice(2, -2) });
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function chatBlocks(text) {
  const source = String(text || "");
  const blocks = [];
  const pieces = source.split(/```/);
  pieces.forEach((piece, index) => {
    if (index % 2 === 1) {
      blocks.push({ type: "code", text: piece.replace(/^\n/, "") });
      return;
    }
    piece.split(/\n{2,}/).forEach((part) => {
      const lines = part.split("\n");
      const list = lines.length > 0 && lines.every((line) => !line.trim() || /^\s*[-*]\s+/.test(line));
      if (list) {
        blocks.push({
          type: "list",
          items: lines.filter((line) => line.trim()).map((line) => line.replace(/^\s*[-*]\s+/, "")),
        });
      } else if (part.trim()) {
        blocks.push({ type: "p", lines: lines.map((line) => inlineParts(line)) });
      }
    });
  });
  return blocks;
}
