const groups = ["All", "Schematic", "Board", "3D"];
    const sideTitles = { projects: "Projects", views: "Views", checks: "Checks", chat: "Chat" };
    const state = {
      boards: [],
      events: [],
      boardName: localStorage.getItem("pcb-board") || "",
      selected: localStorage.getItem("pcb-view") || "",
      group: localStorage.getItem("pcb-group") || "All",
      activity: localStorage.getItem("pcb-activity") || "views",
      sidebarOpen: localStorage.getItem("pcb-sidebar") !== "closed",
      sidebarWidth: Number(localStorage.getItem("pcb-sidebar-width")) || 280,
      sidebarStack: Number(localStorage.getItem("pcb-sidebar-stack")) || 0,
      editor: localStorage.getItem("pcb-editor") || "viewer",
      noteSeverity: localStorage.getItem("pcb-note-severity") || "warning",
      noteFilter: localStorage.getItem("pcb-note-filter") || "all",
      slashIndex: 0,
      chatNotice: "",
      chatSendError: "",
      openErrors: {},
      chat: { busy: false, error: "", phase: "", session_id: "", messages: [] },
      chatBusySeen: false,
      chatSending: false,
      chatPoll: 0,
      notes: [],
      panelOpen: localStorage.getItem("pcb-panel") === "open",
      panelTab: localStorage.getItem("pcb-panel-tab") || "problems",
      problems: [],
      revision: "",
      navRevision: "",
      pendingFit: true,
      fitted: true,
      scale: 1,
      fitScale: 1,
      x: 0,
      y: 0,
      imageW: 0,
      imageH: 0,
      content: null,
      loadedSrc: "",
      loadToken: 0,
      pan: null,
    };
    if (state.activity === "notes") state.activity = "chat";
    const phone = window.matchMedia("(max-width: 899px)");
    if (phone.matches && state.activity === "views") state.sidebarOpen = false;
    if (!sideTitles[state.activity]) state.activity = "views";
    if (state.panelTab === "notes") state.panelTab = "problems";
    if (state.editor !== "overview") state.editor = "viewer";

    const el = id => document.getElementById(id);
    const stage = el("stage");
    const viewport = el("viewport");

    function escapeHtml(value) {
      return String(value).replace(/[&<>"']/g, char => ({
        "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
      }[char]));
    }

    async function readError(response) {
      const text = await response.text();
      try {
        const data = JSON.parse(text);
        if (typeof data.detail === "string") return data.detail;
        if (Array.isArray(data.detail) && data.detail[0] && data.detail[0].msg) {
          return data.detail[0].msg;
        }
        if (typeof data.message === "string") return data.message;
      } catch (error) {
        return text;
      }
      return text || "Request failed.";
    }

    function currentBoard() {
      const found = state.boards.find(board => board.name === state.boardName);
      if (found || state.boardName) return found || null;
      return state.boards[0] || null;
    }

    function allViews(board) {
      const views = (board && board.views) || {};
      return [
        ...(views.schematic || []).map(item => ({ ...item, group: "Schematic" })),
        ...(views.pcb_2d || []).map(item => ({ ...item, group: "Board" })),
        ...(views.pcb_3d || []).map(item => ({ ...item, group: "3D" })),
      ];
    }

    function visibleViews(board) {
      const items = allViews(board);
      return state.group === "All" ? items : items.filter(item => item.group === state.group);
    }

    function currentView(board) {
      const items = visibleViews(board);
      if (!items.length) return null;
      return items.find(item => item.url === state.selected) || items[0];
    }

    function src(item) {
      return item.url + "?t=" + encodeURIComponent(item.mtime || "");
    }

    function viewLabel(item) {
      return item.title.startsWith(item.group) ? item.title : item.group + " · " + item.title;
    }

    const thumbCache = new Map();
    const boxCache = new Map();

    async function svgText(item) {
      const key = src(item);
      let text = thumbCache.get(key);
      if (!text) {
        text = (await (await fetch(key, { cache: "no-store" })).text()).replace(/<script[\s\S]*?<\/script>/gi, "");
        thumbCache.set(key, text);
      }
      return text;
    }

    let measureChain = Promise.resolve();

    function measuredBox(item) {
      const key = src(item);
      if (boxCache.has(key)) return Promise.resolve(boxCache.get(key));
      const run = measureChain.then(async () => {
        if (boxCache.has(key)) return boxCache.get(key);
        const measure = el("measure");
        measure.innerHTML = await svgText(item);
        const svg = measure.querySelector("svg");
        const box = svg ? contentBox(svg) : null;
        measure.replaceChildren();
        if (box) boxCache.set(key, box);
        return box;
      });
      measureChain = run.catch(() => {});
      return run;
    }

    async function paintThumb(host, item) {
      if (!host) return;
      if (!item.url.endsWith(".svg")) {
        host.innerHTML = `<img alt="" src="${src(item)}">`;
        return;
      }
      const text = await svgText(item);
      const box = await measuredBox(item);
      if (!host.isConnected) return;
      host.innerHTML = text;
      const svg = host.querySelector("svg");
      if (!svg || !box || !host.clientWidth || !host.clientHeight) return;
      const view = svg.viewBox.baseVal;
      svg.style.width = view.width + "px";
      svg.style.height = view.height + "px";
      const scale = Math.min(host.clientWidth / box.width, host.clientHeight / box.height);
      const x = (host.clientWidth - box.width * scale) / 2 - box.x * scale;
      const y = (host.clientHeight - box.height * scale) / 2 - box.y * scale;
      svg.style.transform = `translate(${x}px, ${y}px) scale(${scale})`;
    }

    function applyTransform() {
      stage.style.transform = `translate(${state.x}px, ${state.y}px) scale(${state.scale})`;
      const pct = state.fitScale ? Math.round((state.scale / state.fitScale) * 100) : 100;
      el("zoom").textContent = pct + "%";
      el("fit").classList.toggle("primary", state.fitted);
    }

    function contentBox(svg) {
      const view = svg.viewBox && svg.viewBox.baseVal;
      let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
      svg.querySelectorAll("path, rect, text, circle, ellipse, line, polyline, polygon, image").forEach(node => {
        if (node.closest("defs, clipPath, mask, title, desc")) return;
        if (node.tagName === "rect" && view) {
          const width = Number(node.getAttribute("width") || 0);
          const height = Number(node.getAttribute("height") || 0);
          if (Math.abs(width - view.width) < 1 && Math.abs(height - view.height) < 1) return;
        }
        let box;
        try { box = node.getBBox(); } catch (error) { return; }
        if (!box || (!box.width && !box.height)) return;
        minX = Math.min(minX, box.x);
        minY = Math.min(minY, box.y);
        maxX = Math.max(maxX, box.x + box.width);
        maxY = Math.max(maxY, box.y + box.height);
      });
      if (!Number.isFinite(minX) || !view) {
        return { x: 0, y: 0, width: view ? view.width : state.imageW, height: view ? view.height : state.imageH };
      }
      const pad = Math.max(4, Math.max(maxX - minX, maxY - minY) * 0.06);
      return {
        x: minX - pad,
        y: minY - pad,
        width: Math.max(1, maxX - minX + pad * 2),
        height: Math.max(1, maxY - minY + pad * 2),
      };
    }

    function fitView() {
      const phone = viewport.clientWidth > 0 && viewport.clientWidth < 900;
      const box = phone && state.imageW && state.imageH
        ? { x: 0, y: 0, width: state.imageW, height: state.imageH }
        : state.content;
      if (!box || !box.width || !box.height || !viewport.clientWidth || !viewport.clientHeight) return;
      const pad = 36;
      const vw = viewport.clientWidth;
      const vh = viewport.clientHeight;
      state.fitScale = Math.min((vw - pad * 2) / box.width, (vh - pad * 2) / box.height);
      state.scale = state.fitScale;
      state.x = vw / 2 - (box.x + box.width / 2) * state.scale;
      state.y = vh / 2 - (box.y + box.height / 2) * state.scale;
      state.fitted = true;
      state.pendingFit = false;
      applyTransform();
    }

    function zoomAt(factor, clientX, clientY) {
      const rect = viewport.getBoundingClientRect();
      const px = clientX - rect.left;
      const py = clientY - rect.top;
      const min = Math.max(0.05, state.fitScale * 0.2);
      const max = Math.max(8, state.fitScale * 16);
      const next = Math.min(max, Math.max(min, state.scale * factor));
      if (next === state.scale) return;
      const ratio = next / state.scale;
      state.x = px - (px - state.x) * ratio;
      state.y = py - (py - state.y) * ratio;
      state.scale = next;
      state.fitted = false;
      applyTransform();
    }

    function zoomBy(factor) {
      const rect = viewport.getBoundingClientRect();
      zoomAt(factor, rect.left + rect.width / 2, rect.top + rect.height / 2);
    }

    function finishLoad(fit) {
      if (fit || state.fitted) fitView();
      else applyTransform();
    }

    async function loadView(item, fit) {
      const nextSrc = src(item);
      if (state.loadedSrc === nextSrc) {
        if (fit) fitView();
        return;
      }
      const token = ++state.loadToken;
      state.pendingFit = fit;
      state.loadedSrc = nextSrc;
      stage.classList.toggle("dark-art", item.group === "3D");
      if (item.url.endsWith(".png")) {
        const image = new Image();
        image.alt = item.title;
        image.onload = () => {
          if (token !== state.loadToken) return;
          state.imageW = image.naturalWidth;
          state.imageH = image.naturalHeight;
          state.content = { x: 0, y: 0, width: state.imageW, height: state.imageH };
          image.style.width = state.imageW + "px";
          image.style.height = state.imageH + "px";
          stage.replaceChildren(image);
          finishLoad(fit);
        };
        image.src = nextSrc;
        return;
      }
      const response = await fetch(nextSrc, { cache: "no-store" });
      const text = await response.text();
      if (token !== state.loadToken) return;
      stage.innerHTML = text.replace(/<script[\s\S]*?<\/script>/gi, "");
      const svg = stage.querySelector("svg");
      if (!svg) return;
      const view = svg.viewBox.baseVal;
      svg.removeAttribute("width");
      svg.removeAttribute("height");
      svg.style.width = view.width + "px";
      svg.style.height = view.height + "px";
      state.imageW = view.width;
      state.imageH = view.height;
      state.content = contentBox(svg);
      finishLoad(fit);
    }

    function showView(item, fit) {
      if (!item) {
        state.loadedSrc = "";
        stage.replaceChildren();
        stage.style.display = "none";
        el("empty").style.display = "grid";
        el("view-title").textContent = "No view";
        el("view-index").textContent = "0 / 0";
        return;
      }
      state.selected = item.url;
      localStorage.setItem("pcb-view", state.selected);
      el("empty").style.display = "none";
      stage.style.display = "block";
      el("view-title").textContent = viewLabel(item);
      const items = visibleViews(currentBoard());
      const index = items.findIndex(view => view.url === item.url);
      el("view-index").textContent = (index + 1) + " / " + items.length;
      loadView(item, fit);
    }

    function showViewer() {
      state.editor = "viewer";
      localStorage.setItem("pcb-editor", state.editor);
    }

    function selectView(url, fit) {
      const board = currentBoard();
      const item = allViews(board).find(view => view.url === url) || currentView(board);
      if (item && state.group !== "All" && item.group !== state.group) {
        state.group = item.group;
        localStorage.setItem("pcb-group", state.group);
      }
      if (item) {
        state.selected = item.url;
        localStorage.setItem("pcb-view", state.selected);
      }
      showViewer();
      state.pendingFit = fit !== false;
      renderChrome();
      showView(item, fit !== false);
    }

    function step(delta) {
      const items = visibleViews(currentBoard());
      if (!items.length) return;
      const current = currentView(currentBoard());
      const index = Math.max(0, items.findIndex(item => item.url === (current && current.url)));
      const next = items[(index + delta + items.length) % items.length];
      selectView(next.url, true);
    }

    function renderFilters() {
      el("filters").innerHTML = groups.map(name =>
        `<button type="button" data-group="${name}" class="${state.group === name ? "active" : ""}">${name}</button>`
      ).join("");
    }

    function paintList(host, items) {
      const paint = () => items.forEach(item => {
        paintThumb(host.querySelector(`[data-thumb="${CSS.escape(item.url)}"]`), item).catch(() => {});
      });
      paint();
      requestAnimationFrame(paint);
    }

    function renderNavigator(board) {
      const items = visibleViews(board);
      const selected = currentView(board);
      el("views").innerHTML = groups.filter(name => name !== "All").map(group => {
        const rows = items.filter(item => item.group === group);
        if (!rows.length) return "";
        return `<div class="group">${group}</div><div class="view-list">${rows.map(item => `
          <button type="button" class="view-item ${selected && item.url === selected.url ? "active" : ""}" data-view="${escapeHtml(item.url)}">
            <span class="thumb" data-thumb="${escapeHtml(item.url)}"></span>
            <span>${escapeHtml(item.title)}</span>
          </button>`).join("")}</div>`;
      }).join("") || "<p class='muted'>No views in this group yet.</p>";
      paintList(el("views"), items);
    }

    function renderOverview(board) {
      const items = allViews(board);
      el("cards").innerHTML = items.map(item => `
        <button type="button" class="card ${state.selected === item.url ? "active" : ""}" data-view="${escapeHtml(item.url)}">
          <span class="thumb" data-thumb="${escapeHtml(item.url)}"></span>
          <span>${escapeHtml(viewLabel(item))}</span>
        </button>`).join("") || "<p class='muted'>No views yet.</p>";
      paintList(el("cards"), items);
    }

    function tone(ok, warn) {
      if (ok) return "good";
      if (warn) return "warn";
      return "bad";
    }

    function severityClass(value) {
      const text = String(value || "").toLowerCase();
      if (text === "error") return "error";
      if (text === "warning") return "warning";
      if (text === "clean") return "clean";
      return "info";
    }

    function boardSeverity(board) {
      if (!board) return "info";
      if ((board.drc_violations || 0) > 0 || (board.unconnected || 0) > 0 || (board.erc_errors || 0) > 0) return "error";
      if ((board.erc_warnings || 0) > 0) return "warning";
      if (board.drc_violations === 0 && board.erc_errors === 0) return "clean";
      return "info";
    }

    function openNotes(boardName) {
      return state.notes.filter(note => note.board === boardName && note.status !== "done").length;
    }

    function renderDashboard() {
      el("projects").innerHTML = state.boards.map(board => {
        const severity = boardSeverity(board);
        const notes = openNotes(board.name);
        return `<button type="button" class="project ${severity} ${board.name === state.boardName ? "active" : ""}" data-board="${escapeHtml(board.name)}">
          <h2>${escapeHtml(board.name)}</h2>
          <div class="meta">
            <span class="chip sev-${severity}">${severity}</span>
            <span class="chip ${(board.drc_violations === 0 && board.unconnected === 0) ? "sev-clean" : "sev-error"}">DRC ${board.drc_violations ?? "—"}</span>
            <span class="chip ${board.erc_errors ? "sev-error" : board.erc_warnings ? "sev-warning" : "sev-clean"}">ERC ${board.erc_errors ?? "—"} / ${board.erc_warnings ?? "—"}</span>
            <span class="chip ${notes ? "sev-warning" : "sev-clean"}">${notes} open notes</span>
          </div>
          <div class="muted">Checked ${escapeHtml(board.checked_at || "never")}</div>
        </button>`;
      }).join("") || "<p class='muted'>No boards yet. Copy boards/template to boards/&lt;name&gt; and generate it.</p>";
    }

    function noteMarkup(note) {
      return `<article class="note ${severityClass(note.severity)} ${note.status === "done" ? "done" : ""}">
        <div class="kind">${escapeHtml(note.severity)} · ${escapeHtml(note.status)} · ${escapeHtml(note.at)}</div>
        <div>${escapeHtml(note.text)}</div>
        <button type="button" data-note="${escapeHtml(note.id)}" data-status="${note.status === "done" ? "open" : "done"}">${note.status === "done" ? "Reopen" : "Done"}</button>
      </article>`;
    }

    function renderNotes() {
      const notes = state.notes.filter(note => {
        if (state.boardName && note.board !== state.boardName) return false;
        if (state.noteFilter === "open") return note.status !== "done";
        if (state.noteFilter === "done") return note.status === "done";
        return true;
      });
      const empty = state.noteFilter === "all" ? "No notes for this board yet." : "No " + state.noteFilter + " notes for this board.";
      const html = notes.map(noteMarkup).join("") || "<p class='muted'>" + empty + "</p>";
      el("chat-notes").innerHTML = html;
      el("side-chat").classList.toggle("notes-empty", notes.length === 0);
      const open = openNotes(state.boardName);
      const badge = el("notes-badge");
      badge.textContent = open ? String(open) : "";
      badge.hidden = !open;
      renderPanel();
    }

    function boardProblems(board) {
      if (!board) return [];
      return [
        ...(board.drc_findings || []).map(item => ({ ...item, source: "DRC" })),
        ...(board.erc_findings || []).map(item => ({ ...item, source: "ERC" })),
      ];
    }

    function viewForProblem(board, item) {
      const views = allViews(board);
      if (item.source === "DRC") {
        return views.find(view => view.title === "PCB front") || views.find(view => view.group === "Board") || null;
      }
      const sheet = String(item.sheet || "/");
      const schematics = views.filter(view => view.group === "Schematic");
      if (sheet === "/" || sheet === "") {
        return schematics.find(view => !view.title.includes("·")) || schematics[0] || null;
      }
      const leaf = sheet.split("/").filter(Boolean).pop().toLowerCase();
      return schematics.find(view => view.title.toLowerCase().includes(leaf)) || schematics[0] || null;
    }

    function renderPanel() {
      const board = currentBoard();
      state.problems = boardProblems(board);
      const errors = state.problems.filter(item => severityClass(item.severity) === "error").length;
      const warnings = state.problems.filter(item => severityClass(item.severity) === "warning").length;
      el("problem-count").textContent = String(state.problems.length);
      el("problem-count").className = errors ? "sev-error" : warnings ? "sev-warning" : "sev-clean";
      el("panel-summary").textContent = board
        ? board.name + " · " + errors + " errors · " + warnings + " warnings"
        : "No board selected";
      el("panel").classList.toggle("open", state.panelOpen);
      el("panel-toggle").textContent = state.panelOpen ? "Hide" : "Show";
      document.querySelectorAll("[data-panel]").forEach(button => {
        button.classList.toggle("active", button.dataset.panel === state.panelTab);
      });
      el("panel-problems").hidden = state.panelTab !== "problems";
      el("panel-output").hidden = state.panelTab !== "output";
      el("panel-problems").innerHTML = state.problems.map((item, index) => `
        <button type="button" class="problem ${severityClass(item.severity)}" data-problem="${index}">
          <span class="sev-${severityClass(item.severity)}">${escapeHtml(item.severity)}</span>
          <span>${escapeHtml(item.source)}</span>
          <span>${escapeHtml(item.text)}</span>
        </button>`).join("") || "<p class='muted' style='padding:10px'>No problems for this board.</p>";
      el("panel-output").innerHTML = (state.events || []).map(event => `
        <div class="log-line">
          <span class="muted">${escapeHtml(event.at)}</span>
          <span>${escapeHtml(event.message)}</span>
        </div>`).join("") || "<p class='muted' style='padding:10px'>No output yet.</p>";
      const badge = el("checks-badge");
      const count = errors || warnings;
      badge.textContent = count ? String(state.problems.length) : "";
      badge.hidden = !count;
      badge.classList.toggle("error", errors > 0);
    }

    function openPanel(tab) {
      state.panelTab = tab;
      state.panelOpen = true;
      localStorage.setItem("pcb-panel", "open");
      localStorage.setItem("pcb-panel-tab", tab);
      renderPanel();
    }

    async function loadNotes() {
      const query = state.boardName ? "?board=" + encodeURIComponent(state.boardName) : "";
      const response = await fetch("/api/feedback" + query, { cache: "no-store" });
      const data = await response.json();
      state.notes = data.notes || [];
      renderNotes();
      renderDashboard();
    }

    function renderInspector(board) {
      el("pcb-time").textContent = board.pcb_mtime || "missing";
      el("checked").textContent = board.checked_at || "never";
      el("source").textContent = board.pcb ? board.pcb.split("/").slice(-3).join("/") : "—";
      el("drc-count").textContent = board.drc_violations ?? "—";
      el("unconnected").textContent = board.unconnected ?? "—";
      el("erc-errors").textContent = board.erc_errors ?? "—";
      el("erc-warnings").textContent = board.erc_warnings ?? "—";
      el("drc-count").className = (board.drc_violations || 0) > 0 ? "sev-error" : "sev-clean";
      el("unconnected").className = (board.unconnected || 0) > 0 ? "sev-error" : "sev-clean";
      el("erc-errors").className = (board.erc_errors || 0) > 0 ? "sev-error" : "sev-clean";
      el("erc-warnings").className = (board.erc_warnings || 0) > 0 ? "sev-warning" : "sev-clean";
      renderPanel();
    }

    function setActivity(name) {
      if (state.sidebarOpen && state.activity === name) {
        state.sidebarOpen = false;
      } else {
        state.activity = name;
        state.sidebarOpen = true;
      }
      localStorage.setItem("pcb-activity", state.activity);
      localStorage.setItem("pcb-sidebar", state.sidebarOpen ? "open" : "closed");
      renderChrome();
      if (state.editor === "viewer" && state.fitted) fitView();
    }

    function renderChrome() {
      const board = currentBoard();
      document.body.classList.toggle("sidebar-collapsed", !state.sidebarOpen);
      document.body.classList.toggle("chat-open", state.sidebarOpen && state.activity === "chat");
      document.body.classList.toggle("overview-mode", state.editor === "overview");
      document.querySelectorAll("[data-activity]").forEach(button => {
        const active = state.sidebarOpen && button.dataset.activity === state.activity;
        button.classList.toggle("active", active);
        button.setAttribute("aria-pressed", active ? "true" : "false");
      });
      document.querySelectorAll(".side").forEach(section => {
        section.classList.toggle("active", section.dataset.side === state.activity);
      });
      el("side-title").textContent = sideTitles[state.activity] || "Views";
      el("overview-toggle").hidden = state.activity !== "views";
      el("overview-toggle").classList.toggle("active", state.editor === "overview");
      el("overview-toggle").textContent = state.editor === "overview" ? "Viewer" : "Overview";
      renderDashboard();
      renderNotes();
      renderChat();
      renderPanel();
      if (!board) {
        showView(null);
        return;
      }
      renderFilters();
      renderNavigator(board);
      renderOverview(board);
      if (state.editor === "viewer") {
        const item = currentView(board);
        if (item) showView(item, state.pendingFit);
        else showView(null);
        if (state.fitted) requestAnimationFrame(fitView);
      }
    }

    function renderStatus(data) {
      state.boards = data.boards || [];
      state.events = data.events || [];
      if (!state.boardName) {
        state.boardName = state.boards[0] ? state.boards[0].name : "";
      }
      const boardNames = state.boards.map(board => board.name);
      if (state.boardName && !boardNames.includes(state.boardName)) boardNames.unshift(state.boardName);
      el("board").innerHTML = boardNames.map(name =>
        `<option value="${escapeHtml(name)}" ${name === state.boardName ? "selected" : ""}>${escapeHtml(name)}</option>`
      ).join("") || "<option>none</option>";

      const age = data.checked_at ? Math.max(0, (Date.now() - Date.parse(data.checked_at)) / 1000) : null;
      el("heartbeat").textContent = data.checked_at
        ? "Checked " + data.checked_at + (age === null ? "" : " · " + age.toFixed(0) + "s ago")
        : "No check yet";
      const live = age !== null && age < 8;
      el("alive").textContent = live ? "Live" : "Stale";
      el("alive").className = "chip " + (live ? "good" : "bad");

      const board = currentBoard();
      if (!board) {
        el("drc").textContent = "DRC";
        el("erc").textContent = "ERC";
        renderDashboard();
        renderPanel();
        renderChrome();
        return;
      }
      const drcMissing = board.drc_violations == null || board.unconnected == null;
      const drcOk = !drcMissing && board.drc_violations === 0 && board.unconnected === 0;
      el("drc").textContent = drcMissing ? "DRC not run" : drcOk ? "DRC clean" : "DRC " + board.drc_violations + " · open " + board.unconnected;
      el("drc").className = "chip " + (drcMissing ? "sev-info" : tone(drcOk, false));
      const ercMissing = board.erc_errors == null && board.erc_warnings == null;
      const ercOk = !ercMissing && board.erc_errors === 0 && board.erc_warnings === 0;
      el("erc").textContent = ercMissing ? "ERC not run" : board.erc_errors ? "ERC " + board.erc_errors + " errors" : "ERC " + board.erc_warnings + " warnings";
      el("erc").className = "chip " + (ercMissing ? "sev-info" : tone(ercOk, board.erc_errors === 0));
      el("drc").classList.add("sev-" + (drcMissing ? "info" : drcOk ? "clean" : "error"));
      el("erc").classList.add("sev-" + (ercMissing ? "info" : board.erc_errors ? "error" : board.erc_warnings ? "warning" : "clean"));
      renderInspector(board);
      renderDashboard();

      const revision = JSON.stringify({
        board: board.name,
        group: state.group,
        selected: state.selected,
        activity: state.activity,
        sidebar: state.sidebarOpen,
        editor: state.editor,
        views: board.views,
      });
      if (revision !== state.navRevision) {
        state.navRevision = revision;
        const item = currentView(board);
        state.pendingFit = !item || item.url !== state.selected || !state.loadedSrc;
        renderChrome();
      }
    }

    function chatStatusText() {
      if (state.chatNotice && !(state.chatSending || state.chat.busy)) return state.chatNotice;
      if (state.chatSending || state.chat.busy) {
        if (state.chat.phase === "thinking") return "Cursor agent is thinking…";
        if (state.chat.phase === "replying") return "Cursor agent is replying…";
        return "Cursor agent is working…";
      }
      if (state.chat.error) return state.chat.error.length > 90 ? "Cursor agent failed." : state.chat.error;
      if (state.chat.backend === "api") {
        if (state.chat.session_id) return "Cursor API chat is ready for this project.";
        return "Cursor API chat is ready.";
      }
      if (state.chat.backend === "local") {
        if (state.chat.session_id) return "Local Cursor agent is ready for this project.";
        return "Local Cursor agent is ready.";
      }
      return "Install the Cursor agent, or add a Cursor API key.";
    }

    function inlineChat(text) {
      return text
        .replace(/`([^`]+)`/g, "<code>$1</code>")
        .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    }

    function formatChatText(text) {
      const escaped = escapeHtml(text || "");
      const blocks = [];
      const source = escaped.replace(/```([\s\S]*?)```/g, (_, code) => {
        const token = "@@CODE" + blocks.length + "@@";
        blocks.push("<pre class='chat-code'><code>" + code.replace(/^\n/, "") + "</code></pre>");
        return token;
      });
      const html = source.split(/\n{2,}/).map(part => {
        const lines = part.split("\n");
        const list = lines.length > 0 && lines.every(line => !line.trim() || /^\s*[-*]\s+/.test(line));
        if (list) {
          return "<ul>" + lines.filter(line => line.trim()).map(line => "<li>" + inlineChat(line.replace(/^\s*[-*]\s+/, "")) + "</li>").join("") + "</ul>";
        }
        return "<p>" + lines.map(inlineChat).join("<br>") + "</p>";
      }).join("");
      return blocks.reduce((out, block, index) => out.replace("@@CODE" + index + "@@", block), html);
    }

    function chatClock(value) {
      const date = new Date(value);
      if (Number.isNaN(date.getTime())) return "";
      return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
    }

    function isChatError(message) {
      if (!message || message.role === "user" || message.partial) return false;
      const text = String(message.text || "");
      return /^(Cursor agent failed|Cursor agent stopped|Cursor agent returned|Cursor agent timed)/i.test(text)
        || /timed out after \d+ seconds/i.test(text);
    }

    function errorTitle(text) {
      if (/timed out/i.test(text)) return "Timed out";
      if (/stopped before/i.test(text)) return "Stopped";
      return "Cursor agent failed";
    }

    function chatError(message, index) {
      const id = state.boardName + ":" + index + ":" + (message.at || "");
      const text = String(message.text || "");
      const open = state.openErrors[id] === false ? "" : " open";
      return `<details class="chat-error" data-error="${escapeHtml(id)}"${open}>
        <summary>Error · ${escapeHtml(errorTitle(text))}</summary>
        <div class="chat-error-body">${escapeHtml(text)}</div>
      </details>`;
    }

    function chatTurn(message, index) {
      const user = message.role === "user";
      const text = message.text || (message.partial ? "…" : "");
      const when = escapeHtml(message.at || "");
      const clock = escapeHtml(chatClock(message.at));
      if (user) {
        return `<article class="chat-turn user">
          <div class="chat-bubble">${formatChatText(text)}</div>
          <time datetime="${when}" title="${when}">${clock}</time>
        </article>`;
      }
      const body = isChatError(message) ? chatError(message, index) : `<div class="chat-bubble">${formatChatText(text)}</div>`;
      return `<article class="chat-turn agent">
        ${body}
        <time datetime="${when}" title="${when}">${clock}</time>
      </article>`;
    }

    function renderChat() {
      const log = el("chat-log");
      const stick = !log.dataset.ready || log.scrollHeight - log.scrollTop - log.clientHeight < 48;
      const messages = state.chat.messages || [];
      const lastMessage = messages[messages.length - 1];
      const waiting = (state.chat.busy || state.chatSending) && (!lastMessage || lastMessage.role === "user" || !lastMessage.partial);
      const turns = messages.map(chatTurn).join("");
      const looseError = state.chat.error && !messages.some(message => String(message.text || "") === state.chat.error)
        ? chatError({ text: state.chat.error, at: "status" }, "status")
        : "";
      const thinking = waiting ? `<article class="chat-turn agent">
        <div class="chat-wait" aria-label="Cursor is working"><span class="chat-spin" aria-hidden="true"></span> Cursor is working…</div>
      </article>` : "";
      log.innerHTML = turns || thinking || looseError
        ? turns + looseError + thinking
        : "<p class='chat-empty'>Ask about this project. Type / for commands.</p>";
      log.dataset.ready = "1";
      if (stick) log.scrollTop = log.scrollHeight;
      el("chat-title").textContent = state.boardName || "Chat";
      el("chat-backend").textContent = state.chat.backend === "api"
        ? "Cursor API · type / for commands"
        : state.chat.backend === "local"
          ? "Local Cursor agent · type / for commands"
          : "Chat needs the local Cursor agent or an API key";
      el("chat-send").disabled = false;
      if (!el("chat-slash") || el("chat-slash").hidden) el("chat-status").textContent = chatStatusText();
    }

    async function loadChat() {
      if (state.chatSending) return;
      const board = state.boardName;
      const query = board ? "?board=" + encodeURIComponent(board) : "";
      const response = await fetch("/api/chat" + query, { cache: "no-store" });
      if (!response.ok) return;
      const chat = await response.json();
      if (board !== state.boardName) return;
      const finished = state.chatBusySeen && !chat.busy;
      state.chat = chat;
      if (state.chatSendError && !chat.busy) state.chat.error = state.chatSendError;
      state.chatBusySeen = !!chat.busy;
      renderChat();
      if (chat.busy) watchChat();
      if (finished) await refreshBoardsAfterChat();
    }

    function watchChat() {
      if (state.chatPoll) return;
      state.chatPoll = window.setInterval(async () => {
        if (!state.chat.busy && !state.chatSending) {
          window.clearInterval(state.chatPoll);
          state.chatPoll = 0;
          return;
        }
        await loadChat();
      }, 400);
    }

    async function refreshBoardsAfterChat() {
      const before = new Set(state.boards.map(board => board.name));
      const response = await fetch("/api/status", { cache: "no-store" });
      renderStatus(await response.json());
      const added = state.boards.filter(board => !before.has(board.name));
      if (added.length === 1) openBoard(added[0].name);
    }

    async function refresh() {
      const response = await fetch("/api/status", { cache: "no-store" });
      renderStatus(await response.json());
      await loadNotes();
      await loadChat();
    }

    function openBoard(name) {
      state.boardName = name;
      localStorage.setItem("pcb-board", state.boardName);
      state.chatBusySeen = false;
      state.chat = { busy: false, error: "", phase: "", session_id: "", messages: [] };
      state.activity = "views";
      state.sidebarOpen = true;
      localStorage.setItem("pcb-activity", state.activity);
      localStorage.setItem("pcb-sidebar", "open");
      showViewer();
      state.pendingFit = true;
      state.navRevision = "";
      state.selected = "";
      refresh();
    }

    const noteCommands = [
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
    const severities = new Set(["error", "warning", "info", "note"]);
    if (!severities.has(state.noteSeverity)) state.noteSeverity = "warning";
    if (!["all", "open", "done"].includes(state.noteFilter)) state.noteFilter = "all";

    function composerIds(kind) {
      return { text: "chat-text", menu: "chat-slash", chip: "chat-severity", status: "chat-status" };
    }

    function setNoteSeverity(severity) {
      if (!severities.has(severity)) return;
      state.noteSeverity = severity;
      localStorage.setItem("pcb-note-severity", severity);
      const chip = el("chat-severity");
      chip.textContent = severity;
      chip.className = "sev-chip sev-" + severity;
    }

    function setNoteStatus(kind, message) {
      state.chatNotice = message || "";
      el(composerIds(kind).status).textContent = state.chatNotice;
    }

    function slashQuery(text) {
      const match = text.match(/^\/([a-z]*)$/i);
      return match ? match[1].toLowerCase() : null;
    }

    function matchingCommands(query) {
      return noteCommands.filter(command => command.name.startsWith(query));
    }

    function renderSlashMenu(kind) {
      const ids = composerIds(kind);
      const query = slashQuery(el(ids.text).value);
      const menu = el(ids.menu);
      if (query === null) {
        menu.hidden = true;
        menu.replaceChildren();
        document.body.classList.toggle("slash-open", ![...document.querySelectorAll(".slash-menu")].every(node => node.hidden));
        return;
      }
      const items = matchingCommands(query);
      if (!items.length) {
        menu.hidden = false;
        document.body.classList.add("slash-open");
        menu.innerHTML = "<p class='muted' style='margin:4px 8px'>No matching command</p>";
        return;
      }
      state.slashIndex = Math.max(0, Math.min(state.slashIndex, items.length - 1));
      menu.hidden = false;
      document.body.classList.add("slash-open");
      menu.innerHTML = "<p class='slash-title'>Commands</p>" + items.map((command, index) => `
        <button type="button" class="${index === state.slashIndex ? "active" : ""}" data-slash="${escapeHtml(command.name)}" data-composer="${kind}">
          <span class="cmd">/${escapeHtml(command.name)}</span>
          <span class="muted">${escapeHtml(command.hint)}</span>
        </button>`).join("");
    }

    function closeSlashMenus() {
      const menu = el("chat-slash");
      menu.hidden = true;
      menu.replaceChildren();
      document.body.classList.remove("slash-open");
    }

    function applySlashCommand(kind, name) {
      const ids = composerIds(kind);
      const field = el(ids.text);
      const parsed = parseDraft(field.value);
      const rest = parsed.command ? parsed.text : field.value.trim();
      if (severities.has(name)) {
        setNoteSeverity(name);
        field.value = rest && parsed.command ? rest : "";
        setNoteStatus(kind, rest && parsed.command ? "Ready to send as " + name + "." : "Severity set to " + name + ".");
      } else if (name === "clear") {
        field.value = "";
        setNoteStatus(kind, "Draft cleared.");
      } else if (name === "open" || name === "done" || name === "all") {
        state.noteFilter = name;
        localStorage.setItem("pcb-note-filter", name);
        field.value = "";
        setNoteStatus(kind, name === "all" ? "Showing all notes." : "Showing " + name + " notes.");
        renderNotes();
      } else if (name === "help") {
        field.value = "";
        setNoteStatus(kind, noteCommands.map(command => "/" + command.name).join("  "));
      } else if (name === "send") {
        field.value = rest;
        closeSlashMenus();
        return sendNote(kind);
      } else if (name === "project") {
        field.value = rest ? "/project " + rest : "/project ";
        setNoteStatus(kind, "Add a project name, then send.");
      } else {
        setNoteStatus(kind, "Unknown command. Type /help.");
        return;
      }
      closeSlashMenus();
      field.focus();
    }

    function parseDraft(text) {
      const match = String(text || "").trim().match(/^\/([a-z]+)(?:\s+([\s\S]*))?$/i);
      if (!match) return { command: null, text: String(text || "").trim() };
      return { command: match[1].toLowerCase(), text: (match[2] || "").trim() };
    }

    async function createProjectFromChat(name) {
      const response = await fetch("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      if (!response.ok) {
        setNoteStatus("chat", await readError(response));
        return;
      }
      el("chat-text").value = "";
      openBoard(name);
      setActivity("chat");
      setNoteStatus("chat", "Created " + name + ". This project has its own Cursor session.");
      closeSlashMenus();
    }

    async function sendNote(kind) {
      const ids = composerIds(kind);
      const field = el(ids.text);
      const parsed = parseDraft(field.value);
      if (parsed.command === "project") {
        if (!parsed.text) {
          setNoteStatus(kind, "Use /project name.");
          return;
        }
        await createProjectFromChat(parsed.text);
        return;
      }
      if (parsed.command) {
        if (severities.has(parsed.command) && parsed.text) {
          setNoteSeverity(parsed.command);
        } else {
          applySlashCommand(kind, parsed.command);
          return;
        }
      }
      const text = parsed.command ? parsed.text : field.value.trim();
      if (!text || !state.boardName) {
        setNoteStatus(kind, "Write a note before sending.");
        return;
      }
      const response = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          board: state.boardName,
          severity: state.noteSeverity,
          text,
        }),
      });
      if (!response.ok) {
        setNoteStatus(kind, "The note was not saved.");
        return;
      }
      field.value = "";
      setNoteStatus(kind, "Sent as " + state.noteSeverity + ".");
      closeSlashMenus();
      await loadNotes();
    }

    function bindComposer(kind) {
      const ids = composerIds(kind);
      const field = el(ids.text);
      el("chat-slash-open").addEventListener("click", () => {
        field.value = "/";
        field.focus();
        state.slashIndex = 0;
        renderSlashMenu(kind);
      });
      field.addEventListener("input", () => {
        field.style.height = "32px";
        field.style.height = Math.min(112, Math.max(32, field.scrollHeight)) + "px";
        state.slashIndex = 0;
        renderSlashMenu(kind);
      });
      field.addEventListener("keydown", event => {
        const menu = el(ids.menu);
        const open = !menu.hidden;
        const items = matchingCommands(slashQuery(field.value) || "");
        if (open && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
          event.preventDefault();
          const delta = event.key === "ArrowDown" ? 1 : -1;
          state.slashIndex = (state.slashIndex + delta + items.length) % Math.max(items.length, 1);
          renderSlashMenu(kind);
        } else if (open && (event.key === "Enter" || event.key === "Tab") && items.length) {
          event.preventDefault();
          applySlashCommand(kind, items[state.slashIndex].name);
        } else if (open && event.key === "Escape") {
          event.preventDefault();
          closeSlashMenus();
        } else if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          el("chat-form").requestSubmit();
        }
      });
    }

    function stackedSidebar() {
      return window.matchMedia("(max-width: 720px)").matches;
    }

    function clampSidebarWidth(width) {
      const max = Math.max(180, Math.min(560, window.innerWidth - 48 - 280));
      return Math.round(Math.min(max, Math.max(180, width)));
    }

    function clampSidebarStack(height) {
      const max = Math.max(160, Math.round(window.innerHeight * 0.62));
      return Math.round(Math.min(max, Math.max(140, height)));
    }

    function applySidebarSize() {
      state.sidebarWidth = clampSidebarWidth(state.sidebarWidth);
      if (!state.sidebarStack) state.sidebarStack = Math.round(window.innerHeight * 0.36);
      state.sidebarStack = clampSidebarStack(state.sidebarStack);
      document.documentElement.style.setProperty("--sidebar", state.sidebarWidth + "px");
      document.documentElement.style.setProperty("--sidebar-stack", state.sidebarStack + "px");
      const handle = el("sidebar-resizer");
      const stacked = stackedSidebar();
      handle.setAttribute("aria-orientation", stacked ? "horizontal" : "vertical");
      handle.setAttribute("aria-valuemin", stacked ? "140" : "180");
      handle.setAttribute("aria-valuemax", stacked ? String(clampSidebarStack(window.innerHeight)) : "560");
      handle.setAttribute("aria-valuenow", String(stacked ? state.sidebarStack : state.sidebarWidth));
    }

    function startSidebarResize(event) {
      if (event.button !== 0 || !state.sidebarOpen) return;
      event.preventDefault();
      const stacked = stackedSidebar();
      const start = stacked ? event.clientY : event.clientX;
      const origin = stacked ? state.sidebarStack : state.sidebarWidth;
      const handle = el("sidebar-resizer");
      handle.setPointerCapture(event.pointerId);
      document.body.classList.add("sidebar-resizing");
      const move = moveEvent => {
        const delta = (stacked ? moveEvent.clientY : moveEvent.clientX) - start;
        if (stacked) state.sidebarStack = clampSidebarStack(origin + delta);
        else state.sidebarWidth = clampSidebarWidth(origin + delta);
        applySidebarSize();
      };
      const stop = () => {
        handle.removeEventListener("pointermove", move);
        handle.removeEventListener("pointerup", stop);
        handle.removeEventListener("pointercancel", stop);
        document.body.classList.remove("sidebar-resizing");
        localStorage.setItem("pcb-sidebar-width", String(state.sidebarWidth));
        localStorage.setItem("pcb-sidebar-stack", String(state.sidebarStack));
        if (state.editor === "viewer" && state.fitted) fitView();
      };
      handle.addEventListener("pointermove", move);
      handle.addEventListener("pointerup", stop);
      handle.addEventListener("pointercancel", stop);
    }

    el("board").addEventListener("change", event => {
      openBoard(event.target.value);
    });
    document.querySelectorAll("[data-activity]").forEach(button => {
      button.addEventListener("click", () => setActivity(button.dataset.activity));
    });
    el("overview-toggle").addEventListener("click", () => {
      state.editor = state.editor === "overview" ? "viewer" : "overview";
      localStorage.setItem("pcb-editor", state.editor);
      state.pendingFit = state.editor === "viewer";
      renderChrome();
      if (state.editor === "viewer") fitView();
    });
    el("open-problems").addEventListener("click", () => openPanel("problems"));
    el("prev").addEventListener("click", () => step(-1));
    el("next").addEventListener("click", () => step(1));
    el("zoom-in").addEventListener("click", () => zoomBy(1.25));
    el("zoom-out").addEventListener("click", () => zoomBy(1 / 1.25));
    el("fit").addEventListener("click", fitView);

    document.body.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button) return;
      if (button.dataset.group) {
        state.group = button.dataset.group;
        localStorage.setItem("pcb-group", state.group);
        state.pendingFit = true;
        state.navRevision = "";
        renderChrome();
      } else if (button.dataset.board) {
        openBoard(button.dataset.board);
      } else if (button.dataset.panel) {
        if (state.panelOpen && state.panelTab === button.dataset.panel) {
          state.panelOpen = false;
          localStorage.setItem("pcb-panel", "closed");
          renderPanel();
        } else {
          openPanel(button.dataset.panel);
        }
      } else if (button.dataset.problem) {
        const board = currentBoard();
        const item = state.problems[Number(button.dataset.problem)];
        const view = board && item ? viewForProblem(board, item) : null;
        if (view) selectView(view.url, true);
      } else if (button.dataset.note) {
        fetch("/api/feedback/status", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id: button.dataset.note, status: button.dataset.status }),
        }).then(() => loadNotes());
      } else if (button.dataset.view) {
        selectView(button.dataset.view, true);
      }
    });

    el("panel-toggle").addEventListener("click", () => {
      state.panelOpen = !state.panelOpen;
      localStorage.setItem("pcb-panel", state.panelOpen ? "open" : "closed");
      renderPanel();
      if (state.editor === "viewer" && state.fitted) fitView();
    });
    el("project-form").addEventListener("submit", async event => {
      event.preventDefault();
      const name = el("project-name").value.trim();
      const response = await fetch("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      if (!response.ok) {
        el("project-status").textContent = await readError(response);
        return;
      }
      el("project-name").value = "";
      el("project-status").textContent = "Created " + name + ".";
      openBoard(name);
    });
    el("chat-form").addEventListener("submit", async event => {
      event.preventDefault();
      const parsed = parseDraft(el("chat-text").value);
      if (parsed.command) {
        await sendNote("chat");
        return;
      }
      const message = el("chat-text").value.trim();
      if (!message) {
        setNoteStatus("chat", "Write a message first.");
        return;
      }
      if (state.chat.busy || state.chatSending) {
        setNoteStatus("chat", "Cursor agent is still working on this project.");
        return;
      }
      const board = state.boardName;
      state.chatNotice = "";
      state.chatSendError = "";
      state.chatSending = true;
      state.chat = {
        ...state.chat,
        busy: true,
        error: "",
        phase: "starting",
        messages: [...(state.chat.messages || []), { role: "user", text: message, at: new Date().toISOString() }],
      };
      el("chat-text").value = "";
      renderChat();
      try {
        const response = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message, board, model: el("chat-model").value || "" }),
        });
        state.chatSending = false;
        if (!response.ok) {
          state.chat.busy = false;
          state.chatSendError = await readError(response);
          state.chat.error = state.chatSendError;
          state.chat.messages = (state.chat.messages || []).slice(0, -1);
          el("chat-text").value = message;
          setNoteStatus("chat", state.chat.error);
          renderChat();
          return;
        }
        if (board === state.boardName) {
          state.chat = await response.json();
          state.chatBusySeen = !!state.chat.busy;
          renderChat();
          if (state.chat.busy) watchChat();
        }
      } catch (error) {
        state.chatSending = false;
        state.chat.busy = false;
        state.chatSendError = "The message was not sent.";
        state.chat.error = state.chatSendError;
        state.chat.messages = (state.chat.messages || []).slice(0, -1);
        el("chat-text").value = message;
        setNoteStatus("chat", state.chatSendError);
        renderChat();
      }
    });
    bindComposer("chat");
    async function loadModels() {
      try {
        const response = await fetch("/api/models", { cache: "no-store" });
        if (!response.ok) return;
        const payload = await response.json();
        const models = payload.models || [];
        const select = el("chat-model");
        select.innerHTML = "<option value=''>Default model</option>" + models.map(model =>
          "<option value='" + escapeHtml(model.id) + "'>" + escapeHtml(model.name || model.id) + "</option>"
        ).join("");
        el("model-wrap").hidden = models.length === 0;
      } catch (error) {
        el("model-wrap").hidden = true;
      }
    }
    loadModels();
    el("chat-log").addEventListener("toggle", event => {
      const details = event.target.closest ? event.target.closest("details.chat-error") : null;
      if (!details || !details.dataset.error) return;
      state.openErrors[details.dataset.error] = details.open;
    }, true);
    setNoteSeverity(state.noteSeverity);
    document.body.addEventListener("click", event => {
      const command = event.target.closest("[data-slash]");
      if (!command) return;
      event.preventDefault();
      applySlashCommand(command.dataset.composer, command.dataset.slash);
    });
    el("sidebar-resizer").addEventListener("pointerdown", startSidebarResize);
    el("sidebar-resizer").addEventListener("dblclick", () => {
      state.sidebarWidth = 280;
      state.sidebarStack = Math.round(window.innerHeight * 0.36);
      applySidebarSize();
      localStorage.setItem("pcb-sidebar-width", String(state.sidebarWidth));
      localStorage.setItem("pcb-sidebar-stack", String(state.sidebarStack));
      if (state.editor === "viewer" && state.fitted) fitView();
    });
    el("sidebar-resizer").addEventListener("keydown", event => {
      const stacked = stackedSidebar();
      const step = event.shiftKey ? 32 : 16;
      if (!stacked && (event.key === "ArrowLeft" || event.key === "ArrowRight")) {
        event.preventDefault();
        state.sidebarWidth = clampSidebarWidth(state.sidebarWidth + (event.key === "ArrowRight" ? step : -step));
      } else if (stacked && (event.key === "ArrowUp" || event.key === "ArrowDown")) {
        event.preventDefault();
        state.sidebarStack = clampSidebarStack(state.sidebarStack + (event.key === "ArrowDown" ? step : -step));
      } else {
        return;
      }
      applySidebarSize();
      localStorage.setItem("pcb-sidebar-width", String(state.sidebarWidth));
      localStorage.setItem("pcb-sidebar-stack", String(state.sidebarStack));
      if (state.editor === "viewer" && state.fitted) fitView();
    });
    window.addEventListener("resize", () => {
      applySidebarSize();
      if (state.editor === "viewer" && state.fitted) fitView();
    });
    applySidebarSize();

    viewport.addEventListener("wheel", event => {
      event.preventDefault();
      zoomAt(Math.exp(-event.deltaY * 0.0015), event.clientX, event.clientY);
    }, { passive: false });

    const pointers = new Map();
    let pinch = null;
    function pointerSpan() {
      const points = [...pointers.values()];
      if (points.length < 2) return 0;
      return Math.hypot(points[0].x - points[1].x, points[0].y - points[1].y);
    }
    viewport.addEventListener("pointerdown", event => {
      if (!state.loadedSrc) return;
      if (event.pointerType === "mouse" && event.button !== 0) return;
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      viewport.setPointerCapture(event.pointerId);
      if (pointers.size >= 2) {
        state.pan = null;
        pinch = { span: pointerSpan() };
        return;
      }
      state.pan = { x: event.clientX, y: event.clientY, ox: state.x, oy: state.y };
      viewport.classList.add("panning");
    });
    viewport.addEventListener("pointermove", event => {
      if (!pointers.has(event.pointerId)) return;
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
      if (pinch && pointers.size >= 2) {
        const span = pointerSpan();
        if (pinch.span > 0 && span > 0) {
          const points = [...pointers.values()];
          zoomAt(span / pinch.span, (points[0].x + points[1].x) / 2, (points[0].y + points[1].y) / 2);
        }
        pinch.span = span;
        return;
      }
      if (!state.pan) return;
      state.x = state.pan.ox + (event.clientX - state.pan.x);
      state.y = state.pan.oy + (event.clientY - state.pan.y);
      state.fitted = false;
      applyTransform();
    });
    function endPan(event) {
      if (event && event.pointerId != null) pointers.delete(event.pointerId);
      if (pointers.size < 2) pinch = null;
      if (pointers.size === 0) {
        state.pan = null;
        viewport.classList.remove("panning");
      }
    }
    viewport.addEventListener("pointerup", endPan);
    viewport.addEventListener("pointercancel", endPan);
    viewport.addEventListener("dblclick", fitView);

    window.addEventListener("keydown", event => {
      if (event.target.closest("input, select, textarea")) return;
      if (event.key === "ArrowLeft") { event.preventDefault(); step(-1); }
      else if (event.key === "ArrowRight") { event.preventDefault(); step(1); }
      else if (event.key === "+" || event.key === "=") { event.preventDefault(); zoomBy(1.25); }
      else if (event.key === "-" || event.key === "_") { event.preventDefault(); zoomBy(1 / 1.25); }
      else if (event.key === "0" || event.key === "f" || event.key === "F") { event.preventDefault(); fitView(); }
    });

    new ResizeObserver(() => {
      if (state.fitted) fitView();
    }).observe(viewport);

    function startLiveUpdates() {
      if (!window.EventSource) {
        setInterval(refresh, 1000);
        return;
      }
      const source = new EventSource("/api/stream");
      source.addEventListener("status", event => {
        try {
          renderStatus(JSON.parse(event.data));
        } catch (error) {
          return;
        }
        loadNotes();
        loadChat();
      });
      source.onerror = () => {
        if (source.readyState === EventSource.CLOSED) {
          setInterval(refresh, 1000);
        }
      };
    }

    applyTransform();
    refresh();
    startLiveUpdates();
