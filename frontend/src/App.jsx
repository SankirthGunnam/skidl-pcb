import { useEffect, useMemo, useRef, useState } from "react";
import BoardViewer from "./BoardViewer.jsx";
import ChatText from "./ChatText.jsx";
import Thumb from "./Thumb.jsx";
import {
  GROUPS,
  NOTE_COMMANDS,
  SEVERITIES,
  SIDE_TITLES,
  allViews,
  boardProblems,
  boardSeverity,
  chatClock,
  currentView,
  errorTitle,
  isChatError,
  isPhone,
  parseDraft,
  readError,
  severityClass,
  slashQuery,
  stored,
  viewForProblem,
  viewLabel,
  visibleViews,
} from "./lib.js";

const ICONS = {
  projects: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <rect x="4" y="4" width="7" height="7" rx="1" />
      <rect x="13" y="4" width="7" height="7" rx="1" />
      <rect x="4" y="13" width="7" height="7" rx="1" />
      <rect x="13" y="13" width="7" height="7" rx="1" />
    </svg>
  ),
  views: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <rect x="4" y="5" width="16" height="14" rx="2" />
      <path d="M4 9h16" />
    </svg>
  ),
  checks: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M9 12l2 2 4-5" />
      <circle cx="12" cy="12" r="8" />
    </svg>
  ),
  chat: (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M5 6h14v9H8l-3 3z" />
    </svg>
  ),
};

function usePhone() {
  const [phone, setPhone] = useState(() => isPhone());
  useEffect(() => {
    const media = window.matchMedia("(max-width: 899px)");
    const update = () => setPhone(media.matches);
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  return phone;
}

function initialSidebar() {
  if (typeof window !== "undefined" && isPhone()) return false;
  return localStorage.getItem("pcb-sidebar") !== "closed";
}

export default function App() {
  const phone = usePhone();
  const [boards, setBoards] = useState([]);
  const [events, setEvents] = useState([]);
  const [checkedAt, setCheckedAt] = useState("");
  const [boardName, setBoardName] = useState(() => stored("pcb-board", ""));
  const [selected, setSelected] = useState(() => stored("pcb-view", ""));
  const [group, setGroup] = useState(() => stored("pcb-group", "All"));
  const [activity, setActivity] = useState(() => {
    const saved = stored("pcb-activity", "views");
    return saved === "notes" ? "chat" : SIDE_TITLES[saved] ? saved : "views";
  });
  const [sidebarOpen, setSidebarOpen] = useState(initialSidebar);
  const [editor, setEditor] = useState(() => (stored("pcb-editor", "viewer") === "overview" ? "overview" : "viewer"));
  const [panelOpen, setPanelOpen] = useState(() => (isPhone() ? false : localStorage.getItem("pcb-panel") === "open"));
  const [panelTab, setPanelTab] = useState(() => (stored("pcb-panel-tab", "problems") === "output" ? "output" : "problems"));
  const [notes, setNotes] = useState([]);
  const [noteSeverity, setNoteSeverity] = useState(() => {
    const saved = stored("pcb-note-severity", "warning");
    return SEVERITIES.has(saved) ? saved : "warning";
  });
  const [noteFilter, setNoteFilter] = useState(() => {
    const saved = stored("pcb-note-filter", "all");
    return ["all", "open", "done"].includes(saved) ? saved : "all";
  });
  const [chat, setChat] = useState({ busy: false, error: "", phase: "", session_id: "", messages: [], backend: "" });
  const [draft, setDraft] = useState("");
  const [chatNotice, setChatNotice] = useState("");
  const [chatSending, setChatSending] = useState(false);
  const [models, setModels] = useState([]);
  const [model, setModel] = useState("");
  const [projectName, setProjectName] = useState("");
  const [projectStatus, setProjectStatus] = useState("");
  const [slashIndex, setSlashIndex] = useState(0);
  const [fitToken, setFitToken] = useState(0);
  const [sidebarWidth, setSidebarWidth] = useState(() => Number(localStorage.getItem("pcb-sidebar-width")) || 280);
  const chatBusySeen = useRef(false);
  const boardRef = useRef(boardName);
  const logRef = useRef(null);

  boardRef.current = boardName;

  const board = useMemo(() => {
    const found = boards.find((item) => item.name === boardName);
    if (found || boardName) return found || null;
    return boards[0] || null;
  }, [boards, boardName]);

  const problems = boardProblems(board);
  const errors = problems.filter((item) => severityClass(item.severity) === "error").length;
  const warnings = problems.filter((item) => severityClass(item.severity) === "warning").length;
  const views = visibleViews(board, group);
  const view = currentView(board, group, selected);
  const viewIndex = view ? views.findIndex((item) => item.url === view.url) : -1;
  const openNotes = notes.filter((note) => note.board === boardName && note.status !== "done").length;
  const query = slashQuery(draft);
  const commands = query === null ? [] : NOTE_COMMANDS.filter((command) => command.name.startsWith(query));

  useEffect(() => {
    document.body.classList.toggle("sidebar-collapsed", !sidebarOpen);
    document.body.classList.toggle("chat-open", sidebarOpen && activity === "chat");
    document.body.classList.toggle("overview-mode", editor === "overview");
    document.documentElement.style.setProperty("--sidebar", sidebarWidth + "px");
  }, [sidebarOpen, activity, editor, sidebarWidth]);

  useEffect(() => {
    if (!phone) return;
    setSidebarOpen(false);
    setPanelOpen(false);
    setFitToken((value) => value + 1);
  }, [phone]);

  async function loadStatus() {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    setBoards(data.boards || []);
    setEvents(data.events || []);
    setCheckedAt(data.checked_at || "");
    setBoardName((current) => current || (data.boards && data.boards[0] ? data.boards[0].name : ""));
  }

  async function loadNotes() {
    const name = boardRef.current;
    const response = await fetch("/api/feedback" + (name ? "?board=" + encodeURIComponent(name) : ""), { cache: "no-store" });
    if (!response.ok) return;
    const data = await response.json();
    setNotes(data.notes || []);
  }

  async function loadChat() {
    if (chatSending) return;
    const name = boardRef.current;
    const response = await fetch("/api/chat" + (name ? "?board=" + encodeURIComponent(name) : ""), { cache: "no-store" });
    if (!response.ok || name !== boardRef.current) return;
    const data = await response.json();
    const finished = chatBusySeen.current && !data.busy;
    chatBusySeen.current = !!data.busy;
    setChat(data);
    if (finished) {
      const before = new Set(boards.map((item) => item.name));
      const status = await fetch("/api/status", { cache: "no-store" });
      if (status.ok) {
        const payload = await status.json();
        setBoards(payload.boards || []);
        const added = (payload.boards || []).filter((item) => !before.has(item.name));
        if (added.length === 1) openBoard(added[0].name);
      }
    }
  }

  useEffect(() => {
    loadStatus();
    loadNotes();
    loadChat();
    fetch("/api/models", { cache: "no-store" })
      .then((response) => (response.ok ? response.json() : { models: [] }))
      .then((payload) => setModels(payload.models || []))
      .catch(() => setModels([]));

    let source;
    let poll;
    if (window.EventSource) {
      source = new EventSource("/api/stream");
      source.addEventListener("status", (event) => {
        try {
          const data = JSON.parse(event.data);
          setBoards(data.boards || []);
          setEvents(data.events || []);
          setCheckedAt(data.checked_at || "");
          setBoardName((current) => current || (data.boards && data.boards[0] ? data.boards[0].name : ""));
        } catch {
          return;
        }
        loadNotes();
        loadChat();
      });
      source.onerror = () => {
        if (source.readyState === EventSource.CLOSED && !poll) poll = window.setInterval(loadStatus, 1000);
      };
    } else {
      poll = window.setInterval(loadStatus, 1000);
    }
    return () => {
      if (source) source.close();
      if (poll) window.clearInterval(poll);
    };
  }, []);

  useEffect(() => {
    loadNotes();
    chatBusySeen.current = false;
    loadChat();
  }, [boardName]);

  useEffect(() => {
    if (!chat.busy && !chatSending) return undefined;
    const timer = window.setInterval(loadChat, 400);
    return () => window.clearInterval(timer);
  }, [chat.busy, chatSending]);

  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    const stick = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    if (stick) log.scrollTop = log.scrollHeight;
  }, [chat.messages, chat.busy, chatSending]);

  function remember(key, value) {
    localStorage.setItem(key, value);
  }

  function closeSheet() {
    setSidebarOpen(false);
    remember("pcb-sidebar", "closed");
    setFitToken((value) => value + 1);
  }

  function showBoard() {
    if (isPhone()) closeSheet();
    else setFitToken((value) => value + 1);
    setEditor("viewer");
    remember("pcb-editor", "viewer");
  }

  function chooseActivity(name) {
    if (sidebarOpen && activity === name) {
      setSidebarOpen(false);
      remember("pcb-sidebar", "closed");
      setFitToken((value) => value + 1);
      return;
    }
    setActivity(name);
    setSidebarOpen(true);
    remember("pcb-activity", name);
    remember("pcb-sidebar", "open");
  }

  function openBoard(name) {
    setBoardName(name);
    remember("pcb-board", name);
    setSelected("");
    remember("pcb-view", "");
    setActivity("views");
    remember("pcb-activity", "views");
    const open = !isPhone();
    setSidebarOpen(open);
    remember("pcb-sidebar", open ? "open" : "closed");
    setEditor("viewer");
    remember("pcb-editor", "viewer");
    setChat({ busy: false, error: "", phase: "", session_id: "", messages: [] });
    setFitToken((value) => value + 1);
  }

  function selectView(url) {
    const item = allViews(board).find((entry) => entry.url === url);
    if (item && group !== "All" && item.group !== group) {
      setGroup(item.group);
      remember("pcb-group", item.group);
    }
    if (item) {
      setSelected(item.url);
      remember("pcb-view", item.url);
    }
    showBoard();
  }

  function step(delta) {
    if (!views.length) return;
    const index = Math.max(0, views.findIndex((item) => view && item.url === view.url));
    selectView(views[(index + delta + views.length) % views.length].url);
  }

  useEffect(() => {
    function onKey(event) {
      if (event.target.closest("input, select, textarea")) return;
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        step(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        step(1);
      } else if (event.key === "0" || event.key === "f" || event.key === "F") {
        event.preventDefault();
        setFitToken((value) => value + 1);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  async function createProject(name, fromChat) {
    if (!name) {
      const message = "Enter a project name.";
      if (fromChat) setChatNotice(message);
      else setProjectStatus(message);
      return false;
    }
    let response;
    try {
      response = await fetch("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
    } catch {
      const message = "The project was not created.";
      if (fromChat) setChatNotice(message);
      else setProjectStatus(message);
      return false;
    }
    if (!response.ok) {
      const message = await readError(response);
      if (fromChat) setChatNotice(message);
      else setProjectStatus(message || "The project was not created.");
      return false;
    }
    await loadStatus();
    if (fromChat) {
      openBoard(name);
      setActivity("chat");
      setSidebarOpen(true);
      remember("pcb-activity", "chat");
      remember("pcb-sidebar", "open");
      setChatNotice("Created " + name + ". This project has its own Cursor session.");
    } else {
      setBoardName(name);
      remember("pcb-board", name);
      setProjectStatus("Created " + name + ".");
    }
    return true;
  }

  function applySlash(name) {
    const parsed = parseDraft(draft);
    const rest = parsed.command ? parsed.text : draft.trim();
    if (SEVERITIES.has(name)) {
      setNoteSeverity(name);
      remember("pcb-note-severity", name);
      setDraft(rest && parsed.command ? rest : "");
      setChatNotice(rest && parsed.command ? "Ready to send as " + name + "." : "Severity set to " + name + ".");
    } else if (name === "clear") {
      setDraft("");
      setChatNotice("Draft cleared.");
    } else if (name === "open" || name === "done" || name === "all") {
      setNoteFilter(name);
      remember("pcb-note-filter", name);
      setDraft("");
      setChatNotice(name === "all" ? "Showing all notes." : "Showing " + name + " notes.");
    } else if (name === "help") {
      setDraft("");
      setChatNotice(NOTE_COMMANDS.map((command) => "/" + command.name).join("  "));
    } else if (name === "send") {
      setDraft(rest);
      sendDraft(rest);
      return;
    } else if (name === "project") {
      setDraft(rest ? "/project " + rest : "/project ");
      setChatNotice("Add a project name, then send.");
    } else {
      setChatNotice("Unknown command. Type /help.");
      return;
    }
    setSlashIndex(0);
  }

  async function sendNote(text) {
    if (!text || !boardName) {
      setChatNotice("Write a note before sending.");
      return;
    }
    const response = await fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ board: boardName, severity: noteSeverity, text }),
    });
    if (!response.ok) {
      setChatNotice("The note was not saved.");
      return;
    }
    setDraft("");
    setChatNotice("Sent as " + noteSeverity + ".");
    await loadNotes();
  }

  async function sendDraft(forced) {
    const text = forced == null ? draft : forced;
    const parsed = parseDraft(text);
    if (parsed.command === "project") {
      if (!parsed.text) {
        setChatNotice("Use /project name.");
        return;
      }
      if (await createProject(parsed.text, true)) setDraft("");
      return;
    }
    if (parsed.command) {
      if (SEVERITIES.has(parsed.command) && parsed.text) {
        setNoteSeverity(parsed.command);
        remember("pcb-note-severity", parsed.command);
        await sendNote(parsed.text);
        return;
      }
      applySlash(parsed.command);
      return;
    }
    const message = text.trim();
    if (!message) {
      setChatNotice("Write a message first.");
      return;
    }
    if (chat.busy || chatSending) {
      setChatNotice("Cursor agent is still working on this project.");
      return;
    }
    const name = boardName;
    setChatNotice("");
    setChatSending(true);
    setChat((current) => ({
      ...current,
      busy: true,
      error: "",
      phase: "starting",
      messages: [...(current.messages || []), { role: "user", text: message, at: new Date().toISOString() }],
    }));
    setDraft("");
    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message, board: name, model }),
      });
      setChatSending(false);
      if (!response.ok) {
        const messageText = await readError(response);
        setChat((current) => ({
          ...current,
          busy: false,
          error: messageText,
          messages: (current.messages || []).slice(0, -1),
        }));
        setDraft(message);
        setChatNotice(messageText);
        return;
      }
      if (name === boardRef.current) {
        const data = await response.json();
        chatBusySeen.current = !!data.busy;
        setChat(data);
      }
    } catch {
      setChatSending(false);
      setChat((current) => ({
        ...current,
        busy: false,
        error: "The message was not sent.",
        messages: (current.messages || []).slice(0, -1),
      }));
      setDraft(message);
      setChatNotice("The message was not sent.");
    }
  }

  const age = checkedAt ? Math.max(0, (Date.now() - Date.parse(checkedAt)) / 1000) : null;
  const live = age !== null && age < 8;
  const drcMissing = !board || board.drc_violations == null || board.unconnected == null;
  const drcOk = board && !drcMissing && board.drc_violations === 0 && board.unconnected === 0;
  const ercMissing = !board || (board.erc_errors == null && board.erc_warnings == null);
  const boardNames = boards.map((item) => item.name);
  if (boardName && !boardNames.includes(boardName)) boardNames.unshift(boardName);
  const visibleNotes = notes.filter((note) => {
    if (boardName && note.board !== boardName) return false;
    if (noteFilter === "open") return note.status !== "done";
    if (noteFilter === "done") return note.status === "done";
    return true;
  });
  const chatStatus = chatNotice && !(chatSending || chat.busy)
    ? chatNotice
    : chatSending || chat.busy
      ? chat.phase === "thinking"
        ? "Cursor agent is thinking…"
        : chat.phase === "replying"
          ? "Cursor agent is replying…"
          : "Cursor agent is working…"
      : chat.error
        ? chat.error.length > 90 ? "Cursor agent failed." : chat.error
        : chat.backend === "api"
          ? chat.session_id ? "Cursor API chat is ready for this project." : "Cursor API chat is ready."
          : chat.backend === "local"
            ? chat.session_id ? "Local Cursor agent is ready for this project." : "Local Cursor agent is ready."
            : "Install the Cursor agent, or add a Cursor API key.";
  const lastMessage = (chat.messages || [])[chat.messages.length - 1];
  const waiting = (chat.busy || chatSending) && (!lastMessage || lastMessage.role === "user" || !lastMessage.partial);

  function startResize(event) {
    if (event.button !== 0 || !sidebarOpen || phone) return;
    const origin = sidebarWidth;
    const start = event.clientX;
    const move = (next) => {
      const max = Math.max(180, Math.min(560, window.innerWidth - 48 - 280));
      setSidebarWidth(Math.round(Math.min(max, Math.max(180, origin + next.clientX - start))));
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      setSidebarWidth((width) => {
        remember("pcb-sidebar-width", String(width));
        return width;
      });
      setFitToken((value) => value + 1);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
  }

  return (
    <>
      <header className="topbar">
        <button
          type="button"
          className="icon-button menu-button"
          aria-label={sidebarOpen ? "Close menu" : "Open menu"}
          onClick={() => {
            if (sidebarOpen) {
              closeSheet();
              return;
            }
            setSidebarOpen(true);
            remember("pcb-sidebar", "open");
          }}
        >
          ☰
        </button>
        <div className="brand">
          <strong>{boardName || "SKiDL PCB"}</strong>
          <span>{view ? viewLabel(view) : "Board viewer"}</span>
        </div>
        <label className="board-pick">
          <span>Board</span>
          <select id="board" value={boardName} onChange={(event) => openBoard(event.target.value)}>
            {boardNames.length ? boardNames.map((name) => <option key={name} value={name}>{name}</option>) : <option>none</option>}
          </select>
        </label>
        <button
          type="button"
          className={"status-pill " + (errors ? "bad" : warnings ? "warn" : live ? "good" : "muted")}
          onClick={() => {
            setPanelTab("problems");
            setPanelOpen(true);
            remember("pcb-panel", "open");
            remember("pcb-panel-tab", "problems");
            if (phone) closeSheet();
          }}
        >
          <span id="alive">{checkedAt ? (live ? "Live" : "Stale") : "Starting"}</span>
          <span className="status-wide">{board ? (errors ? errors + " errors" : warnings ? warnings + " warnings" : "Clean") : "No board"}</span>
          <span className="status-short">{board ? (errors ? errors + " err" : warnings ? warnings + " warn" : "Clean") : "None"}</span>
        </button>
        <div className="chips">
          <span className={"chip " + (drcMissing ? "sev-info" : drcOk ? "good sev-clean" : "bad sev-error")} id="drc">
            {!board ? "DRC" : drcMissing ? "DRC not run" : drcOk ? "DRC clean" : "DRC " + board.drc_violations + " · open " + board.unconnected}
          </span>
          <span className={"chip " + (ercMissing ? "sev-info" : board.erc_errors ? "bad sev-error" : board.erc_warnings ? "warn sev-warning" : "good sev-clean")} id="erc">
            {!board ? "ERC" : ercMissing ? "ERC not run" : board.erc_errors ? "ERC " + board.erc_errors + " errors" : "ERC " + board.erc_warnings + " warnings"}
          </span>
        </div>
      </header>

      <div className="workbench">
        <nav className="activity" aria-label="Sections">
          {Object.keys(SIDE_TITLES).map((name) => {
            const active = sidebarOpen && activity === name;
            return (
              <button key={name} type="button" data-activity={name} title={SIDE_TITLES[name]} aria-label={SIDE_TITLES[name]} aria-pressed={active} className={active ? "active" : ""} onClick={() => chooseActivity(name)}>
                {ICONS[name]}
                <span className="tab-label">{SIDE_TITLES[name]}</span>
                {name === "checks" && (errors || warnings) ? <span className={"badge" + (errors ? " error" : "")}>{problems.length}</span> : null}
                {name === "chat" && openNotes ? <span className="badge">{openNotes}</span> : null}
              </button>
            );
          })}
        </nav>

        <aside className="sidebar">
          <div className="sidebar-resizer" id="sidebar-resizer" role="separator" aria-orientation="vertical" aria-label="Resize sidebar" tabIndex={0} onPointerDown={startResize} />
          <nav className="drawer-tabs" aria-label="Sections">
            {Object.keys(SIDE_TITLES).map((name) => (
              <button key={name} type="button" data-activity={name} className={activity === name ? "active" : ""} onClick={() => chooseActivity(name)}>
                {SIDE_TITLES[name]}
              </button>
            ))}
          </nav>
          <div className="side-head">
            <h2 id="side-title">{SIDE_TITLES[activity] || "Views"}</h2>
            <div className="side-actions">
              {phone && sidebarOpen ? <button type="button" id="show-board" onClick={showBoard}>Show board</button> : null}
              {activity === "views" ? (
                <button
                  type="button"
                  id="overview-toggle"
                  className={editor === "overview" ? "active" : ""}
                  onClick={() => {
                    const next = editor === "overview" ? "viewer" : "overview";
                    setEditor(next);
                    remember("pcb-editor", next);
                    if (phone) closeSheet();
                    else setFitToken((value) => value + 1);
                  }}
                >
                  {editor === "overview" ? "Viewer" : "Overview"}
                </button>
              ) : null}
            </div>
          </div>

          {activity === "projects" ? (
            <section className="side active" id="side-projects">
              <form
                className="project-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  createProject(projectName.trim(), false).then((ok) => {
                    if (ok) setProjectName("");
                  });
                }}
              >
                <input id="project-name" maxLength={40} placeholder="New project name" autoComplete="off" value={projectName} onChange={(event) => setProjectName(event.target.value)} />
                <button type="submit" className="primary">Create project</button>
                <div className="composer-status">{projectStatus}</div>
              </form>
              <p className="muted">Choose a board to open its KiCad views. Create a blank project here, or type /project in Chat.</p>
              <div className="legend">
                <span className="chip sev-clean">Clean</span>
                <span className="chip sev-info">Info</span>
                <span className="chip sev-warning">Warning</span>
                <span className="chip sev-error">Error</span>
              </div>
              <div className="project-grid" id="projects">
                {boards.map((item) => {
                  const severity = boardSeverity(item);
                  const notesOpen = notes.filter((note) => note.board === item.name && note.status !== "done").length;
                  return (
                    <button type="button" key={item.name} className={"project " + severity + (item.name === boardName ? " active" : "")} onClick={() => openBoard(item.name)}>
                      <h2>{item.name}</h2>
                      <div className="meta">
                        <span className={"chip sev-" + severity}>{severity}</span>
                        <span className={"chip " + (item.drc_violations === 0 && item.unconnected === 0 ? "sev-clean" : "sev-error")}>DRC {item.drc_violations ?? "—"}</span>
                        <span className={"chip " + (item.erc_errors ? "sev-error" : item.erc_warnings ? "sev-warning" : "sev-clean")}>ERC {item.erc_errors ?? "—"} / {item.erc_warnings ?? "—"}</span>
                        <span className={"chip " + (notesOpen ? "sev-warning" : "sev-clean")}>{notesOpen} open notes</span>
                      </div>
                      <div className="muted">Checked {item.checked_at || "never"}</div>
                    </button>
                  );
                })}
                {!boards.length ? <p className="muted">No boards yet.</p> : null}
              </div>
            </section>
          ) : null}

          {activity === "views" ? (
            <section className="side active" id="side-views">
              <div className="filters" id="filters">
                {GROUPS.map((name) => (
                  <button
                    key={name}
                    type="button"
                    className={group === name ? "active" : ""}
                    onClick={() => {
                      setGroup(name);
                      remember("pcb-group", name);
                    }}
                  >
                    {name}
                  </button>
                ))}
              </div>
              <div id="views">
                {GROUPS.filter((name) => name !== "All").map((name) => {
                  const rows = views.filter((item) => item.group === name);
                  if (!rows.length) return null;
                  return (
                    <div key={name}>
                      <div className="group">{name}</div>
                      <div className="view-list">
                        {rows.map((item) => (
                          <button type="button" key={item.url} className={"view-item" + (view && item.url === view.url ? " active" : "")} onClick={() => selectView(item.url)}>
                            <Thumb item={item} />
                            <span>{item.title}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })}
                {!views.length ? <p className="muted">No views in this group yet.</p> : null}
              </div>
            </section>
          ) : null}

          {activity === "checks" && board ? (
            <section className="side checks active" id="side-checks">
              <section>
                <h2>Board</h2>
                <div className="stat"><span>PCB</span><span>{board.pcb_mtime || "missing"}</span></div>
                <div className="stat"><span>Checked</span><span>{board.checked_at || "never"}</span></div>
                <div className="stat"><span>Source</span><span>{board.pcb ? board.pcb.split("/").slice(-3).join("/") : "—"}</span></div>
              </section>
              <section>
                <h2>KiCad checks</h2>
                <div className="stat"><span>DRC violations</span><span className={(board.drc_violations || 0) > 0 ? "sev-error" : "sev-clean"}>{board.drc_violations ?? "—"}</span></div>
                <div className="stat"><span>Unconnected</span><span className={(board.unconnected || 0) > 0 ? "sev-error" : "sev-clean"}>{board.unconnected ?? "—"}</span></div>
                <div className="stat"><span>ERC errors</span><span className={(board.erc_errors || 0) > 0 ? "sev-error" : "sev-clean"}>{board.erc_errors ?? "—"}</span></div>
                <div className="stat"><span>ERC warnings</span><span className={(board.erc_warnings || 0) > 0 ? "sev-warning" : "sev-clean"}>{board.erc_warnings ?? "—"}</span></div>
                <p className="muted">Open Problems in the panel below for the finding list.</p>
                <button type="button" onClick={() => { setPanelTab("problems"); setPanelOpen(true); remember("pcb-panel", "open"); remember("pcb-panel-tab", "problems"); }}>Open Problems</button>
              </section>
            </section>
          ) : null}

          {activity === "chat" ? (
            <section className={"side active" + (visibleNotes.length ? "" : " notes-empty")} id="side-chat">
              <div className="chat-head">
                <span className="chat-head-avatar">C</span>
                <div>
                  <p className="chat-head-title">{boardName || "Chat"}</p>
                  <p className="chat-head-sub">
                    {chat.backend === "api" ? "Cursor API · type / for commands" : chat.backend === "local" ? "Local Cursor agent · type / for commands" : "Chat needs the local Cursor agent or an API key"}
                  </p>
                </div>
              </div>
              <div className="chat-notes-block">
                <div className="chat-notes-head">Notes</div>
                <div className="notes" id="chat-notes">
                  {visibleNotes.map((note) => (
                    <article key={note.id} className={"note " + severityClass(note.severity) + (note.status === "done" ? " done" : "")}>
                      <div className="kind">{note.severity} · {note.status} · {note.at}</div>
                      <div>{note.text}</div>
                      <button
                        type="button"
                        onClick={() => {
                          fetch("/api/feedback/status", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ id: note.id, status: note.status === "done" ? "open" : "done" }),
                          }).then(() => loadNotes());
                        }}
                      >
                        {note.status === "done" ? "Reopen" : "Done"}
                      </button>
                    </article>
                  ))}
                </div>
              </div>
              <div className="chat-log" id="chat-log" ref={logRef}>
                {(chat.messages || []).map((message, index) => (
                  <article key={(message.at || "") + index} className={"chat-turn " + (message.role === "user" ? "user" : "agent")}>
                    {message.role !== "user" && isChatError(message) ? (
                      <details className="chat-error" open>
                        <summary>Error · {errorTitle(message.text || "")}</summary>
                        <div className="chat-error-body">{message.text}</div>
                      </details>
                    ) : (
                      <div className="chat-bubble"><ChatText text={message.text || (message.partial ? "…" : "")} /></div>
                    )}
                    <time dateTime={message.at || ""} title={message.at || ""}>{chatClock(message.at)}</time>
                  </article>
                ))}
                {chat.error && !(chat.messages || []).some((message) => String(message.text || "") === chat.error) ? (
                  <details className="chat-error" open>
                    <summary>Error · {errorTitle(chat.error)}</summary>
                    <div className="chat-error-body">{chat.error}</div>
                  </details>
                ) : null}
                {waiting ? (
                  <article className="chat-turn agent">
                    <div className="chat-wait" aria-label="Cursor is working"><span className="chat-spin" aria-hidden="true" /> Cursor is working…</div>
                  </article>
                ) : null}
                {!(chat.messages || []).length && !waiting ? <p className="chat-empty">Ask about this project. Type / for commands.</p> : null}
              </div>
            </section>
          ) : null}
        </aside>

        <nav className="phone-rail" aria-label="Sections">
          {Object.keys(SIDE_TITLES).map((name) => {
            const active = sidebarOpen && activity === name;
            return (
              <button key={name} type="button" data-activity={name} title={SIDE_TITLES[name]} aria-label={SIDE_TITLES[name]} aria-pressed={active} className={active ? "active" : ""} onClick={() => chooseActivity(name)}>
                {ICONS[name]}
                {name === "checks" && (errors || warnings) ? <span className={"badge" + (errors ? " error" : "")}>{problems.length}</span> : null}
                {name === "chat" && openNotes ? <span className="badge">{openNotes}</span> : null}
              </button>
            );
          })}
        </nav>

        <section className="editor">
          {editor === "overview" ? (
            <section className="overview" id="overview">
              <h2>All views</h2>
              <div className="cards" id="cards">
                {allViews(board).map((item) => (
                  <button type="button" key={item.url} className={"card" + (view && view.url === item.url ? " active" : "")} onClick={() => selectView(item.url)}>
                    <Thumb item={item} />
                    <span>{viewLabel(item)}</span>
                  </button>
                ))}
                {!allViews(board).length ? <p className="muted">No views yet.</p> : null}
              </div>
            </section>
          ) : (
            <BoardViewer
              item={view}
              indexLabel={(viewIndex < 0 ? 0 : viewIndex + 1) + " / " + views.length}
              fitToken={fitToken}
              onStep={step}
            />
          )}
        </section>

      <footer className={"panel" + (panelOpen ? " open" : "")} id="panel">
        <div className="panel-bar">
          <button type="button" className={panelTab === "problems" ? "active" : ""} onClick={() => {
            if (panelOpen && panelTab === "problems") {
              setPanelOpen(false);
              remember("pcb-panel", "closed");
            } else {
              setPanelTab("problems");
              setPanelOpen(true);
              remember("pcb-panel", "open");
              remember("pcb-panel-tab", "problems");
            }
            setFitToken((value) => value + 1);
          }}>
            Problems <span id="problem-count" className={errors ? "sev-error" : warnings ? "sev-warning" : "sev-clean"}>{problems.length}</span>
          </button>
          <button type="button" className={panelTab === "output" ? "active" : ""} onClick={() => {
            if (panelOpen && panelTab === "output") {
              setPanelOpen(false);
              remember("pcb-panel", "closed");
            } else {
              setPanelTab("output");
              setPanelOpen(true);
              remember("pcb-panel", "open");
              remember("pcb-panel-tab", "output");
            }
          }}>Output</button>
          <span className="panel-summary">{board ? board.name + " · " + errors + " errors · " + warnings + " warnings" : "No board selected"}</span>
          <button type="button" id="panel-toggle" onClick={() => {
            const next = !panelOpen;
            setPanelOpen(next);
            remember("pcb-panel", next ? "open" : "closed");
            setFitToken((value) => value + 1);
          }}>{panelOpen ? "Hide" : "Show"}</button>
        </div>
        <div className="panel-body">
          {panelTab === "problems" ? (
            <div id="panel-problems">
              {problems.map((item, index) => (
                <button type="button" key={index} className={"problem " + severityClass(item.severity)} onClick={() => {
                  const target = board && viewForProblem(board, item);
                  if (target) selectView(target.url);
                }}>
                  <span className={"sev-" + severityClass(item.severity)}>{item.severity}</span>
                  <span>{item.source}</span>
                  <span>{item.text}</span>
                </button>
              ))}
              {!problems.length ? <p className="muted" style={{ padding: 10 }}>No problems for this board.</p> : null}
            </div>
          ) : (
            <div id="panel-output">
              {events.map((event, index) => (
                <div className="log-line" key={index}>
                  <span className="muted">{event.at}</span>
                  <span>{event.message}</span>
                </div>
              ))}
              {!events.length ? <p className="muted" style={{ padding: 10 }}>No output yet.</p> : null}
            </div>
          )}
        </div>
      </footer>
      <form
        id="chat-form"
        className="composer-dock"
        onSubmit={(event) => {
          event.preventDefault();
          sendDraft();
        }}
      >
        {query !== null ? (
          <div className="slash-menu" id="chat-slash">
            <p className="slash-title">Commands</p>
            {commands.length ? commands.map((command, index) => (
              <button type="button" key={command.name} className={index === slashIndex ? "active" : ""} onClick={() => applySlash(command.name)}>
                <span className="cmd">/{command.name}</span>
                <span className="muted">{command.hint}</span>
              </button>
            )) : <p className="muted" style={{ margin: "4px 8px" }}>No matching command</p>}
          </div>
        ) : null}
        <textarea
          id="chat-text"
          maxLength={4000}
          rows={1}
          placeholder="Ask about this board"
          value={draft}
          onFocus={() => {
            if (activity !== "chat") {
              setActivity("chat");
              remember("pcb-activity", "chat");
            }
            if (!sidebarOpen) {
              setSidebarOpen(true);
              remember("pcb-sidebar", "open");
            }
          }}
          onChange={(event) => { setDraft(event.target.value); setSlashIndex(0); }}
          onKeyDown={(event) => {
            if (query !== null && (event.key === "ArrowDown" || event.key === "ArrowUp") && commands.length) {
              event.preventDefault();
              const delta = event.key === "ArrowDown" ? 1 : -1;
              setSlashIndex((current) => (current + delta + commands.length) % commands.length);
            } else if (query !== null && (event.key === "Enter" || event.key === "Tab") && commands.length) {
              event.preventDefault();
              applySlash(commands[Math.min(slashIndex, commands.length - 1)].name);
            } else if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              event.currentTarget.form.requestSubmit();
            }
          }}
        />
        <div className="composer-row">
          <button type="button" id="chat-slash-open" aria-label="Slash commands" title="Slash commands" onClick={() => { setDraft("/"); setSlashIndex(0); }}>+</button>
          <label className="model-pick">
            <select value={model} onChange={(event) => setModel(event.target.value)} aria-label="Model">
              <option value="">Auto</option>
              {models.map((item) => <option key={item.id} value={item.id}>{item.name || item.id}</option>)}
            </select>
          </label>
          <span className="composer-status">{phone && !chatNotice && !chatSending && !chat.busy ? "" : chatStatus}</span>
          <button type="button" id="chat-voice" aria-label="Voice input" title="Voice input is not available" onClick={() => setChatNotice("Voice input is not available.")}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V7a3 3 0 0 0-3-3z" /><path d="M6 11a6 6 0 0 0 12 0" /><path d="M12 17v3" /></svg>
          </button>
          <button type="submit" id="chat-send" aria-label="Send" title="Send">↑</button>
        </div>
      </form>
      </div>
    </>
  );
}
