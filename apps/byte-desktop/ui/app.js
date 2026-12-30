// Byte Desktop 0.6 — minimal research workbench (Overview / Rooms / Todos).
import { createStudio2D } from "./studio2d.js";

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k === "className") node.className = v;
    else if (k === "textContent") node.textContent = v;
    else if (k === "dataset") Object.assign(node.dataset, v);
    else if (k === "checked" || k === "disabled" || k === "value" || k === "hidden") node[k] = v;
    else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
    else if (v === true) node.setAttribute(k, "");
    else node.setAttribute(k, String(v));
  }
  for (const child of children.flat()) {
    if (child === undefined || child === null || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

const nativePost = (action) => {
  const handler = window.webkit?.messageHandlers?.byte;
  if (handler?.postMessage) {
    handler.postMessage(action);
    return true;
  }
  return false;
};

const state = {
  app: null,
  tab: "overview", // overview | rooms | todos
  expandedLanes: new Set(),
  expandedEvents: new Set(),
  showAllEvents: new Set(),
  showPaused: false,
  docCache: new Map(), // path -> { sha256, text, loading, error }
  rooms: [],
  people: [],
  lead: null,
  locked: true,
  activeRoomId: null,
  room: null,
  messages: [],
  after: 0,
  roomMode: "view", // view | new | close
  mobilePane: "list", // list | detail
  draft: { text: "", mention: "", wake: false },
  pendingAction: null,
  composerError: "",
  todos: { revision: 0, counts: { active: 0, done: 0 }, items: [] },
  showDone: false,
  promoted: new Set(),
  studioCollapsed: (() => {
    try {
      return localStorage.getItem("byte.studioCollapsed") === "1";
    } catch {
      return false;
    }
  })(),
  studioSelectedId: null,
  showComputeDetail: false,
  showHealthDetail: false,
  computeRefreshBusy: false,
  hygieneBusy: false,
  attentionOpen: false,
  quotaEditOpen: false,
  quotaBusy: false,
  leftOpen: true,
  rightOpen: true,
  sidebarFilter: "",
  searchOpen: false,
  roomDraft: null,
  highlightLaneId: null,
};

let studioInstance = null;

function ensureStudio() {
  if (studioInstance) return studioInstance;
  studioInstance = createStudio2D({
    onToggleCollapse: () => {
      state.studioCollapsed = !state.studioCollapsed;
      try {
        localStorage.setItem("byte.studioCollapsed", state.studioCollapsed ? "1" : "0");
      } catch {}
      studioInstance.setActive(state.tab === "overview" && !state.studioCollapsed);
      if (state.tab === "overview") renderOverview();
    },
    onSelectMember: (memberId) => {
      state.studioSelectedId = memberId;
    },
    onFocusLane: (laneId) => {
      if (!laneId) return;
      state.expandedLanes.add(laneId);
      state.highlightLaneId = laneId;
      const lane = state.app?.program?.overview?.lanes?.find((l) => l.id === laneId);
      if (lane?.current?.path) fetchDoc(lane.current.path, lane.current.sha256);
      renderOverview();
      requestAnimationFrame(() => {
        const node = document.querySelector(`[data-lane-id="${laneId}"]`);
        node?.scrollIntoView?.({ behavior: "smooth", block: "center" });
      });
      setTimeout(() => {
        if (state.highlightLaneId === laneId) state.highlightLaneId = null;
      }, 1300);
    },
    onStartRoom: (memberId) => openNewRoomWithDraft({ memberId }),
    onOpenRoom: (roomId) => {
      if (roomId) {
        state.tab = "rooms";
        studioInstance?.setActive(false);
        openRoom(roomId);
      } else {
        openNewRoomWithDraft({});
      }
    },
    onToggleCompute: () => {
      state.showComputeDetail = !state.showComputeDetail;
      renderOverview();
    },
    onToggleHealth: () => {
      state.showHealthDetail = !state.showHealthDetail;
      renderOverview();
    },
  });
  return studioInstance;
}

function syncStudio() {
  if (!studioInstance) return;
  const ov = state.app?.program?.overview;
  studioInstance.update({
    members: state.app?.members || [],
    lanes: ov?.lanes || [],
    lead: ov?.lead || null,
    rooms: state.rooms || [],
    compute: state.app?.compute || null,
    health: state.app?.health || null,
    selectedId: state.studioSelectedId,
  });
}

function openNewRoomWithDraft({ memberId = null, memberIds = null, title = "" } = {}) {
  const lead = state.app?.program?.lead || state.lead;
  const activeIds = (state.people || []).filter((p) => !p.paused).map((p) => p.id);
  const members = [];
  if (Array.isArray(memberIds) && memberIds.length) {
    for (const id of memberIds) {
      if (activeIds.includes(id) && !members.includes(id)) members.push(id);
    }
  }
  if (lead && activeIds.includes(lead) && !members.includes(lead)) members.push(lead);
  if (memberId && activeIds.includes(memberId) && !members.includes(memberId)) members.push(memberId);
  for (const id of activeIds) {
    if (members.length >= 2) break;
    if (!members.includes(id)) members.push(id);
  }
  state.roomDraft = { title, members };
  state.roomMode = "new";
  state.mobilePane = "detail";
  state.attentionOpen = false;
  state.tab = "rooms";
  studioInstance?.setActive(false);
  renderCurrent();
}

async function ackAttention(itemId) {
  try {
    const res = await api("/api/attention/ack", {
      method: "POST",
      body: JSON.stringify({ id: itemId }),
    });
    if (res?.attention) {
      state.app = { ...state.app, attention: res.attention };
    }
    renderTopbar();
  } catch (err) {
    toast(err.message || "确认失败");
  }
}

function renderAttentionPopover() {
  const pop = $("attention-popover");
  if (!pop) return;
  const att = state.app?.attention;
  if (!state.attentionOpen || !att || !state.app?.project) {
    pop.hidden = true;
    return;
  }
  pop.hidden = false;
  pop.replaceChildren();

  const items = att.items || [];
  const pendingCount = att.pendingCount || 0;
  pop.append(
    el(
      "div",
      { className: "att-head" },
      el("span", { className: "att-title", textContent: pendingCount > 0 ? `全自动自治日志 (${pendingCount})` : "全自动自治日志 · 运行正常" }),
      el("button", {
        type: "button",
        className: "text-btn muted",
        textContent: "关闭",
        onclick: () => {
          state.attentionOpen = false;
          renderAttentionPopover();
        },
      }),
    ),
  );

  const list = el("div", { className: "att-list" });
  if (!items.length) {
    list.append(el("div", { className: "empty-note", textContent: "全自动 Loop 运行中，暂无异常事件。" }));
  } else {
    for (const it of items) {
      const sevClass = it.severity === "P0" ? "p0" : it.severity === "P1" ? "p1" : "info";
      const srcLabel =
        it.source === "fast_path" ? "Fast Path" : it.source === "watchdog" ? "看门狗" : it.source;
      const actions = [];
      if (!it.acked && it.suggestRoom?.title) {
        actions.push(
          el("button", {
            type: "button",
            className: "text-btn",
            textContent: "一键研讨",
            onclick: () =>
              openNewRoomWithDraft({
                title: it.suggestRoom.title,
                memberIds: it.suggestRoom.members,
              }),
          }),
        );
      }
      if (!it.acked) {
        actions.push(
          el("button", {
            type: "button",
            className: "ghost-btn studio-mini-btn",
            textContent: "已知晓",
            onclick: () => ackAttention(it.id),
          }),
        );
      } else {
        actions.push(el("span", { className: "tag", textContent: "已确认" }));
      }
      list.append(
        el(
          "div",
          { className: `att-item${it.acked ? " acked" : ""}` },
          el(
            "div",
            { className: "att-item-top" },
            el("span", { className: `att-sev ${sevClass}`, textContent: it.severity || "INFO" }),
            el("span", { className: "att-source", textContent: srcLabel }),
          ),
          el("div", { className: "att-item-title", textContent: it.title }),
          it.detail ? el("div", { className: "att-item-detail", textContent: it.detail }) : null,
          el("div", { className: "att-actions" }, actions),
        ),
      );
    }
  }
  pop.append(list);

  pop.append(
    el(
      "div",
      { className: "att-foot" },
      el("span", {
        textContent: att.updatedAt ? `扫描：${relativeTime(att.updatedAt)}` : "零 Token 规则过滤",
      }),
      el("button", {
        type: "button",
        className: "text-btn",
        disabled: state.hygieneBusy,
        textContent: state.hygieneBusy ? "扫描中…" : "刷新扫描",
        onclick: () => runHygieneCheck(),
      }),
    ),
  );
}

async function refreshComputeState() {
  if (state.computeRefreshBusy) return;
  state.computeRefreshBusy = true;
  if (state.tab === "overview") renderInspector();
  try {
    const res = await api("/api/compute/refresh", { method: "POST", body: JSON.stringify({}) });
    if (res?.compute) {
      state.app = { ...state.app, compute: res.compute };
    }
    const cb = res?.compute?.colab;
    const cuText = cb?.balanceCU != null ? `${cb.balanceCU.toFixed(2)} CU` : "已更新";
    const act = cb?.activeAssignments ?? 0;
    const rate = cb?.usageRatePerHr != null ? `${Number(cb.usageRatePerHr).toFixed(2)}/h` : "";
    toast(res?.probed ? `Colab 实探：${cuText} · ${act} 卡活跃${rate ? ` (${rate})` : ""}` : `已刷新本地算力账本：${cuText}`);
  } catch (err) {
    toast(err.message || "算力刷新失败");
  } finally {
    state.computeRefreshBusy = false;
    syncStudio();
    if (state.tab === "overview") {
      renderInspector();
      renderOverview();
    }
  }
}

async function runHygieneCheck() {
  if (state.hygieneBusy) return;
  state.hygieneBusy = true;
  if (state.tab === "overview") renderOverview();
  try {
    const res = await api("/api/hygiene", { method: "POST", body: JSON.stringify({}) });
    if (res?.health) {
      state.app = { ...state.app, health: res.health };
    }
    const status = res?.pulse?.status || res?.health?.evolve?.lastStatus || "healthy";
    toast(`体检完成：${status === "healthy" ? "状态健康" : status}`);
  } catch (err) {
    toast(err.message || "体检失败");
  } finally {
    state.hygieneBusy = false;
    syncStudio();
    if (state.tab === "overview") renderOverview();
  }
}

let toastTimer = null;
let sse = null;
let roomReqSeq = 0;

function toast(msg) {
  const node = $("toast");
  node.textContent = msg;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    node.hidden = true;
  }, 2200);
}

async function api(url, options = {}) {
  const res = await fetch(url, {
    credentials: "same-origin",
    ...options,
    headers: {
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(options.headers || {}),
    },
  });
  let data = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const err = Error(data?.error || `请求失败 (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

const roomApi = (op, args = {}) =>
  api("/api/rooms", { method: "POST", body: JSON.stringify({ op, ...args }) });

const harnessLabel = (id) => {
  if (!id) return "";
  if (id === "operator") return "我";
  if (id.startsWith("codex:")) return "Codex";
  if (id.startsWith("antigravity:")) return "Antigravity";
  return "";
};

function relativeTime(iso) {
  if (!iso) return "";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "";
  const diff = Math.max(0, Date.now() - ts);
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "刚刚";
  if (mins < 60) return `${mins} 分钟前`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs} 小时前`;
  const days = Math.floor(hrs / 24);
  if (days < 30) return `${days} 天前`;
  return new Date(ts).toLocaleDateString("zh-CN");
}

const BEIJING_PARTS_FMT = new Intl.DateTimeFormat("zh-CN", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

function beijingParts(val) {
  if (!val && val !== 0) return null;
  const d = val instanceof Date ? val : new Date(val);
  if (!Number.isFinite(d.getTime())) return null;
  const parts = {};
  for (const item of BEIJING_PARTS_FMT.formatToParts(d)) {
    if (item.type !== "literal") parts[item.type] = item.value;
  }
  return parts;
}

function formatTime(val) {
  const p = beijingParts(val);
  return p ? `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute} 北京时间` : "";
}

function formatShortBeijingTime(val) {
  const p = beijingParts(val);
  return p ? `${p.month}-${p.day} ${p.hour}:${p.minute} 北京时间` : "";
}

function formatFullBeijingTime(val) {
  const p = beijingParts(val);
  return p ? `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}:${p.second} 北京时间 (UTC+8)` : "";
}

function memberLabel(id) {
  if (id === "operator") return "我";
  const inRoom = state.room?.members?.find((m) => m.id === id);
  if (inRoom) return inRoom.label;
  const inRoster = state.people.find((p) => p.id === id);
  if (inRoster) return inRoster.label;
  const inMembers = state.app?.members?.find((m) => m.id === id);
  if (inMembers) return inMembers.label;
  return String(id).split(":").at(-1).slice(0, 8);
}

function wakeHintFor(targetId, wake) {
  if (!targetId) return "";
  if (!wake) return "仅留点名，不主动唤醒。";
  const m = state.room?.members?.find((x) => x.id === targetId);
  if (Number(m?.waitingUntil) > Date.now()) return "目标正在等待消息，将直接取回。";
  if (targetId.startsWith("codex:app:")) return "加入协调队列，由已开启的 Codex 主控转发。";
  if (targetId.startsWith("antigravity:app:")) {
    if (state.lead?.startsWith("antigravity:app:")) return "请求同项目 Antigravity 主控原生转发。";
    return "写入下轮提醒，待会话下次活跃时取回。";
  }
  return "仅留点名标记。";
}

function receiptSummary(d) {
  if (d.legacy) return ["旧记录", "muted"];
  let channel = "点名";
  let tone = "muted";
  switch (d.route) {
    case "waiting":
      channel = "等待取回";
      break;
    case "queued":
      channel = "协调转发";
      break;
    case "claimed":
      channel = "转发中";
      break;
    case "sent":
      channel = "已发唤醒";
      break;
    case "nextTurn":
      channel = "下轮提醒";
      break;
    case "retrieved":
      channel =
        d.wakeMode === "coordinator_dispatch"
          ? "协调转发"
          : d.wakeMode === "next_turn_reminder"
            ? "下轮提醒"
            : d.wakeMode === "waiting_reader"
              ? "等待取回"
              : "已取回";
      tone = "ok";
      break;
    case "busy":
      channel = "目标忙";
      tone = "warn";
      break;
    case "unknown":
      channel = "结果不确定 · 不重派";
      tone = "danger";
      break;
    case "unavailable":
      channel = "无协调通道";
      tone = "warn";
      break;
    case "expired":
      channel = "已过期";
      tone = "warn";
      break;
    case "cancelled":
      channel = "已取消";
      break;
    default:
      if (d.wakeMode === "waiting_reader") channel = "等待取回";
  }
  let stage = "待接手";
  if (d.reviewed) {
    stage = "已核";
    tone = "ok";
  } else if (d.reply) {
    stage = `已回 #${d.reply}`;
    tone = "ok";
  } else if (d.accepted) {
    stage = "已接";
    if (tone === "muted") tone = "ok";
  } else if (d.fetched) {
    stage = "已取";
    if (tone === "muted") tone = "ok";
  } else if (d.sent) {
    stage = "已发";
  } else if (["expired", "busy", "unknown", "unavailable", "cancelled"].includes(d.route)) {
    return [channel, tone];
  }
  return [`${channel} · ${stage}`, tone];
}

// Safe minimal Markdown renderer using textContent only.
function renderMarkdown(text) {
  const frag = el("div", {});
  const lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
  let i = 0;
  let para = [];
  let list = null;

  const flushPara = () => {
    if (!para.length) return;
    frag.append(el("p", { className: "md-p", textContent: para.join("\n") }));
    para = [];
  };
  const flushList = () => {
    if (!list) return;
    frag.append(list);
    list = null;
  };

  while (i < lines.length) {
    const line = lines[i];
    if (line.trim().startsWith("```")) {
      flushPara();
      flushList();
      const code = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        code.push(lines[i]);
        i++;
      }
      frag.append(el("pre", { className: "md-pre", textContent: code.join("\n") }));
      i++;
      continue;
    }
    if (!line.trim()) {
      flushPara();
      flushList();
      i++;
      continue;
    }
    if (/^#{1,4}\s+/.test(line)) {
      flushPara();
      flushList();
      frag.append(el("div", { className: "md-h", textContent: line.replace(/^#{1,4}\s+/, "") }));
      i++;
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      flushPara();
      if (!list) list = el("ul", { className: "md-ul" });
      list.append(el("li", { textContent: line.replace(/^\s*[-*]\s+/, "") }));
      i++;
      continue;
    }
    flushList();
    para.push(line);
    i++;
  }
  flushPara();
  flushList();
  return frag;
}

function syncShell() {
  const shell = $("shell");
  if (!shell) return;
  const project = state.app?.project;
  shell.dataset.welcome = project ? "false" : "true";
  if (!project) return;
  const w = window.innerWidth || 1440;
  if (w <= 720) {
    shell.dataset.left = state.leftOpen === "mobile" ? "open-mobile" : "closed";
  } else {
    shell.dataset.left = state.leftOpen ? "open" : "closed";
  }
  if (w <= 1080) {
    shell.dataset.right = state.rightOpen === "mobile" ? "open-mobile" : "closed";
  } else {
    shell.dataset.right = state.rightOpen ? "open" : "closed";
  }
}

function renderSidebar() {
  const tree = $("sidebar-tree");
  if (!tree) return;
  const project = state.app?.project;
  if (!project) {
    tree.replaceChildren();
    return;
  }
  tree.replaceChildren();
  const q = state.sidebarFilter.trim().toLowerCase();
  const ov = state.app?.program?.overview;

  // 1. Project folder group: Lead + active lanes
  const projGroup = el("div", { className: "sb-group" });
  projGroup.append(
    el(
      "div",
      { className: "sb-folder-head" },
      el("span", { textContent: project.name }),
    ),
  );
  if (ov?.lead) {
    const leadLabel = ov.leadTitle || "总控";
    if (!q || leadLabel.toLowerCase().includes(q)) {
      projGroup.append(
        el(
          "button",
          {
            type: "button",
            className: `sb-item${state.tab === "overview" && !state.highlightLaneId ? " active" : ""}`,
            onclick: () => switchTab("overview"),
          },
          el(
            "span",
            { className: "sb-item-left" },
            el("span", { className: "sb-mini-dot", dataset: { tone: "lead" } }),
            el("span", { className: "sb-item-label", textContent: leadLabel }),
          ),
          el("span", { className: "sb-item-meta", textContent: "总控" }),
        ),
      );
    }
  }
  for (const lane of ov?.lanes || []) {
    if (q && !String(lane.title || "").toLowerCase().includes(q)) continue;
    const unhandled = (lane.events || []).filter((e) => e.state !== "handled").length;
    const isCodex = lane.owner?.startsWith("codex:");
    projGroup.append(
      el(
        "button",
        {
          type: "button",
          className: `sb-item${state.tab === "overview" && state.expandedLanes.has(lane.id) ? " active" : ""}`,
          onclick: () => {
            state.tab = "overview";
            state.expandedLanes.add(lane.id);
            state.highlightLaneId = lane.id;
            if (lane.current?.path) fetchDoc(lane.current.path, lane.current.sha256);
            if ((window.innerWidth || 1440) <= 720) state.leftOpen = false;
            renderCurrent();
            requestAnimationFrame(() => {
              document.querySelector(`[data-lane-id="${lane.id}"]`)?.scrollIntoView?.({ behavior: "smooth", block: "center" });
            });
          },
        },
        el(
          "span",
          { className: "sb-item-left" },
          el("span", { className: "sb-mini-dot", dataset: { tone: isCodex ? "codex" : "antigravity" } }),
          el("span", { className: "sb-item-label", textContent: lane.title }),
        ),
        unhandled > 0
          ? el("span", { className: "sb-item-meta warn tabular", textContent: String(unhandled) })
          : el("span", { className: "sb-item-meta", textContent: "✓" }),
      ),
    );
  }
  tree.append(projGroup);

  // 2. Collaboration Rooms group (preserves .rooms-side-head .text-btn selector)
  const roomGroup = el("div", { className: "sb-group" });
  const canCreate = !state.locked && state.people.filter((p) => !p.paused).length >= 2;
  roomGroup.append(
    el(
      "div",
      { className: "rooms-side-head" },
      el("span", { className: "rooms-side-title", textContent: "研讨室" }),
      el("button", {
        type: "button",
        className: "text-btn",
        textContent: "＋ 新建",
        disabled: !canCreate,
        onclick: () => {
          state.roomMode = "new";
          state.mobilePane = "detail";
          state.tab = "rooms";
          studioInstance?.setActive(false);
          if ((window.innerWidth || 1440) <= 720) state.leftOpen = false;
          renderCurrent();
        },
      }),
    ),
  );
  const filteredRooms = (state.rooms || []).filter((r) => !q || String(r.title || "").toLowerCase().includes(q));
  if (!filteredRooms.length) {
    roomGroup.append(el("div", { className: "sb-item-meta", textContent: "  暂无研讨", style: "padding:4px 10px" }));
  } else {
    for (const r of filteredRooms) {
      roomGroup.append(
        el(
          "button",
          {
            type: "button",
            className: `room-item${state.tab === "rooms" && state.activeRoomId === r.id && state.roomMode !== "new" ? " active" : ""}`,
            onclick: () => {
              state.tab = "rooms";
              studioInstance?.setActive(false);
              if ((window.innerWidth || 1440) <= 720) state.leftOpen = false;
              openRoom(r.id);
              renderSidebar();
            },
          },
          el("span", { className: "room-item-name", textContent: r.title }),
          r.closed ? el("span", { className: "room-item-tag", textContent: "结束" }) : null,
        ),
      );
    }
  }
  tree.append(roomGroup);

  // 3. Pinned / Quick Views group
  const quickGroup = el("div", { className: "sb-group" });
  quickGroup.append(el("div", { className: "sb-group-head" }, el("span", { className: "sb-group-title", textContent: "置顶" })));
  const activeTodos = state.todos?.counts?.active ?? 0;
  quickGroup.append(
    el(
      "button",
      {
        type: "button",
        className: `sb-item${state.tab === "todos" ? " active" : ""}`,
        onclick: () => {
          if ((window.innerWidth || 1440) <= 720) state.leftOpen = false;
          switchTab("todos");
        },
      },
      el("span", { className: "sb-item-left" }, el("span", { className: "sb-mini-dot", dataset: { tone: "ok" } }), el("span", { className: "sb-item-label", textContent: "项目待办" })),
      activeTodos > 0 ? el("span", { className: "sb-item-meta tabular", textContent: String(activeTodos) }) : null,
    ),
  );
  tree.append(quickGroup);

  // Sync primary nav active states
  $("sb-lab-btn")?.classList.toggle("active", state.tab === "overview");
  $("sb-new-room-btn")?.classList.toggle("active", state.tab === "rooms" && state.roomMode === "new");
}

async function callQuotaApi(payload, okMsg) {
  if (state.quotaBusy) return;
  state.quotaBusy = true;
  renderInspector();
  try {
    const res = await api("/api/quota", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (res?.quota !== undefined) {
      state.app = { ...state.app, quota: res.quota };
    }
    if (res?.programStatus && state.app?.program) {
      state.app = { ...state.app, program: { ...state.app.program, status: res.programStatus } };
    }
    if (okMsg) toast(okMsg);
  } catch (err) {
    toast(err.message || "额度设置失败");
  } finally {
    state.quotaBusy = false;
    renderTopbar();
  }
}

function renderQuotaInspectorSection() {
  const sec = el("div", { className: "ins-section" });
  const q = state.app?.quota;

  if (!q) {
    sec.append(
      el("div", { className: "ins-sec-head" }, el("span", { textContent: "额度控制" })),
      el(
        "div",
        { className: "ins-card" },
        el(
          "div",
          { className: "ins-row" },
          el("span", { className: "tag", textContent: "未启用自动熔断" }),
          el("button", {
            type: "button",
            className: "text-btn",
            disabled: state.quotaBusy,
            textContent: "启用",
            onclick: () =>
              callQuotaApi(
                { op: "configure", enabled: true, sets: ["codex=20", "antigravity=50"] },
                "已启用额度控制 (codex 20% / antigravity 50%)",
              ),
          }),
        ),
      ),
    );
    return sec;
  }

  const head = el(
    "div",
    { className: "ins-sec-head" },
    el("span", { textContent: "额度控制" }),
    el(
      "span",
      { className: "quota-head-actions" },
      el("button", {
        type: "button",
        className: "text-btn muted",
        textContent: state.quotaEditOpen ? "收起" : "设置",
        onclick: () => {
          state.quotaEditOpen = !state.quotaEditOpen;
          renderInspector();
        },
      }),
      el("button", {
        type: "button",
        className: `text-btn${q.enabled ? "" : " muted"}`,
        disabled: state.quotaBusy,
        textContent: q.enabled ? "已开启" : "已关闭",
        onclick: () =>
          callQuotaApi(
            { op: "configure", enabled: !q.enabled },
            q.enabled ? "已关闭额度控制" : "已开启额度控制",
          ),
      }),
    ),
  );
  sec.append(head);

  const card = el("div", { className: "ins-card" });

  if (q.pauseState?.paused) {
    card.append(
      el(
        "div",
        { className: "quota-alert" },
        el("span", { textContent: `已熔断暂停：${q.pauseState.reason || "低于停机阈值"}` }),
        el("button", {
          type: "button",
          className: "text-btn",
          disabled: state.quotaBusy,
          textContent: "恢复",
          onclick: () => callQuotaApi({ op: "resume" }, "已解除额度暂停"),
        }),
      ),
    );
  }

  const entries = Object.entries(q.harnesses || {});
  for (const [name, info] of entries) {
    const floor = Number(info?.minRemainingPct ?? 20);
    const unlimited = floor <= 0;
    const cur = info?.currentRemainingPct;
    const hasCur = cur !== null && cur !== undefined && Number.isFinite(Number(cur));
    const curNum = hasCur ? Number(cur) : null;
    const breached = q.enabled && !unlimited && hasCur && curNum <= floor;
    const near = q.enabled && !unlimited && hasCur && !breached && curNum <= floor + 10;
    const fillTone = breached ? "danger" : near ? "warn" : "ok";
    const pctWidth = hasCur ? Math.max(0, Math.min(100, curNum)) : 0;
    const fb = info?.fallback && info.fallback.targetSession ? info.fallback : null;

    card.append(
      el(
        "div",
        { className: "score-item" },
        el(
          "div",
          { className: "ins-row" },
          el(
            "span",
            { className: "ins-row-left" },
            el("span", { className: "status-dot", dataset: { tone: hasCur ? fillTone : "muted" } }),
            el("span", { className: "ins-row-title", textContent: name }),
            el("span", {
              className: "tabular tag",
              textContent: hasCur ? `${curNum.toFixed(0)}%` : "待测",
            }),
          ),
          el("span", { className: "tabular tag", textContent: unlimited ? "不限制" : `停机线 ${floor.toFixed(0)}%` }),
        ),
        el(
          "div",
          { className: "quota-track" },
          hasCur ? el("div", { className: `quota-fill ${fillTone}`, style: `width:${pctWidth}%` }) : null,
          !unlimited ? el("div", { className: "quota-floor-mark", style: `left:${Math.max(0, Math.min(100, floor))}%` }) : null,
        ),
        fb
          ? el(
              "div",
              { className: `quota-fallback-row${fb.activated ? " active" : ""}` },
              el("span", {
                className: "quota-fallback-label",
                textContent: fb.activated
                  ? `已接盘：${fb.targetLabel || "备用角色"}`
                  : `缺额迁至：${fb.targetLabel || "备用角色"}`,
              }),
              el("button", {
                type: "button",
                className: "text-btn",
                disabled: state.quotaBusy,
                textContent: fb.activated ? "切回" : "切换",
                onclick: () =>
                  callQuotaApi(
                    { op: "fallback", harness: name, activate: !fb.activated },
                    fb.activated
                      ? `已切回 ${name}`
                      : `已切换缺额降级至 ${fb.targetLabel || fb.targetSession}`,
                  ),
              }),
            )
          : null,
      ),
    );
  }

  if (state.quotaEditOpen) {
    const form = el("form", {
      className: "quota-form",
      onsubmit: async (e) => {
        e.preventDefault();
        const sets = [];
        for (const [name] of entries) {
          const flInp = form.querySelector(`[data-floor="${name}"]`);
          const val = Number(flInp?.value);
          if (Number.isFinite(val) && val >= 0 && val <= 100) {
            sets.push(`${name}=${val}`);
          }
        }
        const newName = (form.querySelector(".quota-add-name")?.value || "").trim().toLowerCase();
        const newFloor = Number(form.querySelector(".quota-add-floor")?.value);
        if (newName && /^[a-z][a-z0-9_-]{0,31}$/.test(newName) && Number.isFinite(newFloor) && newFloor >= 0 && newFloor <= 100) {
          sets.push(`${newName}=${newFloor}`);
        }
        const reports = [];
        for (const [name] of entries) {
          const curInp = form.querySelector(`[data-cur="${name}"]`);
          const raw = (curInp?.value || "").trim();
          if (raw !== "") {
            const num = Number(raw);
            if (Number.isFinite(num) && num >= 0 && num <= 100) {
              reports.push({ harness: name, remaining: num });
            }
          }
        }
        state.quotaEditOpen = false;
        await callQuotaApi({ op: "configure", sets }, "额度阈值已保存");
        for (const r of reports) {
          await callQuotaApi({ op: "report", harness: r.harness, remaining: r.remaining });
        }
      },
    });

    for (const [name, info] of entries) {
      form.append(
        el(
          "div",
          { className: "quota-edit-row" },
          el("span", { className: "quota-edit-name", textContent: name }),
          el("input", {
            type: "number",
            className: "quota-input tabular",
            min: "0",
            max: "100",
            step: "1",
            value: String(info?.minRemainingPct ?? 20),
            title: `${name} 停机阈值 %（0 表示不限制）`,
            placeholder: "阈值%",
            dataset: { floor: name },
          }),
          el("input", {
            type: "number",
            className: "quota-input tabular",
            min: "0",
            max: "100",
            step: "1",
            value: info?.currentRemainingPct != null ? String(info.currentRemainingPct) : "",
            title: `${name} 当前剩余 %`,
            placeholder: "剩余%",
            dataset: { cur: name },
          }),
        ),
      );
    }

    form.append(
      el(
        "div",
        { className: "quota-edit-row" },
        el("input", {
          type: "text",
          className: "quota-input quota-add-name",
          placeholder: "新增 harness",
        }),
        el("input", {
          type: "number",
          className: "quota-input quota-add-floor tabular",
          min: "0",
          max: "100",
          step: "1",
          placeholder: "阈值%",
        }),
        el("button", {
          type: "submit",
          className: "text-btn",
          disabled: state.quotaBusy,
          textContent: "保存",
        }),
      ),
    );
    card.append(form);
  }

  sec.append(card);
  return sec;
}

function renderInspector() {
  const body = $("inspector-body");
  if (!body) return;
  body.replaceChildren();
  const project = state.app?.project;
  if (!project) return;

  // Section 1: Compute & Resources (mirrors Codex "更改" + live Colab board)
  const compute = state.app?.compute;
  if (compute) {
    const colab = compute.colab || {};
    const colabCU = colab.balanceCU;
    const colabActive = colab.activeAssignments || 0;
    const usageRate = Number(colab.usageRatePerHr || 0);
    const activeLeases = Array.isArray(colab.activeLeases) ? colab.activeLeases : [];
    const liveSessions = Array.isArray(colab.liveSessions) ? colab.liveSessions : [];
    const queuedPlans = Array.isArray(colab.queuedPlans) ? colab.queuedPlans : [];
    const recentLeases = Array.isArray(colab.recentLeases) ? colab.recentLeases : [];
    const hasColabRunning = colabActive > 0 || activeLeases.length > 0 || liveSessions.length > 0;
    const g0Leased = compute.gpu0?.status === "leased";
    const g1Locked = compute.gpu1?.status === "reserved_colleague_forbidden";

    const card = el(
      "div",
      { className: "ins-card" },
      el(
        "div",
        { className: "ins-row" },
        el(
          "div",
          { className: "colab-kpi-wrap" },
          el("span", { className: "ins-kpi tabular", textContent: colabCU != null ? `${colabCU.toFixed(1)} CU` : "就绪" }),
          el("span", {
            className: `colab-rate tabular${hasColabRunning ? " running" : ""}`,
            textContent: hasColabRunning
              ? `${Math.max(colabActive, activeLeases.length, liveSessions.length)} 卡运行 · ${usageRate.toFixed(2)} CU/h`
              : "Colab 余额 · 0 卡活跃",
          }),
        ),
        el("button", {
          type: "button",
          className: "text-btn",
          disabled: state.computeRefreshBusy,
          textContent: state.computeRefreshBusy ? "探测中…" : "刷新",
          title: colab.probedAt ? `最近探针：${relativeTime(colab.probedAt)} (${colab.probeSource === "live_cli" ? "Colab 实测" : "租约账本"})` : "立即探测 Colab 活跃算力",
          onclick: () => refreshComputeState(),
        }),
      ),
    );

    // Colab Live Compute Board
    const board = el(
      "div",
      { className: "colab-board" },
      el(
        "div",
        { className: "colab-board-head" },
        el(
          "span",
          { className: "ins-row-left" },
          el("span", { className: "status-dot", dataset: { tone: hasColabRunning ? "ok" : "idle" } }),
          el("span", { className: "colab-board-title", textContent: "Colab 实时调用" }),
        ),
        el("span", {
          className: "colab-probe-tag tabular",
          textContent: colab.probeSource === "live_cli" ? `实探 ${colab.probedAt ? relativeTime(colab.probedAt) : "就绪"}` : "本地账本",
        }),
      ),
    );

    if (activeLeases.length || liveSessions.length) {
      const seenLabels = new Set();
      for (const l of activeLeases.slice(0, 4)) {
        const gpuLabel = String(l.gpuType || "GPU").split(/[(\s]/)[0] || "GPU";
        const ownerText = [l.owner || "未署名", l.topic ? `课题 ${l.topic}` : null].filter(Boolean).join(" · ");
        const metaParts = [];
        if (l.budgetCapCU != null) metaParts.push(`≤${l.budgetCapCU} CU`);
        if (l.elapsedMinutes != null) metaParts.push(`${l.elapsedMinutes}m`);
        seenLabels.add(l.id);
        board.append(
          el(
            "div",
            { className: "colab-item", title: l.note || l.id },
            el(
              "div",
              { className: "colab-item-top" },
              el("span", { className: "colab-item-left" }, el("span", { className: "colab-badge running", textContent: gpuLabel }), el("span", { className: "colab-owner", textContent: ownerText })),
              el("span", { className: "colab-meta tabular", textContent: metaParts.join(" · ") || "运行中" }),
            ),
            l.note ? el("div", { className: "colab-note", textContent: l.note }) : null,
          ),
        );
      }
      for (const s of liveSessions.slice(0, 4)) {
        if (seenLabels.has(s.id)) continue;
        board.append(
          el(
            "div",
            { className: "colab-item", title: s.name || s.id },
            el(
              "div",
              { className: "colab-item-top" },
              el("span", { className: "colab-item-left" }, el("span", { className: "colab-badge running", textContent: s.gpuType || "GPU" }), el("span", { className: "colab-owner", textContent: s.name || s.id })),
              el("span", { className: "colab-meta tabular", textContent: s.status || "running" }),
            ),
          ),
        );
      }
    } else if (colabActive > 0) {
      board.append(
        el(
          "div",
          { className: "colab-item" },
          el(
            "div",
            { className: "colab-item-top" },
            el("span", { className: "colab-item-left" }, el("span", { className: "colab-badge running", textContent: "ACTIVE" }), el("span", { className: "colab-owner", textContent: `${colabActive} 台远端实例运行中` })),
            el("span", { className: "colab-meta tabular", textContent: `${usageRate.toFixed(2)} CU/h` }),
          ),
        ),
      );
    } else {
      board.append(el("div", { className: "colab-empty", textContent: "当前无云端卡运行（待编辑放行后并行发车）" }));
    }

    if (queuedPlans.length) {
      const qWrap = el("div", { className: "colab-queue" }, el("div", { className: "colab-queue-title", textContent: "待发车并行队列" }));
      for (const p of queuedPlans.slice(0, 3)) {
        const workersText = [
          p.cloudWorkers != null ? `${p.cloudWorkers}卡Colab` : null,
          p.localGpus != null && p.localGpus > 0 ? `GPU0` : null,
        ]
          .filter(Boolean)
          .join("+");
        const estText = [
          p.speedupFactor != null ? `${p.speedupFactor}×` : null,
          p.estimatedTotalCU != null ? `~${p.estimatedTotalCU} CU` : null,
        ]
          .filter(Boolean)
          .join(" · ");
        qWrap.append(
          el(
            "div",
            { className: "colab-plan-row", title: `${p.label} (${p.totalShards ?? "?"} 分片, 约 ${p.estimatedWallMinutes ?? "?"} 分钟)` },
            el("span", { className: "colab-plan-name", textContent: p.label }),
            el("span", { className: "colab-plan-meta tabular", textContent: [workersText, estText].filter(Boolean).join(" · ") }),
          ),
        );
      }
      board.append(qWrap);
    }

    if (!hasColabRunning && recentLeases.length) {
      const last = recentLeases[0];
      const gpuShort = String(last.gpuType || "GPU").split(/[(\s]/)[0] || "GPU";
      board.append(
        el("div", {
          className: "colab-recent",
          title: last.releaseNote || last.id,
          textContent: `最近核销：${last.owner || "—"} · ${gpuShort}${last.releasedAt ? ` · ${relativeTime(last.releasedAt)}` : ""}`,
        }),
      );
    }

    card.append(
      el("div", { className: "ins-divider" }),
      board,
      el("div", { className: "ins-divider" }),
      el(
        "div",
        { className: "ins-row", title: compute.gpu0?.note || "" },
        el("span", { className: "ins-row-left" }, el("span", { className: "status-dot", dataset: { tone: g0Leased ? "warn" : "ok" } }), el("span", { textContent: "GPU 0" })),
        el("span", { className: "tag", textContent: g0Leased ? compute.gpu0.owner || "占用" : "空闲" }),
      ),
      g1Locked
        ? el(
            "div",
            { className: "ins-row" },
            el("span", { className: "ins-row-left" }, el("span", { className: "status-dot", dataset: { tone: "danger" } }), el("span", { textContent: "GPU 1" })),
            el("span", { className: "tag", textContent: "永留同事 🔒" }),
          )
        : null,
    );
    body.append(
      el(
        "div",
        { className: "ins-section" },
        el("div", { className: "ins-sec-head" }, el("span", { textContent: "算力与资源" }), el("span", { className: "tabular", textContent: project.name })),
        card,
      ),
    );
  }

  // Section 2: Per-harness Quota Guard
  body.append(renderQuotaInspectorSection());

  // Section 3: Progress & Gate Health (mirrors Codex "侧边聊天")
  const health = state.app?.health;
  if (health) {
    const ev = health.evolve;
    const healthy = !ev || ev.lastStatus === "healthy";
    const card = el("div", { className: "ins-card" });
    card.append(
      el(
        "div",
        { className: "ins-row" },
        el("span", { className: "ins-row-left" }, el("span", { className: "status-dot", dataset: { tone: healthy ? "ok" : "warn" } }), el("span", { className: "ins-row-title", textContent: ev ? `${ev.encodedRulesCount} 规则 · ${ev.gateLocksCount} 实验锁` : "待体检" })),
        el("button", {
          type: "button",
          className: "text-btn",
          disabled: state.hygieneBusy,
          textContent: state.hygieneBusy ? "体检中…" : "体检",
          onclick: () => runHygieneCheck(),
        }),
      ),
    );
    for (const t of health.topics || []) {
      const pct = t.score != null && t.target != null && t.target > 0 ? Math.max(0, Math.min(100, (t.score / t.target) * 100)) : 0;
      card.append(
        el(
          "div",
          { className: "score-item" },
          el("div", { className: "ins-row" }, el("span", { className: "ins-row-title", textContent: t.name }), el("span", { className: "tabular tag", textContent: t.score != null ? `${t.score.toFixed(1)}/${t.target}` : "—" })),
          pct > 0 ? el("div", { className: "score-track" }, el("div", { className: "score-fill", style: `width:${pct.toFixed(1)}%` })) : null,
        ),
      );
    }
    body.append(
      el(
        "div",
        { className: "ins-section" },
        el("div", { className: "ins-sec-head" }, el("span", { textContent: "进度与门禁" })),
        card,
      ),
    );
  }

  // Section 3: Sources & Recent Rooms (mirrors Codex "来源")
  const srcSec = el("div", { className: "ins-section" });
  srcSec.append(el("div", { className: "ins-sec-head" }, el("span", { textContent: "活跃研讨与自治源" })));
  const recentRooms = (state.rooms || []).slice(0, 4);
  if (!recentRooms.length) {
    srcSec.append(el("div", { className: "tag", textContent: "暂无研讨记录" }));
  } else {
    for (const r of recentRooms) {
      srcSec.append(
        el(
          "button",
          {
            type: "button",
            className: "ins-link",
            onclick: () => {
              state.tab = "rooms";
              studioInstance?.setActive(false);
              openRoom(r.id);
              renderSidebar();
            },
          },
          el("span", { className: "ins-row-title", textContent: r.title }),
          el("span", { className: "tag", textContent: r.closed ? "结束" : "进行中" }),
        ),
      );
    }
  }
  const att = state.app?.attention;
  if (att) {
    srcSec.append(
      el(
        "div",
        { className: "ins-row", style: "padding:4px 8px 0" },
        el("span", { className: "tag", textContent: `自治事件 ${att.pendingCount || 0} 条` }),
        el("span", { className: "tag", textContent: att.updatedAt ? relativeTime(att.updatedAt) : "实时" }),
      ),
    );
  }
  body.append(srcSec);
}

function renderTopbar() {
  syncShell();
  const project = state.app?.project;
  const program = state.app?.program;
  $("project-name").textContent = project ? project.name : "打开项目";
  $("tabs").hidden = !project;

  const wsTitle = $("ws-title");
  if (wsTitle) {
    if (!project) wsTitle.textContent = "Byte";
    else if (state.tab === "overview") wsTitle.textContent = `${project.name} · 像素实验室`;
    else if (state.tab === "rooms") wsTitle.textContent = state.room?.title || "多对话研讨";
    else wsTitle.textContent = `${project.name} · 项目待办`;
  }

  const dot = $("status-dot");
  const text = $("status-text");
  const cfgBtn = $("config-btn");
  const statusPill = $("status-pill");
  const up = state.app?.appUpdate;
  const hasUpdate = up?.appStatus === "update_available" || up?.skillsStatus === "update_available";
  const oldUpDot = statusPill?.querySelector(".update-dot");
  if (oldUpDot) oldUpDot.remove();
  if (hasUpdate && statusPill) {
    statusPill.title = "检测到 Byte 新版本可用";
    statusPill.append(el("span", { className: "update-dot", "aria-label": "有可用更新" }));
  } else if (statusPill) {
    statusPill.removeAttribute("title");
  }

  if (!project) {
    dot.dataset.tone = "muted";
    text.textContent = "未打开项目";
    cfgBtn.disabled = true;
  } else if (program?.status === "invalid") {
    dot.dataset.tone = "danger";
    text.textContent = "配置无效";
    cfgBtn.disabled = !state.app?.mcp?.configPath;
  } else if (program?.status === "none") {
    dot.dataset.tone = "warn";
    text.textContent = "未登记";
    cfgBtn.disabled = !state.app?.mcp?.configPath;
  } else if (program?.status === "paused") {
    dot.dataset.tone = "warn";
    text.textContent = "已暂停";
    cfgBtn.disabled = !state.app?.mcp?.configPath;
  } else {
    dot.dataset.tone = "ok";
    text.textContent = "运行中";
    cfgBtn.disabled = !state.app?.mcp?.configPath;
  }

  for (const btn of $("tabs").querySelectorAll(".seg-btn")) {
    btn.classList.toggle("active", btn.dataset.tab === state.tab);
  }

  const attBtn = $("attention-btn");
  const attDot = $("attention-dot");
  const attText = $("attention-text");
  const att = state.app?.attention;
  if (attBtn) {
    if (!project || !att) {
      attBtn.hidden = true;
      state.attentionOpen = false;
    } else {
      attBtn.hidden = false;
      const pending = att.pendingCount || 0;
      const hasInfraP0 = (att.items || []).some((it) => !it.acked && it.severity === "P0" && it.source === "watchdog");
      attBtn.classList.toggle("has-pending", false);
      attBtn.classList.toggle("has-p0", hasInfraP0);
      if (attDot) attDot.dataset.tone = hasInfraP0 ? "danger" : "ok";
      if (attText) attText.textContent = hasInfraP0 ? `异常 ${pending}` : "全自动";
    }
  }
  renderAttentionPopover();

  const unhandled = program?.overview?.unhandled ?? 0;
  const ovCount = $("count-overview");
  ovCount.textContent = unhandled > 0 ? String(unhandled) : "";
  ovCount.hidden = unhandled <= 0;

  const activeTodos = state.todos?.counts?.active ?? 0;
  const tdCount = $("count-todos");
  tdCount.textContent = activeTodos > 0 ? String(activeTodos) : "";
  tdCount.hidden = activeTodos <= 0;

  renderSidebar();
  renderInspector();
}

async function fetchDoc(path, sha) {
  const existing = state.docCache.get(path);
  if (existing && !existing.error && existing.sha256 === sha && !existing.loading) return;
  state.docCache.set(path, { sha256: sha, text: "", loading: true, error: null });
  try {
    const q = new URLSearchParams({ path, ...(sha ? { sha } : {}) });
    const data = await api(`/api/doc?${q.toString()}`);
    state.docCache.set(path, { sha256: data.sha256, text: data.text, loading: false, error: null });
  } catch (err) {
    state.docCache.set(path, { sha256: sha, text: "", loading: false, error: err.message });
  }
  if (state.tab === "overview") renderOverview();
}

function renderDocBox(docMeta) {
  if (!docMeta?.path) return el("div", { className: "empty-note", textContent: "暂无文档记录" });
  const entry = state.docCache.get(docMeta.path);
  if (!entry || entry.loading) {
    return el("div", { className: "doc-box", textContent: "加载中…" });
  }
  if (entry.error) {
    return el("div", { className: "doc-box", textContent: entry.error });
  }
  return el("div", { className: "doc-box" }, renderMarkdown(entry.text));
}

function renderOverview() {
  const main = $("main");
  const prevScroll = window.scrollY;
  main.replaceChildren();
  const wrap = el("div", { className: "wrap" });
  const program = state.app?.program;
  const ov = program?.overview;

  if (!ov) {
    const msg =
      program?.status === "invalid"
        ? program.warning || "program.json 格式无效，无法读取课题线概览。"
        : "当前项目未登记 .byte-os/program.json，暂无课题线概览。";
    wrap.append(el("div", { className: "empty-note", textContent: msg }));
    main.append(wrap);
    return;
  }

  const statusText =
    program.status === "active"
      ? "运行中"
      : program.status === "paused"
        ? "已暂停"
        : program.status === "complete"
          ? "已完成"
          : program.status;
  const metaPills = [
    el(
      "span",
      { className: `meta-pill${program.status === "active" ? " ok" : ""}` },
      el("span", { className: "hud-dot", dataset: { tone: program.status === "active" ? "ok" : "warn" } }),
      statusText,
    ),
    ov.leadTitle ? el("span", { className: "meta-pill", textContent: ov.leadTitle }) : null,
    ov.computePolicy ? el("span", { className: "meta-pill", textContent: ov.computePolicy }) : null,
  ].filter(Boolean);
  wrap.append(
    el(
      "div",
      { className: "ov-head" },
      el(
        "div",
        { className: "ov-head-main" },
        el("h1", { className: "ov-objective", title: ov.objective, textContent: ov.objective || "未填写目标" }),
        metaPills.length ? el("div", { className: "ov-meta-row" }, metaPills) : null,
      ),
      el(
        "div",
        { className: "ov-head-actions" },
        el("button", {
          type: "button",
          className: `pill-btn${state.studioCollapsed ? "" : " active"}`,
          textContent: state.studioCollapsed ? "展开工作室" : "收起工作室",
          onclick: () => {
            state.studioCollapsed = !state.studioCollapsed;
            try {
              localStorage.setItem("byte.studioCollapsed", state.studioCollapsed ? "1" : "0");
            } catch {}
            if (studioInstance) studioInstance.setActive(!state.studioCollapsed);
            renderOverview();
          },
        }),
        el("button", {
          type: "button",
          className: "pill-btn",
          textContent: "＋ 研讨",
          disabled: state.locked,
          onclick: () => openNewRoomWithDraft({}),
        }),
      ),
    ),
  );

  // Persistent 2D mini-game studio (collapsible, pauses rAF when hidden)
  if (!state.studioCollapsed) {
    const studio = ensureStudio();
    wrap.append(studio.rootEl);
    syncStudio();
    studio.setActive(true);
  } else if (studioInstance) {
    studioInstance.setActive(false);
  }

  // Compact optional HUD strip: compute lease + health/progress
  const compute = state.app?.compute;
  const health = state.app?.health;
  if (compute || health) {
    const strip = el("div", { className: "hud-strip" });

    if (compute) {
      const colabCU = compute.colab?.balanceCU;
      const colabActive = compute.colab?.activeAssignments || 0;
      const gpu0Leased = compute.gpu0?.status === "leased";
      const gpu1Locked = compute.gpu1?.status === "reserved_colleague_forbidden";

      const cCard = el(
        "div",
        { className: "hud-card" },
        el(
          "button",
          {
            type: "button",
            className: "hud-trigger",
            onclick: () => {
              state.showComputeDetail = !state.showComputeDetail;
              renderOverview();
            },
          },
          el(
            "div",
            { className: "hud-main" },
            el("span", { className: "hud-label", textContent: "算力状态" }),
            el(
              "div",
              { className: "hud-hero tabular" },
              el("span", {
                className: "hud-kpi",
                textContent: colabCU != null ? `${colabCU.toFixed(1)} CU` : gpu0Leased ? "GPU 0" : "就绪",
              }),
              el("span", {
                className: "hud-kpi-sub",
                textContent: colabActive > 0 ? `${colabActive} 卡活跃` : "Colab 余额",
              }),
            ),
            el(
              "div",
              { className: "hud-values tabular" },
              el(
                "span",
                { className: "hud-chip" },
                el("span", { className: "hud-dot", dataset: { tone: gpu0Leased ? "warn" : "ok" } }),
                `GPU 0 ${gpu0Leased ? compute.gpu0.owner || "占用" : "空闲"}`,
              ),
              gpu1Locked
                ? el(
                    "span",
                    { className: "hud-chip" },
                    el("span", { className: "hud-dot", dataset: { tone: "danger" } }),
                    "GPU 1 锁定",
                  )
                : null,
            ),
          ),
          el("span", { className: "tag", textContent: state.showComputeDetail ? "▾" : "▸" }),
        ),
      );
      if (state.showComputeDetail) {
        const det = el("div", { className: "hud-detail" });
        const leases = compute.colab?.activeLeases || [];
        const sessions = compute.colab?.liveSessions || [];
        const plans = compute.colab?.queuedPlans || [];
        if (leases.length) {
          for (const l of leases) {
            det.append(
              el(
                "div",
                { className: "hud-row" },
                el("span", { className: "hud-row-title", textContent: `${l.id} (${l.gpuType || "GPU"})` }),
                el("span", { className: "tabular", textContent: l.owner || "—" }),
              ),
            );
          }
        } else if (sessions.length) {
          for (const s of sessions) {
            det.append(
              el(
                "div",
                { className: "hud-row" },
                el("span", { className: "hud-row-title", textContent: `${s.name || s.id} (${s.gpuType || "GPU"})` }),
                el("span", { className: "tabular", textContent: s.status || "running" }),
              ),
            );
          }
        } else {
          det.append(el("div", { textContent: `当前无活跃 Colab 租约（速率 ${Number(compute.colab?.usageRatePerHr || 0).toFixed(2)} CU/h）。` }));
        }
        for (const p of plans.slice(0, 2)) {
          det.append(
            el(
              "div",
              { className: "hud-row" },
              el("span", { className: "hud-row-title", textContent: `待发车：${p.label}` }),
              el("span", { className: "tabular", textContent: `${p.cloudWorkers ?? "?"}卡+${p.localGpus ?? 0}卡 · ~${p.estimatedTotalCU ?? "?"} CU` }),
            ),
          );
        }
        if (compute.gpu0) {
          det.append(
            el(
              "div",
              { className: "hud-row" },
              el("span", { className: "hud-row-title", textContent: `GPU 0 · ${compute.gpu0.status}` }),
              el("span", { textContent: compute.gpu0.owner || "空闲" }),
            ),
          );
        }
        cCard.append(det);
      }
      strip.append(cCard);
    }

    if (health) {
      const ev = health.evolve;
      const healthy = !ev || ev.lastStatus === "healthy";
      const hCard = el(
        "div",
        { className: "hud-card" },
        el(
          "button",
          {
            type: "button",
            className: "hud-trigger",
            onclick: () => {
              state.showHealthDetail = !state.showHealthDetail;
              renderOverview();
            },
          },
          el(
            "div",
            { className: "hud-main" },
            el("span", { className: "hud-label", textContent: "门禁与进度" }),
            el(
              "div",
              { className: "hud-hero tabular" },
              el("span", {
                className: "hud-kpi",
                textContent: ev ? `${ev.encodedRulesCount} / ${ev.gateLocksCount}` : "待体检",
              }),
              el("span", {
                className: "hud-kpi-sub",
                textContent: ev ? "编码规则 / 实验锁" : "",
              }),
            ),
            el(
              "div",
              { className: "hud-values tabular" },
              el(
                "span",
                { className: "hud-chip" },
                el("span", { className: "hud-dot", dataset: { tone: healthy ? "ok" : "warn" } }),
                ev ? (healthy ? "门禁健康" : ev.lastStatus) : "未体检",
              ),
              health.topics?.length
                ? el("span", {
                    className: "hud-chip",
                    textContent: `${health.topics.length} 课题追踪`,
                  })
                : null,
            ),
          ),
          el("span", { className: "tag", textContent: state.showHealthDetail ? "▾" : "▸" }),
        ),
      );
      if (state.showHealthDetail) {
        const det = el("div", { className: "hud-detail" });
        for (const t of health.topics || []) {
          const pct =
            t.score != null && t.target != null && t.target > 0
              ? Math.max(0, Math.min(100, (t.score / t.target) * 100))
              : 0;
          det.append(
            el(
              "div",
              { className: "score-item" },
              el(
                "div",
                { className: "hud-row" },
                el("span", { className: "hud-row-title", textContent: t.name }),
                el("span", {
                  className: "tabular",
                  textContent:
                    t.score != null && t.target != null
                      ? `${t.score.toFixed(1)} / ${t.target.toFixed(0)}`
                      : t.version || "—",
                }),
              ),
              pct > 0 ? el("div", { className: "score-track" }, el("div", { className: "score-fill", style: `width:${pct.toFixed(1)}%` })) : null,
            ),
          );
        }
        det.append(
          el(
            "div",
            { className: "hud-row" },
            el("span", {
              textContent: ev?.lastPulseAt ? `上次体检：${relativeTime(ev.lastPulseAt)}` : "尚未执行体检脉冲",
            }),
            el("button", {
              type: "button",
              className: "text-btn",
              disabled: state.hygieneBusy,
              textContent: state.hygieneBusy ? "体检中…" : "一键体检",
              onclick: (e) => {
                e.stopPropagation();
                runHygieneCheck();
              },
            }),
          ),
        );
        hCard.append(det);
      }
      strip.append(hCard);
    }

    wrap.append(strip);
  }

  wrap.append(el("div", { className: "section-label", textContent: "课题线" }));
  const list = el("div", { className: "flat-list" });

  // Lead row
  if (ov.lead) {
    const leadMember = (state.app?.members || []).find((m) => m.id === ov.lead);
    const leadLabel = ov.leadTitle || leadMember?.label || "总控";
    list.append(
      el(
        "div",
        { className: "flat-row", dataset: { lead: "true", harness: ov.lead.startsWith("codex:") ? "codex" : "antigravity" } },
        el(
          "div",
          { className: "lane-trigger" },
          el(
            "div",
            { className: "lane-left" },
            el("span", { className: "lane-avatar", dataset: { tone: "lead" }, textContent: "控" }),
            el("span", { className: "lane-title", textContent: leadLabel }),
            el("span", { className: "tag role", textContent: "总控" }),
            el("span", { className: "tag", textContent: harnessLabel(ov.lead) }),
          ),
          el(
            "div",
            { className: "lane-right" },
            leadMember?.updatedAt
              ? el("span", { className: "lane-time tabular", textContent: relativeTime(leadMember.updatedAt) })
              : null,
          ),
        ),
      ),
    );
  }

  // Active lanes
  const latestIso = (...isos) => {
    let best = null;
    let bestTs = -1;
    for (const v of isos) {
      if (!v) continue;
      const ts = Date.parse(v);
      if (Number.isFinite(ts) && ts > bestTs) {
        bestTs = ts;
        best = v;
      }
    }
    return best;
  };
  for (const lane of ov.lanes || []) {
    const expanded = state.expandedLanes.has(lane.id);
    const unhandled = (lane.events || []).filter((e) => e.state !== "handled");
    const hasConflict = unhandled.some((e) => e.state === "conflict");
    const sortedEvents = [...unhandled].sort((a, b) => b.id.localeCompare(a.id));
    const showAll = state.showAllEvents.has(lane.id);
    const visibleEvents = showAll ? sortedEvents : sortedEvents.slice(0, 5);
    const laneMember = (state.app?.members || []).find((m) => m.id === lane.owner) || null;
    const effectiveUpdatedAt = latestIso(lane.current?.updatedAt, laneMember?.updatedAt);
    const docTs = lane.current?.updatedAt ? Date.parse(lane.current.updatedAt) : NaN;
    const sesTs = laneMember?.updatedAt ? Date.parse(laneMember.updatedAt) : NaN;
    const docStale =
      Number.isFinite(sesTs) &&
      (!Number.isFinite(docTs) || sesTs - docTs > 30 * 60 * 1000);

    const laneHarness = lane.owner?.startsWith("codex:") ? "codex" : "antigravity";
    const row = el(
      "div",
      {
        className: `flat-row${state.highlightLaneId === lane.id ? " lane-row-highlight" : ""}`,
        dataset: { laneId: lane.id, harness: laneHarness },
      },
      el(
        "button",
        {
          type: "button",
          className: "lane-trigger",
          onclick: () => {
            if (expanded) {
              state.expandedLanes.delete(lane.id);
            } else {
              state.expandedLanes.add(lane.id);
              if (lane.current?.path) fetchDoc(lane.current.path, lane.current.sha256);
            }
            renderOverview();
          },
        },
        el(
          "div",
          { className: "lane-left" },
          el("span", {
            className: "lane-avatar",
            dataset: { tone: laneHarness },
            textContent: (lane.title || "线").slice(0, 1),
          }),
          el("span", { className: "lane-title", textContent: lane.title }),
          el("span", { className: "tag", textContent: harnessLabel(lane.owner) }),
        ),
        el(
          "div",
          { className: "lane-right" },
          unhandled.length > 0
            ? el("span", {
                className: `pill tabular${hasConflict ? " danger" : " warn"}`,
                textContent: `${unhandled.length} 未处理`,
              })
            : el("span", { className: "pill muted", textContent: "已清空" }),
          docStale
            ? el("span", {
                className: "tag",
                title: `会话活跃于 ${relativeTime(laneMember.updatedAt)}，但 current.md 停留在 ${lane.current?.updatedAt ? relativeTime(lane.current.updatedAt) : "未建档"}`,
                textContent: "文档待同步",
              })
            : null,
          effectiveUpdatedAt
            ? el("span", { className: "lane-time tabular", textContent: relativeTime(effectiveUpdatedAt) })
            : el("span", { className: "lane-time", textContent: "无进展" }),
        ),
      ),
    );

    if (expanded) {
      const panel = el("div", { className: "lane-panel" });
      if (lane.current?.path) {
        panel.append(
          el(
            "div",
            {},
            el(
              "div",
              { className: "sub-block-head" },
              el("span", { textContent: "当前进展 · current.md" }),
              lane.current.updatedAt
                ? el("span", { className: "tabular", textContent: relativeTime(lane.current.updatedAt) })
                : null,
            ),
            renderDocBox(lane.current),
          ),
        );
      } else {
        panel.append(
          el("div", {
            className: "empty-note",
            textContent: lane.claim === "invalid" ? "该线交接链无效或未就绪，暂无进展文档。" : "暂无 current.md 进展文档。",
          }),
        );
      }

      if (sortedEvents.length) {
        const evWrap = el("div", {});
        evWrap.append(
          el("div", { className: "sub-block-head" }, el("span", { textContent: `未处理事件 (${sortedEvents.length})` })),
        );
        const evList = el("div", { className: "event-list" });
        for (const ev of visibleEvents) {
          const evKey = `${lane.id}:${ev.id}`;
          const evOpen = state.expandedEvents.has(evKey);
          const evRow = el(
            "div",
            { className: "event-row" },
            el(
              "button",
              {
                type: "button",
                className: "event-btn",
                onclick: () => {
                  if (evOpen) {
                    state.expandedEvents.delete(evKey);
                  } else {
                    state.expandedEvents.add(evKey);
                    if (ev.path && ev.sha256) fetchDoc(ev.path, ev.sha256);
                  }
                  renderOverview();
                },
              },
              el("span", { className: "event-id", textContent: ev.id }),
              el("span", {
                className: `event-state${ev.state === "conflict" ? " conflict" : ""}`,
                textContent: ev.state === "conflict" ? "冲突" : "待处理",
              }),
            ),
          );
          if (evOpen) {
            evRow.append(
              el("div", { className: "event-doc" }, ev.sha256 ? renderDocBox(ev) : el("div", { className: "empty-note", textContent: "冲突事件无法预览。" })),
            );
          }
          evList.append(evRow);
        }
        evWrap.append(evList);
        if (sortedEvents.length > 5) {
          evWrap.append(
            el("button", {
              type: "button",
              className: "fold-btn",
              textContent: showAll ? "收起事件" : `显示全部 ${sortedEvents.length}`,
              onclick: () => {
                if (showAll) state.showAllEvents.delete(lane.id);
                else state.showAllEvents.add(lane.id);
                renderOverview();
              },
            }),
          );
        }
        panel.append(evWrap);
      }
      row.append(panel);
    }
    list.append(row);
  }
  wrap.append(list);

  // Paused lanes
  const paused = ov.pausedLanes || [];
  if (paused.length) {
    const fold = el("div", { className: "fold-wrap" });
    fold.append(
      el("button", {
        type: "button",
        className: "fold-btn",
        textContent: `${state.showPaused ? "▾" : "▸"} 已暂停 ${paused.length}`,
        onclick: () => {
          state.showPaused = !state.showPaused;
          renderOverview();
        },
      }),
    );
    if (state.showPaused) {
      const pList = el("div", { className: "flat-list" });
      for (const pl of paused) {
        const key = `paused:${pl.id}`;
        const expanded = state.expandedLanes.has(key);
        const modeText = pl.mode === "on_demand" ? "按需" : "已暂停";
        const pRow = el(
          "div",
          { className: "flat-row" },
          el(
            "button",
            {
              type: "button",
              className: "lane-trigger",
              onclick: () => {
                if (!pl.current?.path) return;
                if (expanded) {
                  state.expandedLanes.delete(key);
                } else {
                  state.expandedLanes.add(key);
                  fetchDoc(pl.current.path, pl.current.sha256);
                }
                renderOverview();
              },
            },
            el(
              "div",
              { className: "lane-left" },
              el("span", { className: "lane-title", textContent: pl.title || pl.id }),
              el("span", { className: "tag", textContent: harnessLabel(pl.owner) }),
            ),
            el(
              "div",
              { className: "lane-right" },
              el("span", { className: "pill muted", textContent: modeText }),
              pl.current?.updatedAt
                ? el("span", { className: "lane-time tabular", textContent: relativeTime(pl.current.updatedAt) })
                : null,
            ),
          ),
        );
        if (expanded && pl.current?.path) {
          pRow.append(el("div", { className: "lane-panel" }, renderDocBox(pl.current)));
        }
        pList.append(pRow);
      }
      fold.append(pList);
    }
    wrap.append(fold);
  }

  main.append(wrap);
  window.scrollTo(0, prevScroll);
}

function renderRooms({ stickBottom = false } = {}) {
  const main = $("main");
  const prevStream = main.querySelector(".msg-stream");
  const prevInput = main.querySelector(".composer textarea");
  const hadFocus = prevInput && document.activeElement === prevInput;
  const selStart = hadFocus ? prevInput.selectionStart : null;
  const selEnd = hadFocus ? prevInput.selectionEnd : null;
  const nearBottom = prevStream
    ? prevStream.scrollHeight - prevStream.scrollTop - prevStream.clientHeight < 64
    : true;

  main.replaceChildren();
  const layout = el("div", { className: "rooms-layout", dataset: { mobile: state.mobilePane } });
  const side = el("aside", { className: "rooms-side" });
  const canCreate = !state.locked && state.people.filter((p) => !p.paused).length >= 2;
  side.append(
    el(
      "div",
      { className: "rooms-side-head" },
      el("span", { className: "rooms-side-title", textContent: "房间" }),
      el("button", {
        type: "button",
        className: "text-btn",
        textContent: "＋ 新建",
        disabled: !canCreate,
        onclick: () => {
          state.roomMode = "new";
          state.mobilePane = "detail";
          renderRooms();
        },
      }),
    ),
  );

  const list = el("div", { className: "room-list" });
  if (!state.rooms.length) {
    list.append(el("div", { className: "empty-note", textContent: "暂无研讨" }));
  } else {
    for (const r of state.rooms) {
      const roomTs = r.lastAt || r.created;
      const shortTs = formatShortBeijingTime(roomTs);
      list.append(
        el(
          "button",
          {
            type: "button",
            className: `room-item${state.activeRoomId === r.id && state.roomMode !== "new" ? " active" : ""}`,
            title: shortTs ? `${r.title} · ${formatFullBeijingTime(roomTs)}` : r.title,
            onclick: () => openRoom(r.id),
          },
          el(
            "div",
            { className: "room-item-main" },
            el(
              "div",
              { className: "room-item-top" },
              el("span", { className: "room-item-name", textContent: r.title }),
              r.closed ? el("span", { className: "room-item-tag", textContent: "结束" }) : null,
            ),
            shortTs ? el("span", { className: "room-item-time tabular", textContent: shortTs }) : null,
          ),
        ),
      );
    }
  }
  side.append(list);

  const pane = el("section", { className: "rooms-main" });

  if (state.roomMode === "new") {
    const activePeople = state.people.filter((p) => !p.paused);
    const draft = state.roomDraft;
    state.roomDraft = null;
    const defaultIds = draft?.members?.length ? draft.members : activePeople.slice(0, 2).map((p) => p.id);
    const chosen = new Set(defaultIds);
    const titleInput = el("input", {
      type: "text",
      className: "input",
      placeholder: "研讨主题",
      value: draft?.title || "",
      maxLength: 96,
      required: true,
    });
    const templates = [
      { label: "门禁复核", title: "门禁分歧与证据复核" },
      { label: "路线复盘", title: "阶段路线复盘与换向" },
      { label: "接口对齐", title: "跨线接口与共享底座对齐" },
    ];
    const templateRow = el(
      "div",
      { className: "template-chips" },
      ...templates.map((tpl) =>
        el("button", {
          type: "button",
          className: "template-chip",
          textContent: tpl.label,
          onclick: () => {
            titleInput.value = tpl.title;
            titleInput.focus();
          },
        }),
      ),
    );
    const chips = el("div", { className: "member-checks" });
    for (const p of state.people) {
      const box = el("input", {
        type: "checkbox",
        checked: chosen.has(p.id),
        disabled: !!p.paused,
        onchange: () => {
          if (box.checked) chosen.add(p.id);
          else chosen.delete(p.id);
        },
      });
      chips.append(
        el(
          "label",
          { className: `check-chip${p.paused ? " disabled" : ""}` },
          box,
          p.label,
          el("span", { className: "tag", textContent: harnessLabel(p.id) }),
        ),
      );
    }
    const errLine = el("div", { className: "err-line", hidden: true });
    const submitBtn = el("button", { type: "submit", className: "primary-btn", textContent: "创建", disabled: state.locked });
    const form = el(
      "form",
      {
        className: "inline-form",
        onsubmit: async (e) => {
          e.preventDefault();
          const title = titleInput.value.trim();
          const members = [...chosen];
          if (!title) {
            errLine.textContent = "请输入主题";
            errLine.hidden = false;
            return;
          }
          if (members.length < 2) {
            errLine.textContent = "至少选择两名成员";
            errLine.hidden = false;
            return;
          }
          errLine.hidden = true;
          submitBtn.disabled = true;
          try {
            const res = await submitIdempotent("create", { title, members });
            await loadRooms();
            await openRoom(res.roomId);
          } catch (err) {
            submitBtn.disabled = false;
            errLine.textContent = err.message;
            errLine.hidden = false;
          }
        },
      },
      el("h3", { textContent: "新建研讨" }),
      el("div", {}, el("label", { className: "field-label", textContent: "主题" }), titleInput, templateRow),
      el("div", {}, el("span", { className: "field-label", textContent: "成员" }), chips),
      errLine,
      el(
        "div",
        { className: "form-actions" },
        el("button", {
          type: "button",
          className: "ghost-btn",
          textContent: "取消",
          onclick: () => {
            state.roomMode = "view";
            state.mobilePane = state.room ? "detail" : "list";
            renderRooms();
          },
        }),
        submitBtn,
      ),
    );
    pane.append(form);
    layout.append(pane);
    main.append(layout);
    titleInput.focus();
    return;
  }

  if (state.roomMode === "close" && state.room) {
    const summaryInput = el("textarea", {
      className: "textarea",
      placeholder: "记录结论、分歧或关键证据编号",
      maxLength: 2000,
      required: true,
    });
    const errLine = el("div", { className: "err-line", hidden: true });
    const saveBtn = el("button", { type: "submit", className: "primary-btn", textContent: "保存并结束" });
    pane.append(
      el(
        "form",
        {
          className: "inline-form",
          onsubmit: async (e) => {
            e.preventDefault();
            const summary = summaryInput.value.trim();
            if (!summary) {
              errLine.textContent = "请填写纪要";
              errLine.hidden = false;
              return;
            }
            saveBtn.disabled = true;
            try {
              await submitIdempotent("close", { roomId: state.room.id, summary });
              await loadRooms();
              await openRoom(state.room.id);
            } catch (err) {
              saveBtn.disabled = false;
              errLine.textContent = err.message;
              errLine.hidden = false;
            }
          },
        },
        el("h3", { textContent: `结束研讨 · ${state.room.title}` }),
        summaryInput,
        errLine,
        el(
          "div",
          { className: "form-actions" },
          el("button", {
            type: "button",
            className: "ghost-btn",
            textContent: "取消",
            onclick: () => {
              state.roomMode = "view";
              renderRooms();
            },
          }),
          saveBtn,
        ),
      ),
    );
    layout.append(pane);
    main.append(layout);
    summaryInput.focus();
    return;
  }

  if (!state.room) {
    pane.append(
      el("div", {
        className: "empty-note",
        textContent: state.locked ? "项目暂停或未登记，研讨室只读。" : "选择或新建一个研讨房间。",
      }),
    );
    layout.append(pane);
    main.append(layout);
    return;
  }

  const room = state.room;
  const writable = !room.closed && !state.locked;

  pane.append(
    el(
      "div",
      { className: "room-head" },
      el(
        "div",
        { className: "room-head-left" },
        el("button", {
          type: "button",
          className: "ghost-btn room-back",
          textContent: "← 列表",
          onclick: () => {
            state.mobilePane = "list";
            renderRooms();
          },
        }),
        el(
          "div",
          { className: "room-head-text" },
          el("h2", { className: "room-title", textContent: room.title }),
          room.created
            ? el("div", {
                className: "room-time-meta tabular",
                textContent: [
                  `创建 ${formatTime(room.created)}`,
                  room.closed
                    ? `结束 ${formatTime(room.closed)}`
                    : room.lastAt && room.lastAt !== room.created
                      ? `最近发言 ${formatTime(room.lastAt)}`
                      : "",
                ]
                  .filter(Boolean)
                  .join(" · "),
                title: formatFullBeijingTime(room.lastAt || room.created),
              })
            : null,
        ),
      ),
      writable
        ? el("button", {
            type: "button",
            className: "text-btn muted",
            textContent: "结束",
            onclick: () => {
              state.roomMode = "close";
              renderRooms();
            },
          })
        : el("span", { className: "tag", textContent: "只读" }),
    ),
  );

  const stream = el("div", { className: "msg-stream" });
  if (state.after > 0) {
    stream.append(
      el("button", {
        type: "button",
        className: "ghost-btn",
        textContent: "加载更早消息",
        onclick: loadOlderMessages,
      }),
    );
  }
  if (!state.messages.length) {
    stream.append(el("div", { className: "empty-note", textContent: "还没有发言。" }));
  } else {
    for (const m of state.messages) {
      const isOp = m.actor === "operator";
      const node = el(
        "article",
        { className: `msg ${isOp ? "operator" : "agent"}`, dataset: { seq: m.seq } },
        el(
          "div",
          { className: "msg-meta" },
          el("span", { className: "msg-author", textContent: memberLabel(m.actor) }),
          el("span", {
            className: "tabular",
            textContent: `#${m.seq} · ${formatTime(m.at)}`,
            title: formatFullBeijingTime(m.at),
          }),
        ),
        m.replyTo
          ? el("div", { className: "msg-ref", textContent: `回复 #${m.replyTo}` })
          : m.mention
            ? el("div", { className: "msg-ref", textContent: `@${memberLabel(m.mention)}` })
            : null,
        el("div", { className: "msg-body", textContent: m.text }),
      );

      if (m.delivery) {
        const [summary, tone] = receiptSummary(m.delivery);
        const line = el(
          "div",
          { className: "receipt-line" },
          el("span", { className: "receipt-label", dataset: { tone }, textContent: summary }),
        );
        if (writable && m.delivery.reply && !m.delivery.reviewed) {
          const btn = el("button", {
            type: "button",
            className: "text-btn",
            textContent: "核对",
            onclick: async () => {
              btn.disabled = true;
              try {
                await submitIdempotent("review", { roomId: room.id, seq: m.seq });
                await loadRoom(room.id, { preserveScroll: true });
              } catch (err) {
                btn.disabled = false;
                toast(err.message);
              }
            },
          });
          line.append(btn);
        }
        if (m.delivery.reviewed) {
          const key = `${room.id}:${m.seq}`;
          const done = state.promoted.has(key);
          const btn = el("button", {
            type: "button",
            className: `text-btn${done ? " muted" : ""}`,
            disabled: done,
            textContent: done ? "已转待办" : "转待办",
            onclick: async () => {
              if (btn.disabled) return;
              btn.disabled = true;
              const excerpt = m.text.replace(/\s+/g, " ").trim();
              try {
                const data = await api("/api/todos", {
                  method: "POST",
                  body: JSON.stringify({
                    action: "add",
                    revision: state.todos.revision,
                    value: {
                      title: `[${room.title}] ${excerpt.slice(0, 72)}`,
                      priority: "P1",
                      group: "研讨",
                      note: `roomId=${room.id} #${m.seq}（回复 #${m.delivery.reply}）：${excerpt.slice(0, 240)}`,
                    },
                  }),
                });
                state.promoted.add(key);
                state.todos = data;
                btn.textContent = "已转待办";
                btn.classList.add("muted");
                renderTopbar();
                toast("已加入待办");
              } catch (err) {
                btn.disabled = false;
                toast(err.message);
              }
            },
          });
          line.append(btn);
        }
        node.append(line);
      }
      stream.append(node);
    }
  }
  pane.append(stream);

  if (room.closed && room.summary) {
    pane.append(
      el(
        "div",
        { className: "summary-box" },
        el("div", { className: "summary-label", textContent: "纪要（只读）" }),
        el("p", { className: "summary-text", textContent: room.summary }),
      ),
    );
  } else if (writable) {
    const activeMembers = room.members.filter(
      (m) => !state.people.find((p) => p.id === m.id)?.paused,
    );
    if (state.draft.mention && !activeMembers.some((m) => m.id === state.draft.mention)) {
      state.draft.mention = "";
      state.draft.wake = false;
    }

    const input = el("textarea", {
      placeholder: "输入内容（⌘↵ 发送）",
      maxLength: 3000,
      value: state.draft.text,
    });
    input.value = state.draft.text;

    const sel = el(
      "select",
      { className: "select", "aria-label": "点名成员" },
      el("option", { value: "", textContent: "@ 不点名" }),
      activeMembers.map((m) => el("option", { value: m.id, textContent: `@ ${m.label}` })),
    );
    sel.value = state.draft.mention;

    const wakeBox = el("input", { type: "checkbox", checked: state.draft.wake });
    const wakeLabel = el("label", { className: "wake-check", hidden: !state.draft.mention }, wakeBox, "唤醒");
    const wakeHint = el("span", { className: "wake-hint" });
    const errLine = el("div", { className: "err-line", hidden: !state.composerError, textContent: state.composerError });
    const sendBtn = el("button", { type: "button", className: "primary-btn", textContent: "发送" });

    const syncWake = () => {
      wakeLabel.hidden = !state.draft.mention;
      if (!state.draft.mention) wakeBox.checked = false;
      wakeHint.textContent = wakeHintFor(state.draft.mention, state.draft.wake);
    };
    syncWake();

    sel.addEventListener("change", () => {
      state.draft.mention = sel.value;
      if (!sel.value) state.draft.wake = false;
      syncWake();
    });
    wakeBox.addEventListener("change", () => {
      state.draft.wake = wakeBox.checked;
      syncWake();
    });
    input.addEventListener("input", () => {
      state.draft.text = input.value;
    });

    const send = async () => {
      const text = input.value.trim();
      if (!text || sendBtn.disabled) return;
      state.draft.text = input.value;
      state.composerError = "";
      errLine.hidden = true;
      sendBtn.disabled = true;
      const payload = {
        roomId: room.id,
        text,
        mention: state.draft.mention || null,
        ...(state.draft.mention && state.draft.wake ? { wake: true } : {}),
      };
      try {
        await submitIdempotent("post", payload);
        state.draft = { text: "", mention: "", wake: false };
        await loadRoom(room.id, { stickBottom: true });
        await loadRooms();
      } catch (err) {
        sendBtn.disabled = false;
        state.composerError = err.message;
        errLine.textContent = err.message;
        errLine.hidden = false;
      }
    };
    input.addEventListener("keydown", (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
        e.preventDefault();
        send();
      }
    });
    sendBtn.addEventListener("click", send);

    pane.append(
      el(
        "div",
        { className: "composer" },
        input,
        el(
          "div",
          { className: "composer-bar" },
          el("div", { className: "composer-controls" }, sel, wakeLabel, wakeHint),
          sendBtn,
        ),
      ),
      errLine,
    );
  }

  layout.append(pane);
  main.append(layout);

  if (stickBottom || nearBottom) stream.scrollTop = stream.scrollHeight;
  if (hadFocus) {
    const nextInput = main.querySelector(".composer textarea");
    if (nextInput) {
      nextInput.focus();
      try {
        nextInput.setSelectionRange(selStart, selEnd);
      } catch {}
    }
  }
}

function renderTodos() {
  const main = $("main");
  main.replaceChildren();
  const wrap = el("div", { className: "wrap" });

  const input = el("input", {
    type: "text",
    className: "input",
    placeholder: "添加待办，回车保存（默认 P1）",
    maxLength: 200,
    "aria-label": "添加待办",
  });
  const form = el(
    "form",
    {
      className: "todo-add",
      onsubmit: async (e) => {
        e.preventDefault();
        const title = input.value.trim();
        if (!title) return;
        input.disabled = true;
        try {
          const data = await api("/api/todos", {
            method: "POST",
            body: JSON.stringify({
              action: "add",
              revision: state.todos.revision,
              value: { title, priority: "P1" },
            }),
          });
          state.todos = data;
          renderTopbar();
          renderTodos();
          $("main").querySelector(".todo-add input")?.focus();
        } catch (err) {
          input.disabled = false;
          toast(err.message);
        }
      },
    },
    input,
  );
  wrap.append(form);

  const items = state.todos.items || [];
  const makeRow = (item) =>
    el(
      "div",
      { className: `todo-row${item.status === "done" ? " done" : ""}` },
      el("input", {
        type: "checkbox",
        checked: item.status === "done",
        "aria-label": `完成 ${item.title}`,
        onchange: async () => {
          try {
            const data = await api("/api/todos", {
              method: "POST",
              body: JSON.stringify({
                action: "toggle",
                revision: state.todos.revision,
                value: { id: item.id },
              }),
            });
            state.todos = data;
            renderTopbar();
            renderTodos();
          } catch (err) {
            toast(err.message);
          }
        },
      }),
      el(
        "div",
        { className: "todo-content" },
        el("div", { className: "todo-title", textContent: item.title }),
        el("div", {
          className: "todo-meta tabular",
          textContent: [item.id, item.priority || "P1", item.group].filter(Boolean).join(" · "),
        }),
        item.note ? el("div", { className: "todo-note", textContent: item.note }) : null,
      ),
      el("button", {
        type: "button",
        className: "todo-del",
        textContent: "删除",
        onclick: async () => {
          try {
            const data = await api("/api/todos", {
              method: "POST",
              body: JSON.stringify({
                action: "delete",
                revision: state.todos.revision,
                value: { id: item.id },
              }),
            });
            state.todos = data;
            renderTopbar();
            renderTodos();
          } catch (err) {
            toast(err.message);
          }
        },
      }),
    );

  const groups = [
    ["doing", "进行中"],
    ["review", "待核验"],
    ["blocked", "受阻"],
    ["todo", "待办"],
  ];
  let anyActive = false;
  for (const [status, heading] of groups) {
    const rows = items.filter((i) => i.status === status);
    if (!rows.length) continue;
    anyActive = true;
    const g = el("section", { className: "todo-group" });
    g.append(el("div", { className: "todo-group-head", textContent: `${heading} · ${rows.length}` }));
    const list = el("div", { className: "flat-list" });
    for (const item of rows) list.append(makeRow(item));
    g.append(list);
    wrap.append(g);
  }
  if (!anyActive) {
    wrap.append(el("div", { className: "empty-note", textContent: "暂无待办" }));
  }

  const doneItems = items.filter((i) => i.status === "done");
  if (doneItems.length) {
    const fold = el("div", { className: "fold-wrap" });
    fold.append(
      el("button", {
        type: "button",
        className: "fold-btn",
        textContent: `${state.showDone ? "▾" : "▸"} 已完成 ${doneItems.length}`,
        onclick: () => {
          state.showDone = !state.showDone;
          renderTodos();
        },
      }),
    );
    if (state.showDone) {
      const list = el("div", { className: "flat-list" });
      for (const item of doneItems) list.append(makeRow(item));
      fold.append(list);
    }
    wrap.append(fold);
  }

  main.append(wrap);
}

function renderWelcome() {
  const main = $("main");
  main.replaceChildren(
    el(
      "div",
      { className: "welcome" },
      el("h1", { className: "welcome-title", textContent: "Byte" }),
      el("p", { className: "welcome-sub", textContent: "查看课题线进展、研讨与待办" }),
      el("button", {
        type: "button",
        className: "primary-btn",
        textContent: "打开项目",
        onclick: () => {
          if (!nativePost("project")) toast("请在 Byte 桌面端选择项目目录");
        },
      }),
    ),
  );
}

function renderCurrent() {
  renderTopbar();
  if (!state.app?.project) {
    renderWelcome();
    return;
  }
  if (state.tab === "overview") renderOverview();
  else if (state.tab === "rooms") renderRooms();
  else renderTodos();
}

async function submitIdempotent(op, payload) {
  const sig = JSON.stringify([op, payload]);
  if (state.pendingAction?.sig !== sig) {
    state.pendingAction = { sig, requestId: crypto.randomUUID() };
  }
  const res = await roomApi(op, { ...payload, requestId: state.pendingAction.requestId });
  state.pendingAction = null;
  return res;
}

function switchTab(name) {
  if (!state.app?.project) return;
  if (!["overview", "rooms", "todos"].includes(name)) return;
  state.tab = name;
  studioInstance?.setActive(name === "overview" && !state.studioCollapsed);
  renderCurrent();
  if (name === "rooms" && state.rooms.length && !state.activeRoomId) {
    openRoom(state.rooms[0].id);
  }
}

window.byte = {
  tab: switchTab,
  toggle() {},
};

function refreshExpandedDocs(nextApp) {
  const ov = nextApp?.program?.overview;
  if (!ov) return;
  for (const lane of ov.lanes || []) {
    if (state.expandedLanes.has(lane.id) && lane.current?.path) {
      const cached = state.docCache.get(lane.current.path);
      if (cached && cached.sha256 !== lane.current.sha256) {
        fetchDoc(lane.current.path, lane.current.sha256);
      }
    }
    for (const ev of lane.events || []) {
      const key = `${lane.id}:${ev.id}`;
      if (state.expandedEvents.has(key) && ev.path && ev.sha256) {
        const cached = state.docCache.get(ev.path);
        if (cached && cached.sha256 !== ev.sha256) {
          fetchDoc(ev.path, ev.sha256);
        }
      }
    }
  }
  for (const pl of ov.pausedLanes || []) {
    if (state.expandedLanes.has(`paused:${pl.id}`) && pl.current?.path) {
      const cached = state.docCache.get(pl.current.path);
      if (cached && cached.sha256 !== pl.current.sha256) {
        fetchDoc(pl.current.path, pl.current.sha256);
      }
    }
  }
}

async function loadState() {
  state.app = await api("/api/state");
  renderTopbar();
}

async function loadRooms() {
  if (!state.app?.project) return;
  try {
    const res = await roomApi("list", {});
    state.rooms = res.rooms || [];
    state.people = res.people || [];
    state.lead = res.lead || null;
    state.locked = !!res.locked;
  } catch {
    state.rooms = [];
    state.people = state.app?.program?.roster || [];
    state.lead = state.app?.program?.lead || null;
    state.locked = true;
  }
}

async function loadTodos() {
  if (!state.app?.project) return;
  try {
    state.todos = await api("/api/todos");
  } catch {}
  renderTopbar();
}

async function loadRoom(roomId, { stickBottom = false, preserveScroll = false, skipUnchanged = false } = {}) {
  const reqId = ++roomReqSeq;
  const res = await roomApi("read", { roomId });
  if (reqId !== roomReqSeq || state.activeRoomId !== roomId) return;
  if (skipUnchanged && state.room && state.room.id === roomId) {
    const prev = JSON.stringify([state.room.closed, state.room.summary, state.room.last, state.messages]);
    const next = JSON.stringify([res.room?.closed, res.room?.summary, res.room?.last, res.messages || []]);
    if (prev === next) return;
  }
  state.room = res.room;
  state.messages = res.messages || [];
  state.after = res.after ?? 0;
  if (state.tab === "rooms") renderRooms({ stickBottom: stickBottom && !preserveScroll });
}

async function loadOlderMessages() {
  if (!state.room || state.after <= 0) return;
  const start = Math.max(0, state.after - 12);
  const res = await roomApi("read", { roomId: state.room.id, after: start });
  const existing = new Set(state.messages.map((m) => m.seq));
  const prepended = (res.messages || []).filter((m) => !existing.has(m.seq));
  if (prepended.length) {
    state.messages = [...prepended, ...state.messages].sort((a, b) => a.seq - b.seq);
    state.after = start;
    renderRooms({ stickBottom: false });
  }
}

async function openRoom(roomId) {
  if (state.activeRoomId !== roomId) {
    state.draft = { text: "", mention: "", wake: false };
    state.composerError = "";
    state.pendingAction = null;
  }
  state.activeRoomId = roomId;
  state.roomMode = "view";
  state.mobilePane = "detail";
  try {
    await loadRoom(roomId, { stickBottom: true });
  } catch (err) {
    toast(err.message);
  }
}

function connectEvents() {
  if (sse) sse.close();
  sse = new EventSource("/api/events");
  sse.addEventListener("state", (e) => {
    try {
      const next = JSON.parse(e.data);
      state.app = next;
      refreshExpandedDocs(next);
      syncStudio();
      renderTopbar();
      if (!next.project) {
        studioInstance?.setActive(false);
        renderWelcome();
      } else if (state.tab === "overview") renderOverview();
    } catch {}
  });
  sse.addEventListener("rooms", () => {
    loadRooms().then(() => {
      syncStudio();
      if (state.tab === "rooms") {
        if (state.activeRoomId && state.roomMode === "view") {
          loadRoom(state.activeRoomId, { skipUnchanged: true }).catch(() => {});
        } else if (state.roomMode === "view") {
          renderRooms();
        }
      }
    });
  });
  sse.addEventListener("todos", () => {
    loadTodos().then(() => {
      if (state.tab === "todos") renderTodos();
    });
  });
}

function bindEvents() {
  $("project-btn").addEventListener("click", () => {
    if (!nativePost("project")) toast("请在 Byte 桌面端选择项目目录");
  });
  $("config-btn").addEventListener("click", () => {
    if (!nativePost("config")) toast(state.app?.mcp?.configPath || "未生成配置目录");
  });
  $("tabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".seg-btn");
    if (btn) switchTab(btn.dataset.tab);
  });
  $("sb-new-room-btn")?.addEventListener("click", () => {
    if (!state.app?.project) return;
    openNewRoomWithDraft({});
  });
  $("sb-lab-btn")?.addEventListener("click", () => {
    if (!state.app?.project) return;
    switchTab("overview");
  });
  $("sidebar-search-btn")?.addEventListener("click", () => {
    state.searchOpen = !state.searchOpen;
    const wrap = $("sidebar-search-wrap");
    if (wrap) wrap.hidden = !state.searchOpen;
    if (state.searchOpen) $("sidebar-search-input")?.focus();
    else {
      state.sidebarFilter = "";
      const inp = $("sidebar-search-input");
      if (inp) inp.value = "";
      renderSidebar();
    }
  });
  $("sidebar-search-input")?.addEventListener("input", (e) => {
    state.sidebarFilter = e.target.value || "";
    renderSidebar();
  });
  $("toggle-left-btn")?.addEventListener("click", () => {
    state.leftOpen = false;
    syncShell();
  });
  $("open-left-btn")?.addEventListener("click", () => {
    state.leftOpen = (window.innerWidth || 1440) <= 720 ? "mobile" : true;
    syncShell();
  });
  $("toggle-right-btn")?.addEventListener("click", () => {
    const isNarrow = (window.innerWidth || 1440) <= 1080;
    if (isNarrow) state.rightOpen = state.rightOpen === "mobile" ? false : "mobile";
    else state.rightOpen = !state.rightOpen;
    syncShell();
  });
  $("close-right-btn")?.addEventListener("click", () => {
    state.rightOpen = false;
    syncShell();
  });
  $("ws-refresh-btn")?.addEventListener("click", () => {
    if (!state.app?.project) return;
    runHygieneCheck();
  });
  window.addEventListener("resize", () => syncShell());
  const attBtn = $("attention-btn");
  if (attBtn) {
    attBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.attentionOpen = !state.attentionOpen;
      renderAttentionPopover();
    });
  }
  document.addEventListener("click", (e) => {
    if (!state.attentionOpen) return;
    if (e.target.closest?.(".attention-wrap")) return;
    state.attentionOpen = false;
    renderAttentionPopover();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.attentionOpen) {
      state.attentionOpen = false;
      renderAttentionPopover();
    }
  });
}

async function init() {
  bindEvents();
  await loadState();
  if (state.app?.project) {
    await Promise.all([loadRooms(), loadTodos()]);
    if (state.rooms.length) state.activeRoomId = state.rooms[0].id;
  }
  renderCurrent();
  connectEvents();
}

init().catch((err) => {
  $("main").replaceChildren(
    el(
      "div",
      { className: "welcome" },
      el("h1", { className: "welcome-title", textContent: "加载失败" }),
      el("p", { className: "welcome-sub", textContent: err.message }),
    ),
  );
});
