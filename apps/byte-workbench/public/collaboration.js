import { studioView } from "./studio.js";
import { handoffView } from "./handoffs.js";
import { taskFollowup } from "./worklog.js";
import { queueLabels } from "./mission.js";

const lanes = [
  ["todo", "待办", "·"],
  ["active", "进行中", "↗"],
  ["attention", "需要关注", "!"],
  ["done", "已归档", "✓"],
];
const planStates = {
  todo: ["todo", "待办"],
  in_progress: ["active", "进行中"],
  blocked: ["attention", "受阻"],
  review: ["attention", "待核验"],
  done: ["done", "已登记完成"],
};
const bridgeStates = {
  created: ["todo", "已建立"],
  ready: ["todo", "待接手"],
  accepted: ["active", "已接手"],
  running: ["active", "执行中记录"],
  needs_input: ["attention", "需要输入"],
  failed: ["attention", "任务异常"],
  result_reported: ["attention", "结果待核验"],
  cancel_requested: ["attention", "等待取消"],
  verified: ["done", "已核验"],
  main_continued: ["done", "主会话已继续"],
  cancelled: ["done", "已取消"],
};
const sessionKey = (s) => s.harness + ":" + s.nativeId;
const node = (tag, cls, text) => {
  const item = document.createElement(tag);
  if (cls) item.className = cls;
  if (text != null) item.textContent = text;
  return item;
};
const button = (text, action, cls = "wb-action") => {
  const item = node("button", cls, text);
  item.type = "button";
  item.onclick = action;
  return item;
};
const formatTime = (value) => value
  ? new Date(value).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" })
  : "";
const empty = (text) => node("p", "wb-empty", text);

function projectData(snapshot) {
  const board = snapshot.board ?? { items: [], collaborations: [] };
  const byKey = new Map();
  for (const s of snapshot.sessions) {
    const key = sessionKey(s);
    if (!byKey.has(key)) byKey.set(key, []);
    byKey.get(key).push(s);
  }
  const idsFor = (reference) => (byKey.get(sessionKey(reference)) ?? []).filter((s) =>
    (!reference.hostId || s.identity?.host_id === reference.hostId) &&
    (!reference.profileId || s.identity?.profile_id === reference.profileId)
  ).map((s) => s.id);
  const members = new Map(snapshot.sessions.map((s) => [s.id, { ...s, roles: new Set() }]));
  const agents = new Map((board.agents ?? []).filter((a) => a.session).map((a) => [a.id, a.session]));
  const teamLead = agents.get(board.teamLead);
  if (teamLead) for (const id of idsFor(teamLead)) members.get(id).roles.add("团队总控");
  const queue = new Map((snapshot.teamQueue ?? []).map(row => [row.taskId,row]));
  const plans = board.items.map((plan) => {
    const assigned = agents.get(plan.agentId);
    const ids = plan.participants.flatMap(idsFor);
    if (assigned) ids.push(...idsFor(assigned));
    const [lane, status] = planStates[plan.status];
    const queued = queue.get(plan.id);
    const teamLabel = queued && [queued.agentId, ...queued.workflowIds, queueLabels[queued.state]].filter(Boolean).join(" · ");
    return { id: plan.id, kind: "plan", title: plan.title, note: plan.objective,
      acceptance: plan.acceptance, ids: [...new Set(ids)], owner: assigned ? idsFor(assigned)[0] : null, lane, status, bridgeId: plan.bridgeTaskId, teamLabel };
  });
  const bridge = snapshot.tasks.map((task) => {
    const [lane, status] = bridgeStates[task.state] ?? ["todo", task.label || task.state];
    const followup = taskFollowup(task);
    return { followup, id: task.id, kind: "bridge", title: task.goal, ids: [...new Set([task.source, task.target, task.returnTo].filter(Boolean))], lane, status,
      acceptance: task.acceptance ?? [], at: task.updatedAt, owner: followup?.owner ?? task.target };
  });
  const records = [...bridge, ...plans];
  const counts = new Map();
  for (const record of records) {
    for (const id of new Set(record.ids)) counts.set(id, (counts.get(id) ?? 0) + 1);
  }
  return { members, records, counts };
}

export function mountCollaboration({root, panels, onMember, onRecord, onRegister, onHistory, memberStatus}) {
  let snapshot, data, member = "", query = "", source = "all";
  const renderStudio = studioView(panels.studio, view, onMember);
  const renderHandoffs = handoffView(panels.handoffs);
  const register = button("＋ 登记会话", onRegister, "wb-action wb-register");
  root.append(register);
  const filters = node("div", "wb-filters");
  const memberSelect = node("select");
  memberSelect.setAttribute("aria-label", "按成员筛选");
  memberSelect.onchange = () => {
    member = memberSelect.value;
    renderView();
  };
  filters.append(memberSelect);


  const boardTools = node("div", "wb-board-tools");
  const search = node("input");
  search.type = "search";
    search.placeholder = "搜索任务、岗位或流程";
  search.setAttribute("aria-label", "搜索看板");
  search.oninput = () => { query = search.value.trim().toLowerCase(); renderBoard(); };
  const sourceSelect = node("select");
  sourceSelect.setAttribute("aria-label", "任务来源");
  for (const [id, label] of [["all", "全部来源"], ["plan", "任务方案"], ["bridge", "Bridge 记录"]]) {
    const option = node("option", "", label);
    option.value = id;
    sourceSelect.append(option);
  }
  sourceSelect.onchange = () => { source = sourceSelect.value; renderBoard(); };
  boardTools.append(search, sourceSelect, button("任务历史", onHistory));
  const lanesRoot = node("div", "wb-lanes");
  panels.board.prepend(filters,boardTools,lanesRoot);

  // All supporting information expands in place. No alternate dashboard routes.
  function view(key) {
    const section = panels[key]?.closest("details");
    if (!section) return;
    renderers[key]();
    section.open = true;
    section.scrollIntoView({block:"start"});
    section.querySelector("summary").focus({preventScroll:true});
  }

  function filterMember(id) {
    member = member === id ? "" : id;
    memberSelect.value = member;
    renderView();
    view("board");
    memberSelect.focus({preventScroll:true});
  }

  function displayTitle(s) {
    const prefix = snapshot.project.name;
    for (const separator of ["｜", " | "]) {
      if (s.title.startsWith(prefix + separator)) return s.title.slice(prefix.length + separator.length);
    }
    return s.title;
  }

  function avatar(s) {
    const stamp = node("span", "wb-avatar", [...displayTitle(s).trim()][0]?.toUpperCase() || "·");
    stamp.dataset.hue = String([...s.id].reduce((sum, letter) => sum + letter.codePointAt(0), 0) % 4);
    stamp.setAttribute("aria-hidden", "true");
    return stamp;
  }

  function row(record) {
    const item = button("", () => onRecord(record), "wb-record");
    const icon = node("span", "wb-signal", lanes.find(([id]) => id === record.lane)[2]);
    icon.dataset.state = record.lane;
    icon.setAttribute("aria-hidden", "true");
    const label = node("span", "wb-row-label");
    label.append(node("strong", "", record.title));
    const owner = data.members.get(record.owner ?? record.ids[0]);
    const kind = record.kind === "plan" ? "任务方案" : "Bridge 记录";
    label.append(node("small", "", [record.followup?.text ?? record.teamLabel ?? kind, owner?.title, formatTime(record.at)].filter(Boolean).join(" · ")));
    const status = node("span", "wb-status", record.status);
    status.dataset.state = record.lane;
    const arrow = node("span", "wb-arrow", "›");
    arrow.setAttribute("aria-hidden", "true");
    item.append(icon, label, status, arrow);
    return item;
  }

  function panel(title, action) {
    const element = node("section", "wb-panel");
    const head = node("div", "wb-panel-head");
    head.append(node("h2", "", title));
    if (action) head.append(action);
    element.append(head);
    return element;
  }

  function memberCard(s, detailed = false) {
    const element = node("article", "wb-member");
    const profile = button("", () => onMember(s.id), "wb-profile");
    const meta = node("span", "wb-row-label");
    const roles = s.roles.size ? [...s.roles] : [s.role !== "未分配" && s.role];
    meta.append(node("strong", "", s.title),
      node("small", "", [s.harness, ...roles].filter(Boolean).join(" · ")));
    if (detailed && s.model) meta.append(node("small", "", s.model));
    profile.append(avatar(s), meta, node("span", "wb-arrow", "›"));
    const info = node("div", "wb-member-info");
    info.append(node("span", "wb-member-state", memberStatus(s)));
    const count = data.counts.get(s.id) ?? 0;
    info.append(button(member === s.id ? "取消筛选" : "筛选 · " + count + " 条", () => filterMember(s.id), "wb-link"));
    element.append(profile, info);
    return element;
  }

  const matchesMember = (ids) => !member || ids.includes(member);

  function renderBoard() {
    lanesRoot.replaceChildren();
    const filtered = data.records.filter((record) =>
      (source === "all" || source === record.kind) && matchesMember(record.ids) &&
      [record.title, record.note, record.id, record.teamLabel, ...record.acceptance].join(" ").toLowerCase().includes(query)
    );
    for (const [id, label] of lanes) {
      const records = filtered.filter((record) => record.lane === id);
      const lane = panel(label, node("span", "wb-count", records.length));
      lane.classList.add("wb-lane");
      lane.dataset.state = id;
      for (const record of records) lane.append(row(record));
      if (!records.length) lane.append(empty("暂无任务"));
      lanesRoot.append(lane);
    }
  }

  function renderMembers() {
    const grid = node("div", "wb-member-grid");
    for (const s of data.members.values()) {
      if (matchesMember([s.id])) grid.append(memberCard(s, true));
    }
    panels.members.replaceChildren(grid);
    for(const g of snapshot.board?.collaborations||[]){
      const link=node("p","px-coop","合作登记 · "+g.title+" · 关联 "+(g.taskIds?.length||0)+" 条任务");
      panels.members.append(link);
    }
    if (!grid.children.length) panels.members.append(empty("登记希望显示的项目会话。"));
  }

  const renderers = {handoffs:()=>renderHandoffs(snapshot),board:renderBoard,members:renderMembers};
  for(const [key, draw] of Object.entries(renderers)){
    const section=panels[key].closest("details");
    section.ontoggle=()=>{ if (section.open && snapshot) draw(); };
  }
  function renderView() {
    renderStudio(snapshot);
    for(const [key, draw] of Object.entries(renderers))
      if (panels[key].closest("details").open) draw();
  }

  return {
    view,
    update(next) {
      if (snapshot?.project.id === next.project.id && snapshot.revision === next.revision) return;
      if (snapshot?.project.id !== next.project.id) {
        for (const key of Object.keys(renderers)) panels[key].closest("details").open = false;
        member = query = search.value = "";
        source = sourceSelect.value = "all";
      }
      snapshot = next;
      data = projectData(next);
      if (!data.members.has(member)) member = "";
      const all = node("option", "", "全部成员");
      all.value = "";
      memberSelect.replaceChildren(all);
      for (const s of data.members.values()) {
        const option = node("option", "", s.title);
        option.value = s.id;
        memberSelect.append(option);
      }
      memberSelect.value = member;
      register.hidden = Boolean(next.demo);
      document.getElementById("docs-total").textContent = next.handoffs?.length || 0;
      document.getElementById("tasks-total").textContent = data.records.length;
      document.getElementById("people-total").textContent = data.members.size;
      renderView();
    },
  };
}
