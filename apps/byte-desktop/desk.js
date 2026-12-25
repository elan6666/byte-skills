import { studioModel } from "./studio.js";

const paths = {
  stack: "M3 7l9-5 9 5-9 5z M3 12l9 5 9-5 M3 17l9 5 9-5",
  chat: "M5 4h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H9l-5 3v-3H3V6a2 2 0 0 1 2-2z M8 9h8 M8 13h5",
  panel: "M3 4h18v16H3z M15 4v16",
  split: "M3 4h18v16H3z M9 4v16",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  folder: "M3 6a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  plus: "M12 5v14M5 12h14",
  send: "M12 19V5M6 11l6-6 6 6",
  cap: "M6 9l6 6 6-6",
};

function icon(key) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  const g = document.createElementNS(svg.namespaceURI, "path");
  g.setAttribute("d", paths[key]);
  svg.append(g);
  return svg;
}

function harnessOf(value) {
  if (!value) return "neutral";
  if (value === "operator") return "operator";
  if (value === "codex" || value.startsWith("codex:")) return "codex";
  if (value === "antigravity" || value.startsWith("antigravity:")) return "antigravity";
  return "neutral";
}

function badgeChar(label, harness) {
  if (harness === "operator") return "我";
  const clean = String(label || "").trim().replace(/^[@#\s]+/, "");
  const first = clean ? [...clean][0] : "";
  if (first && /^[A-Za-z0-9\u4e00-\u9fa5]$/.test(first)) return first.toUpperCase();
  if (harness === "codex") return "C";
  if (harness === "antigravity") return "A";
  return "·";
}

function portrait(label, harness) {
  const a = document.createElement("span");
  const kind = harnessOf(harness);
  a.className = "bd-face";
  a.dataset.harness = kind;
  a.textContent = badgeChar(label, kind);
  return a;
}

const isWaiting = (m) => Number(m?.waitingUntil) > Date.now();

export function mountDesk({ native, demo, rooms, openLib, node, button, $ }) {
  const doc = document.documentElement,
    modal = $("#discussions"),
    list = $("#discussion-list");
  doc.dataset.byteDesktop = "";
  modal.dataset.embedded = "";

  const shell = node("div", "", "bd-shell"),
    rail = node("div", "", "bd-rail"),
    side = node("aside", "", "bd-side"),
    center = node("div", "", "bd-center"),
    info = node("aside", "", "bd-info");
  document.body.prepend(shell);
  shell.append(rail, side, center, info);

  // Keep #byte-library mounted for native ⌘K menu trigger without occupying sidebar chrome.
  openLib.hidden = true;
  shell.append(openLib);

  const toolbar = node("div", "", "bd-toolbar"),
    panes = node("div", "", "bd-panes"),
    old = $(".app");
  center.append(toolbar, panes);
  panes.append(old, modal);

  let snapshot,
    page,
    selected = null;

  const action = (title, key, fn, cls = "") => {
    const b = button("", fn, "bd-icon " + cls);
    b.append(icon(key));
    b.title = title;
    b.setAttribute("aria-label", title);
    return b;
  };
  const board = (target) => {
    if (modal.open) modal.close();
    old.scrollTop = 0;
    if (target) {
      const e = document.getElementById(target);
      if (e?.tagName === "DETAILS") e.open = true;
      e?.scrollIntoView({ block: "start" });
    }
    sync();
  };
  const enter = () => {
    if (!demo && !rooms) {
      if (
        confirm(
          "为所选项目启用本机 MCP 并生成私有配置？不会修改客户端设置或唤醒会话。切换项目或退出时断开。",
        )
      )
        native("rooms");
      return;
    }
    if (!modal.open && !$("#rooms-open").hidden) $("#rooms-open").click();
    sync();
  };
  const revealInfo = () => {
    selected = null;
    shell.classList.remove("bd-fold-right");
    shell.classList.add("bd-expanded");
    paintSelected();
    drawInfo();
  };

  // Minimal 3-entry primary rail: brand, discussions, workbench, open project.
  const brand = node("strong", "B", "bd-mark");
  const discussKey = action("研讨室", "chat", enter);
  const workKey = action("工作台", "stack", () => board());
  rail.append(
    brand,
    discussKey,
    workKey,
    node("div", "", "bd-spacer"),
    action("打开项目 ⌘O", "folder", () => native("project")),
  );

  // Clean sidebar: search, registered sessions, discussions, compact project footer.
  const logo = node("div", "", "bd-head");
  logo.append(
    node("strong", "Byte"),
    node("div", "", "bd-spacer"),
    action("收起侧栏", "split", () => shell.classList.add("bd-fold-left")),
  );
  const find = node("label", "", "bd-search"),
    query = node("input");
  query.type = "search";
  query.placeholder = "搜索会话、房间";
  query.setAttribute("aria-label", query.placeholder);
  find.append(icon("search"), query);

  const sessions = node("div", "", "bd-sessions");
  function group(title) {
    const g = node("div", "", "bd-group"),
      h = button(title, () => g.classList.toggle("bd-collapsed"), "bd-lab");
    h.prepend(icon("cap"));
    g.append(h);
    return g;
  }
  const agents = group("会话"),
    roomsHead = group("研讨室");
  agents.append(sessions);
  const create = $("#new-discussion");
  create.title = "新建研讨";
  create.setAttribute("aria-label", "新建研讨");
  create.replaceChildren(icon("plus"));
  create.className = "bd-icon";
  roomsHead.append(create, list);
  if (!demo && !rooms) roomsHead.append(button("启用本地研讨室…", enter, "bd-link"));
  roomsHead.append(button("进入研讨室", enter, "bd-link bd-go"));

  const scroll = node("div", "", "bd-scroll");
  scroll.append(agents, roomsHead);

  const foot = node("div", "", "bd-foot");
  const projectBtn = button(demo ? "示例空间" : "当前项目", () => board(), "bd-foot-proj");
  projectBtn.prepend(icon("folder"));
  const footActions = node("div", "", "bd-foot-actions");
  if (!demo) {
    if (rooms) {
      footActions.append(
        button("MCP 配置", () => native("config"), "bd-foot-btn"),
        button("断开", () => native("disconnect"), "bd-foot-btn"),
      );
    }
    footActions.append(button("示例", () => native("demo"), "bd-foot-btn"));
  }
  foot.append(projectBtn);
  if (footActions.childElementCount) foot.append(footActions);
  side.append(logo, find, scroll, foot);

  // Clean segmented top bar.
  const seg = node("div", "", "bd-seg");
  const roomTab = button("研讨室", enter, "bd-seg-btn");
  const workTab = button("工作台", () => board(), "bd-seg-btn");
  seg.append(roomTab, workTab);
  const statusPill = node("span", demo ? "示例 · 模拟" : rooms ? "本机 MCP" : "本机项目", "bd-status");
  if (rooms && !demo) statusPill.dataset.live = "true";
  const toggle = action("展开或收起详情", "panel", () => {
    if (matchMedia("(max-width:1120px)").matches) shell.classList.toggle("bd-expanded");
    else {
      shell.classList.remove("bd-expanded");
      shell.classList.toggle("bd-fold-right");
    }
  });
  toolbar.append(
    action("展开侧栏", "split", () => shell.classList.remove("bd-fold-left"), "bd-reveal"),
    seg,
    node("div", "", "bd-spacer"),
    statusPill,
    toggle,
  );

  // Single focused inspector panel (no redundant tabs).
  const infoHead = node("div", "", "bd-toolbar bd-info-head"),
    infoTitle = node("span", "详情", "bd-info-title"),
    body = node("div", "", "bd-info-body");
  infoHead.append(
    infoTitle,
    node("div", "", "bd-spacer"),
    action("收起详情", "panel", () => {
      shell.classList.remove("bd-expanded");
      shell.classList.add("bd-fold-right");
    }),
  );
  info.append(infoHead, body);

  const stateMap = {
    running: "运行中",
    idle: "空闲",
    waiting: "等待中",
    needs_input: "需输入",
    verifying: "核验中",
    paused: "已暂停",
    offline: "离线",
  };

  function person(label, harness, detail, fn, status) {
    const row = button("", fn, "bd-person");
    const text = node("span");
    text.append(node("b", label), node("small", detail));
    row.append(portrait(label, harness), text);
    if (status) {
      const d = node("i", "", "bd-dot");
      d.dataset.state = status;
      row.append(d);
    }
    return row;
  }

  let roster = [],
    entries = [];
  function members() {
    return entries;
  }
  function updateRoster() {
    const base = snapshot ? studioModel(snapshot).members : [];
    entries = base.map((m) => ({
      ...m,
      address: m.ref.replace(":", ":app:"),
      session: snapshot.sessions.find((s) => s.id === m.id),
    }));
    const known = new Set(entries.map((m) => m.address));
    for (const p of roster) {
      if (known.has(p.id)) continue;
      const session = {
        harness: p.harness,
        nativeId: p.id.split(":").at(-1),
        workState: p.paused ? "paused" : null,
        role: "研讨室成员",
      };
      entries.push({ id: p.id, address: p.id, session, name: p.label, harness: p.harness });
    }
    updateSessions();
    drawInfo();
  }
  modal.addEventListener("byte-roster", (e) => {
    roster = e.detail;
    updateRoster();
  });

  function showAgent(id) {
    revealInfo();
    selected = id;
    drawInfo();
    paintSelected();
  }
  function paintSelected() {
    for (const el of sessions.children)
      el.setAttribute("aria-current", String(!!selected && el.dataset.id === selected));
  }
  function updateSessions() {
    const rows = members().map((m) => {
      const session = m.session;
      const label = m.harness === "codex" ? "Codex" : m.harness === "antigravity" ? "Antigravity" : m.harness;
      const b = person(
        m.name,
        m.harness,
        label + " · " + (stateMap[session.workState] || session.workState || "已登记"),
        () => showAgent(m.id),
        session.workState,
      );
      b.dataset.id = m.id;
      return b;
    });
    sessions.replaceChildren(...(rows.length ? rows : [node("p", "暂无已登记会话", "bd-empty")]));
    paintSelected();
    filter();
  }
  function filter() {
    const q = query.value.trim().toLowerCase();
    for (const b of [...sessions.children, ...list.children])
      b.hidden = q ? !b.textContent.toLowerCase().includes(q) : false;
  }
  query.oninput = filter;

  function wakeBoundaryCard() {
    const card = node("div", "", "bd-card");
    const items = [
      ["已在等待", "即时取回", "ok"],
      ["同项目协调转发", "Codex / AG", "codex"],
      ["下一轮提醒", "No Project / 跨端", "warn"],
      ["独立冷唤醒", "不支持 · 待接手", "off"],
    ];
    for (const [k, v, tone] of items) {
      const row = node("div", "", "bd-kv");
      const left = node("span", "", "bd-kv-key");
      const dot = node("i", "", "bd-mini-dot");
      dot.dataset.tone = tone;
      left.append(dot, node("span", k));
      row.append(left, node("span", v, "bd-kv-val"));
      card.append(row);
    }
    return card;
  }

  function drawInfo() {
    const m = members().find((x) => x.id === selected);
    const group = modal.open && page;
    body.replaceChildren();
    if (m) {
      infoTitle.textContent = "会话";
      const s = m.session;
      body.append(
        button("‹ 返回", revealInfo, "bd-back"),
        portrait(m.name, m.harness),
        node("h3", m.name),
      );
      const card = node("div", "", "bd-card");
      for (const [title, v, mono] of [
        ["客户端", s.harness],
        ["状态", stateMap[s.workState] || s.workState],
        ["角色", s.role],
        ["模型", s.model],
        ["最近活动", s.lastActivityAt ? new Date(s.lastActivityAt).toLocaleString("zh-CN") : null],
        ["会话 ID", s.nativeId, true],
      ]) {
        if (!v) continue;
        const row = node("div", "", "bd-prop");
        row.append(node("label", title), node("p", v, mono ? "bd-mono" : ""));
        card.append(row);
      }
      body.append(card);
      return;
    }
    if (group) {
      infoTitle.textContent = "房间信息";
      const { room } = page;
      const head = node("div", "", "bd-info-meta");
      head.append(
        node("span", room.closed ? "已结束" : room.members.length === 2 ? "双人研讨" : "小组研讨", "bd-eyebrow"),
        node("h3", room.title),
        node("p", room.members.length + " 位成员 · " + room.last + " 条消息"),
      );
      body.append(head, node("label", "参与会话", "bd-sec-label"));

      const memberCard = node("div", "", "bd-card bd-card-list");
      room.members.forEach((a) => {
        const match = members().find((x) => x.address === a.id);
        const paused = !page.people.some((p) => p.id === a.id && !p.paused);
        const waiting = !demo && !paused && isWaiting(a);
        const detail =
          (a.id.startsWith("codex:") ? "Codex" : "Antigravity") +
          " · " +
          (demo
            ? "模拟会话"
            : paused
              ? "已暂停"
              : waiting
                ? "等待中"
                : a.fetched
                  ? "取至 #" + a.fetched
                  : "未拉取");
        const dotState = paused ? "paused" : waiting ? "waiting" : null;
        const row = person(
          a.label,
          a.id,
          detail,
          () => {
            if (match) showAgent(match.id);
            else row.classList.toggle("bd-show-id");
          },
          dotState,
        );
        row.title = a.id;
        if (!match) row.append(node("code", a.id));
        memberCard.append(row);
        const member = page.people.find((p) => p.id === a.id);
        if (
          rooms &&
          a.id.startsWith("antigravity:app:") &&
          member &&
          typeof member.noProject === "boolean" &&
          (member.noProject || (!page.locked && !member.paused))
        ) {
          const enable = !member.noProject;
          const label = enable ? "允许 No Project" : "解除 No Project 授权";
          memberCard.append(
            button(
              label,
              () => {
                if (
                  confirm(
                    label + "？\n" + a.label + "\n" + a.id + "\n仅当前项目生效。不会发送消息或启动会话。",
                  )
                )
                  modal.dispatchEvent(new CustomEvent("byte-bind", { detail: { member: a.id, enable } }));
              },
              "bd-inline-btn",
            ),
          );
        }
      });
      body.append(memberCard);
      body.append(node("label", "唤醒边界", "bd-sec-label"));
      if (demo) {
        const note = node("div", "", "bd-card");
        note.append(node("p", "当前房间仅使用内存示例消息，未连接任何原客户端。"));
        body.append(note);
      } else {
        body.append(wakeBoundaryCard());
      }
      if (rooms) body.append(button("查看 MCP 配置目录", () => native("config"), "bd-detail"));
      return;
    }

    infoTitle.textContent = "项目";
    const projCard = node("div", "", "bd-card");
    projCard.append(
      node("span", demo ? "示例空间" : "当前项目", "bd-eyebrow"),
      node("h3", snapshot?.project.name || "Byte"),
      snapshot?.project.root ? node("p", snapshot.project.root, "bd-mono") : node("p", "模拟数据工作台"),
    );
    body.append(projCard, node("label", "已登记会话", "bd-sec-label"));
    const listCard = node("div", "", "bd-card bd-card-list");
    if (members().length) {
      members().forEach((m) =>
        listCard.append(person(m.name, m.harness, m.harness, () => showAgent(m.id), m.session.workState)),
      );
    } else {
      listCard.append(node("p", "暂无已登记会话", "bd-empty"));
    }
    body.append(listCard);
  }

  function sync() {
    for (const b of [workTab, workKey]) b.setAttribute("aria-pressed", String(!modal.open));
    for (const b of [roomTab, discussKey]) b.setAttribute("aria-pressed", String(modal.open));
    create.hidden = !(demo || rooms) || !modal.open || create.disabled;
    list.hidden = !modal.open;
    if (!modal.open && (demo || rooms)) roomsHead.classList.add("bd-enter");
    else roomsHead.classList.remove("bd-enter");
    drawInfo();
    filter();
  }

  document.addEventListener("byte-snapshot", (e) => {
    snapshot = e.detail;
    projectBtn.lastChild.textContent = snapshot.project.name;
    updateRoster();
  });
  modal.addEventListener("byte-room", (e) => {
    if (page?.room.id !== e.detail?.room.id) selected = null;
    page = e.detail;
    paintSelected();
    sync();
  });
  new MutationObserver(sync).observe(create, { attributes: true, attributeFilter: ["disabled"] });
  new MutationObserver(sync).observe(modal, { attributes: true, attributeFilter: ["open"] });
  new MutationObserver(filter).observe(list, { childList: true });
  new MutationObserver(() => {
    const log = $(".dr-log");
    if (!log) return;
    const sendBtn = $(".dr-compose .dr-primary");
    if (sendBtn && !sendBtn.querySelector("svg")) {
      sendBtn.replaceChildren(icon("send"));
      sendBtn.title = "发送 (⌘↵)";
      sendBtn.setAttribute("aria-label", "发送");
    }
    for (const [i, article] of [...log.querySelectorAll("article")].entries()) {
      const avatar = $(".dr-avatar", article),
        actor = page?.messages?.[i]?.actor;
      if (!avatar || avatar.querySelector(".bd-face") || !actor) continue;
      const member = page?.room.members.find((a) => a.id === actor);
      const label = actor === "operator" ? "我" : member?.label || actor;
      avatar.replaceChildren(portrait(label, actor));
    }
  }).observe($("#discussion-view"), { childList: true });
  sync();
}
