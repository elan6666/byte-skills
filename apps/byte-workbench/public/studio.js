import { computeWidget } from "./compute.js";
import {
  documentButton,
  labels,
  steps,
  stage,
  next,
  date,
  duration,
} from "./handoffs.js";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}
const button = (cls, text, action) =>
  Object.assign(el("button", cls, text), { type: "button", onclick: action });
const key = (s) => s.harness + ":" + s.nativeId;
const endpoint = (s) => s?.replace(/^([^:]+):(app|cli):/, "$1:");
const count = (rows, states) =>
  rows.filter((row) => states.includes(stage(row))).length;
const queueOrder = {
  invalid: 0,
  revise: 1,
  returned: 2,
  prepared: 3,
  claimed: 4,
  accept: 5,
};
const harnessLabels = {
  antigravity: "Antigravity",
  codex: "Codex",
  claude: "Claude",
  zcode: "Zcode",
  hermes: "Hermes",
};
const routeKey = (h) => JSON.stringify([h.task, h.from, h.to]);

// Only document receipts drive the counters. A plan, a model avatar or the
// presence of a native chat is never sufficient evidence of work.
export function studioModel(snapshot) {
  const board = snapshot.board ?? {};
  const bind = new Map(
    (board.agents ?? [])
      .filter((a) => a.session)
      .map((a) => [key(a.session), a]),
  );
  const plans = new Map((board.items ?? []).map((t) => [t.id, t]));
  const all = snapshot.handoffs ?? [],
    latest = new Map();
  for (const h of all) {
    if (!h.createdAt || !h.from || !h.to || !h.task) continue;
    const time = Date.parse(h.createdAt);
    if (time > (latest.get(routeKey(h)) ?? 0)) latest.set(routeKey(h), time);
  }
  const history = all.filter(
    (h) =>
      h.state === "reviewed" && Date.parse(h.reviewedAt) < latest.get(routeKey(h)),
  );
  const previous = new Set(history);
  const rows = all
    .filter((h) => !previous.has(h))
    .sort(
      (a, b) =>
        queueOrder[stage(a)] - queueOrder[stage(b)] ||
        Date.parse(b.updatedAt) - Date.parse(a.updatedAt),
    );
  const members = (snapshot.sessions ?? [])
    .map((s) => {
      const a = bind.get(key(s)),
        own = rows.filter((h) => endpoint(h.to) === key(s));
      return {
        id: s.id,
        ref: key(s),
        name: a?.displayName || s.title || a?.id || s.nativeId,
        harness: s.harness,
        lead: Boolean(a && board.teamLead === a.id),
        own,
        order: board.displaySessions?.findIndex((p) => key(p) === key(s)) ?? -1,
      };
    })
    .sort((a, b) => a.order - b.order);
  const lead = members.find((s) => s.lead);
  const crew = members.filter((s) => !s.lead || members.length === 1);
  const totals = [
    ["待接手", count(rows, ["prepared"])],
    ["已接手", count(rows, ["claimed"])],
    ["待核验", count(rows, ["returned"])],
    ["需处理", count(rows, ["revise", "invalid"])],
    ["交付已验", count(rows, ["accept"])],
  ];
  return {
    rows,
    history,
    members,
    lead,
    crew,
    totals,
    outcome: (h) => {
      const record = plans.get(h.task)?.outcome;
      return h.state === "reviewed" && record?.handoffId === h.id &&
        /^[0-9a-f]{64}$/.test(h.result?.sha256 || "") &&
        record?.sha256 === h.result.sha256 && typeof record?.text === "string"
        ? record.text.trim().slice(0, 240) : "";
    },
    title: (h) => plans.get(h.task)?.title || h.task || h.id,
  };
}

function normalizeLiveTeam(snapshot, model) {
  if (snapshot.liveTeam && Array.isArray(snapshot.liveTeam.members) && snapshot.liveTeam.members.length) {
    return snapshot.liveTeam;
  }
  const members = model.members.map((m) => ({
    id: m.id,
    ref: m.ref,
    laneId: null,
    name: m.name,
    roleDesc: "",
    harness: m.harness,
    isLead: m.lead,
    state: "active",
    stateLabel: "运行中",
    current: null,
    pendingEvents: 0,
    doingTodos: [],
    pendingTodoCount: 0,
  }));
  return {
    source: "workboard.json",
    status: snapshot.program?.status || "active",
    objective: snapshot.program?.objective || "",
    collaborationMode: null,
    writingMode: null,
    computePolicy: null,
    quotaBalancing: { enabled: false, reserveFloorPct: null, strategy: null, heavyOwner: null, note: null },
    counts: { active: members.length, onDemand: 0, paused: 0, total: members.length },
    members,
  };
}

export function effortLabel(levels) {
  if (!levels) return "推理由会话决定";
  return [levels.light, levels.standard, levels.hard].join(" / ");
}

export function studioView(root, view, onMember) {
  const compute = computeWidget();
  let project,
    openProgress,
    selection,
    showPaused = false,
    showFullObjective = false,
    handoffFoldOpen = false,
    signature;

  return function render(snapshot) {
    if (snapshot.project.id !== project) {
      project = snapshot.project.id;
      openProgress = null;
      selection = null;
      showPaused = false;
      showFullObjective = false;
      handoffFoldOpen = false;
      signature = null;
    }
    const model = studioModel(snapshot);
    const { rows, history, members, totals, title, outcome } = model;
    const team = normalizeLiveTeam(snapshot, model);
    const active = rows.find((h) => h.id === selection) || rows[0];
    const choose = (h) => {
      selection = h.id;
      handoffFoldOpen = true;
      render(snapshot);
    };

    const id = JSON.stringify([
      snapshot.board?.revision,
      snapshot.program,
      team,
      snapshot.counts?.todosActive,
      snapshot.tasks?.map((t) => [t.id, t.state]),
      history.map((h) => h.head),
      rows.map((r) => [r.id, stage(r), r.head, title(r), outcome(r)]),
      showPaused,
      showFullObjective,
      openProgress,
      handoffFoldOpen,
      active?.id,
    ]);
    if (signature === id) return;
    signature = id;

    const prev = root.contains(document.activeElement)
      ? document.activeElement.dataset.focus
      : null;

    const panels = [];

    // 1. Clean Overview Card (Auto-synced from program.json + todos.json)
    const hero = el("section", "clean-hero");
    const heroHead = el("div", "clean-hero-head");
    const statusText = {
      active: "项目进行中",
      paused: "项目已暂停",
      complete: "项目已完结",
      invalid: "配置待核验",
    }[team.status] || "项目进行中";
    const statusBadge = el("span", "clean-pill is-" + (team.status || "active"), statusText);
    const syncNote = el("span", "clean-sync-tag", "自动同步源：" + (team.source || "program.json"));
    const titleWrap = el("div", "clean-hero-title");
    titleWrap.append(statusBadge, syncNote);
    heroHead.append(titleWrap);

    const kpis = el("div", "clean-kpis");
    const unhandledCount = (snapshot.program?.invalid?.length || 0) + (snapshot.program?.unhandled?.length || 0);
    const kpiItems = [
      [team.counts?.active ?? 0, "在岗", "active"],
      ...(team.counts?.prepared ? [[team.counts.prepared, "待领取", "warn"]] : []),
      [team.counts?.onDemand ?? 0, "按需待命", "demand"],
      [team.counts?.paused ?? 0, "已暂停", "paused"],
      [snapshot.counts?.todosActive ?? 0, "活跃待办", "todo"],
      [unhandledCount, "待核事件", unhandledCount ? "warn" : "muted"],
    ];
    for (const [val, label, tone] of kpiItems) {
      const k = el("div", "clean-kpi tone-" + tone);
      k.append(el("b", "", val), el("span", "", label));
      kpis.append(k);
    }
    heroHead.append(kpis);
    hero.append(heroHead);

    if (team.objective) {
      const objRow = el("div", "clean-obj-row");
      const objText = el(
        "p",
        "clean-objective" + (showFullObjective ? "" : " is-clamped"),
        team.objective,
      );
      objRow.append(objText);
      if (team.objective.length > 68) {
        objRow.append(
          button(
            "clean-mini-btn clean-obj-toggle",
            showFullObjective ? "收起 ▴" : "展开目标 ▾",
            () => {
              showFullObjective = !showFullObjective;
              render(snapshot);
            },
          ),
        );
      }
      hero.append(objRow);
    }

    const metaChips = el("div", "clean-meta-row");
    if (team.collaborationMode) {
      const c = el("span", "clean-chip");
      c.append(el("em", "", "协作方式"), document.createTextNode(team.collaborationMode));
      metaChips.append(c);
    }
    if (team.writingMode) {
      const c = el("span", "clean-chip");
      c.append(el("em", "", "文书/评审"), document.createTextNode(team.writingMode));
      metaChips.append(c);
    }
    if (team.computePolicy) {
      const c = el("span", "clean-chip");
      c.append(el("em", "", "算力策略"), document.createTextNode(team.computePolicy));
      metaChips.append(c);
    }
    if (team.quotaBalancing?.enabled) {
      const qb = team.quotaBalancing;
      const parts = ["已开启"];
      if (typeof qb.reserveFloorPct === "number") parts.push(`保留线 ${qb.reserveFloorPct}%`);
      if (qb.note) parts.push(qb.note);
      else if (qb.strategy) parts.push(qb.strategy);
      const c = el("span", "clean-chip");
      c.append(el("em", "", "额度均衡"), document.createTextNode(parts.join(" · ")));
      metaChips.append(c);
    }
    if (metaChips.children.length) hero.append(metaChips);
    panels.push(hero);

    // 2. Real-time Compute Monitor (Server 2x RTX 5090 + Colab AI Ultra) right below overview
    compute.box.classList.add("clean-compute-wrap");
    panels.push(compute.box);

    // 3. Team Roster Cards (Clean modern grid, zero pixel canvas)
    const roster = el("section", "clean-roster");
    const rosterHead = el("div", "clean-sec-head");
    const leftHead = el("div", "clean-sec-title");
    leftHead.append(
      el("h2", "", "团队角色与实时状态"),
      el("small", "", `共 ${team.members.length} 个会话` + (team.members.some(m=>m.profile) ? " · 档位按轻量 / 常规 / 高难排列" : "")),
    );
    const rightHead = el("div", "clean-sec-actions");
    if ((team.counts?.paused ?? 0) > 0) {
      const togglePaused = button(
        "clean-ghost-btn" + (showPaused ? " is-on" : ""),
        showPaused ? `隐藏已暂停 (${team.counts.paused})` : `显示已暂停 (${team.counts.paused})`,
        () => {
          showPaused = !showPaused;
          render(snapshot);
        },
      );
      rightHead.append(togglePaused);
    }
    rightHead.append(button("clean-ghost-btn", "会话名册 ↓", () => view("members")));
    rosterHead.append(leftHead, rightHead);
    roster.append(rosterHead);

    const preview = el("div", "clean-progress-drawer");
    preview.hidden = true;
    function expandProgress(member) {
      const ref = member.current;
      if (!ref || !member.laneId) return;
      const request = project + "|" + member.laneId + "|" + ref.sha256;
      preview.dataset.request = request;
      preview.hidden = false;
      preview.replaceChildren();
      const head = el("div", "clean-drawer-head");
      head.append(
        el("strong", "", member.name + " · 最新进展"),
        el("small", "", date(ref.updatedAt) + " · " + ref.sha256.slice(0, 10)),
        button("clean-ghost-btn", "收起 ×", () => {
          openProgress = null;
          render(snapshot);
        }),
      );
      const body = el("pre", "clean-drawer-body", "读取进展…");
      preview.append(head, body);
      const query = new URLSearchParams({ project, lane: member.laneId, sha: ref.sha256 });
      fetch("/api/program-progress?" + query, { cache: "no-store" })
        .then((r) => r.json())
        .then((r) => {
          if (preview.dataset.request === request) {
            body.textContent = r.content || r.error || "暂时无法读取";
          }
        })
        .catch(() => {
          body.textContent = "进展读取失败，请重试";
        });
    }

    const visibleMembers = showPaused
      ? team.members
      : team.members.filter((m) => m.state !== "paused");

    const grid = el("div", "clean-grid");
    for (const m of visibleMembers) {
      const card = el("article", "clean-card state-" + m.state);
      card.dataset.state = m.state;

      const top = el("div", "clean-card-top");
      const nameGroup = el("div", "clean-card-name");
      nameGroup.append(el("strong", "", m.name));
      if (m.isLead && !m.name.includes("总控")) nameGroup.append(el("span", "clean-lead-tag", "总控"));
      nameGroup.append(el("span", "clean-harness", harnessLabels[m.harness] || m.harness));

      const statePill = el("span", "clean-state-pill state-" + m.state, m.stateLabel);
      top.append(nameGroup, statePill);
      card.append(top);

      if (m.roleDesc) {
        card.append(el("p", "clean-role-desc", m.roleDesc));
      }
      if (m.profile) {
        const {model,levels,observed,check} = m.profile;
        const line = el("div", "clean-model");
        line.append(el("b", "", model), el("span", "", effortLabel(levels)));
        const note = el("small", check === "mismatch" ? "is-warn" : "",
          observed ? `${check === "mismatch" ? "与计划不符 · " : ""}上次核对 ${date(observed.at)} · ${check === "mismatch" ? observed.model + " · " : ""}${observed.effort}`
            : "计划配置 · 未核对宿主");
        if (observed) note.title = observed.at;
        line.append(note);
        card.append(line);
      }

      const taskBox = el("div", "clean-card-tasks");
      if (m.doingTodos?.length) {
        const first = m.doingTodos[0];
        const line = el("div", "clean-task-line");
        line.title = `${first.id} · ${first.title}`;
        line.append(
          el("span", "clean-task-dot"),
          el("span", "clean-task-text", `${first.id} · ${first.title}`),
        );
        if (m.doingTodos.length > 1) {
          line.append(el("em", "clean-task-more", `+${m.doingTodos.length - 1}`));
        }
        taskBox.append(line);
      } else if (m.state === "prepared") {
        taskBox.append(el("span", "clean-task-empty", "已备交接，尚未领取"));
      } else if (m.state === "paused") {
        taskBox.append(el("span", "clean-task-empty", "已暂停静默"));
      } else if (m.state === "on_demand") {
        taskBox.append(el("span", "clean-task-empty", "按需待命中"));
      } else if (m.pendingTodoCount > 0) {
        taskBox.append(el("span", "clean-task-empty", `${m.pendingTodoCount} 项待办排队`));
      } else {
        taskBox.append(el("span", "clean-task-empty", "暂无在办任务"));
      }
      card.append(taskBox);

      const foot = el("div", "clean-card-foot");
      const meta = el(
        "small",
        "",
        m.pendingEvents > 0
          ? `${m.pendingEvents} 条待核事件`
          : m.current?.updatedAt
            ? "进展更新 " + date(m.current.updatedAt)
            : m.claim === "prepared" ? "等待原会话确认" : "已接入工作台",
      );
      if (m.pendingEvents > 0) meta.classList.add("is-warn");
      const btns = el("div", "clean-card-actions");
      if (m.current && m.laneId && m.laneId !== "lead") {
        const isOpen = openProgress === m.laneId;
        const pBtn = button(
          "clean-mini-btn" + (isOpen ? " is-on" : ""),
          isOpen ? "收起进展" : "看进展",
          () => {
            openProgress = isOpen ? null : m.laneId;
            render(snapshot);
          },
        );
        pBtn.dataset.focus = "lane-" + m.laneId;
        btns.append(pBtn);
        if (isOpen) expandProgress(m);
      }
      if (snapshot.sessions?.some((s) => s.id === m.id)) {
        const dBtn = button("clean-mini-btn", "详情", () => onMember(m.id));
        dBtn.dataset.focus = m.id;
        btns.append(dBtn);
      }
      foot.append(meta, btns);
      card.append(foot);
      grid.append(card);
    }

    if (!visibleMembers.length) {
      grid.append(button("clean-ghost-btn", "登记或查看会话 →", () => view("members")));
    }

    roster.append(grid, preview);
    if (team.slots?.length) {
      const slots = el("div", "clean-slots");
      for (const s of team.slots) {
        const levels = effortLabel(s.levels);
        slots.append(el("span", "", `${s.name} · ${s.model} · ${levels} · ${s.mode === "planned" ? "预留" : "按需"}，未连接`));
      }
      roster.append(slots);
    }
    panels.push(roster);

    // 4. Collapsible legacy handoffs & detail (keeps main view uncluttered!)
    const waiting = (snapshot.board?.items || []).filter(
      (t) =>
        !rows.some((h) => h.task === t.id) &&
        (["blocked", "review"].includes(t.status) || (!rows.length && t.status !== "done")),
    );
    const executions = (snapshot.tasks || []).filter((t) =>
      ["running", "accepted", "failed", "needs_input", "result_reported"].includes(t.state),
    );
    const attentionHandoffs = count(rows, ["returned", "revise", "invalid"]);

    if (rows.length || waiting.length || executions.length) {
      const fold = el("details", "clean-fold");
      fold.open = handoffFoldOpen;
      fold.ontoggle = () => {
        handoffFoldOpen = fold.open;
      };
      const sum = el("summary", "clean-fold-sum");
      sum.append(
        el("span", "", `历史交接与旧动态（${rows.length} 条交接 · ${history.length} 历史）`),
        el(
          "small",
          attentionHandoffs ? "is-warn" : "",
          attentionHandoffs ? `${attentionHandoffs} 项待核` : "默认折叠，按需展开",
        ),
      );
      fold.append(sum);

      const body = el("div", "clean-fold-body");
      const strip = el("div", "clean-handoff-stats");
      for (const [label, n] of totals) {
        const stat = el("span", "clean-stat");
        stat.append(el("b", "", n), el("span", "", label));
        strip.append(stat);
      }
      strip.append(button("clean-ghost-btn", "完整档案 ↓", () => view("handoffs")));
      body.append(strip);

      if (active) {
        const detail = el("div", "clean-handoff-detail");
        const st = el("span", "clean-status-tag", labels[stage(active)]);
        st.dataset.stage = stage(active);
        detail.append(st, el("strong", "", title(active)));
        if (outcome(active)) detail.append(el("p", "clean-outcome", "结论：" + outcome(active)));
        if (active.from && active.to) {
          const nameOf = (addr) => members.find((s) => s.ref === endpoint(addr))?.name || addr;
          detail.append(el("div", "clean-route", nameOf(active.from) + " → " + nameOf(active.to)));
          const rail = el("ol", "clean-rail");
          for (const [field, label] of steps) {
            const step = el("li", active[field] ? "reached" : "");
            step.append(
              el("b", "", field === "reviewedAt" && active.decision ? labels[stage(active)] : label),
              el("time", "", active[field] ? date(active[field]).slice(-8) : "—"),
            );
            rail.append(step);
          }
          detail.append(rail);
          const docPreview = el("div", "ho-preview");
          docPreview.hidden = true;
          for (const kind of ["brief", "result"]) {
            if (active[kind]) detail.append(documentButton(project, active, kind, docPreview));
          }
          detail.append(docPreview);
        }
        if (next[stage(active)]) detail.append(el("p", "clean-tip", next[stage(active)]));
        body.append(detail);
      }

      if (rows.length) {
        const feed = el("div", "clean-feed-list");
        for (const h of rows.slice(0, 8)) {
          const rowBtn = button("clean-feed-row", null, () => choose(h));
          rowBtn.dataset.focus = "row-" + h.id;
          rowBtn.setAttribute("aria-pressed", String(active?.id === h.id));
          const st = el("span", "clean-status-tag", labels[stage(h)]);
          st.dataset.stage = stage(h);
          const elapsed = h.claimedAt && h.returnedAt ? duration(h.claimedAt, h.returnedAt) : "—";
          rowBtn.append(
            st,
            el("strong", "", title(h)),
            el("small", "", members.find((s) => s.ref === endpoint(h.to))?.name || h.to || "未知"),
            el("time", "", h.updatedAt ? date(h.updatedAt) : "—"),
          );
          rowBtn.title = "接手至交回 " + elapsed;
          feed.append(rowBtn);
        }
        body.append(feed);
      }

      fold.append(body);
      panels.push(fold);
    }

    root.replaceChildren(...panels);
    compute.set(snapshot.demo ? null : project);
    if (prev) {
      Array.from(root.querySelectorAll("[data-focus]"))
        .find((n) => n.dataset.focus === prev)
        ?.focus({ preventScroll: true });
    }
  };
}
