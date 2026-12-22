const STATUS_OPTIONS = [
  ["todo", "待办"],
  ["doing", "进行中"],
  ["review", "待核验"],
  ["blocked", "受阻"],
  ["done", "已完成"],
  ["archived", "已归档"],
];

const STATUS_MAP = Object.fromEntries(STATUS_OPTIONS);
const STATUS_ORDER = {
  doing: 0,
  review: 1,
  blocked: 2,
  todo: 3,
  done: 4,
  archived: 5,
};
const PRIO_ORDER = { P0: 0, P1: 1, P2: 2 };
const NEXT_PRIO = { P0: "P1", P1: "P2", P2: "P0" };
const HARNESS_LABELS = {
  antigravity: "Antigravity",
  codex: "Codex",
  claude: "Claude",
  workbench: "工作台",
  user: "用户",
  cli: "CLI",
};

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function btn(text, cls, onClick, title) {
  const b = el("button", cls, text);
  b.type = "button";
  if (title) b.title = title;
  b.onclick = onClick;
  return b;
}

export function mountTodos({ root, totalEl, badgeEl, api, onSnapshot, toast }) {
  let snapshot = null;
  let filter = "active";
  let groupFilter = "";
  let query = "";
  let editingId = null;
  let busy = false;

  const wrap = el("div", "td-wrap");
  root.append(wrap);

  const head = el("div", "td-head");
  const stats = el("div", "td-stats");
  const actions = el("div", "td-actions");
  head.append(stats, actions);

  const form = el("form", "td-form");
  const titleInput = el("input", "td-input-title");
  titleInput.placeholder = "添加项目级待办（回车即保存，所有对话与 Harness 实时可见）…";
  titleInput.required = true;
  titleInput.maxLength = 240;

  const prioSelect = el("select");
  prioSelect.setAttribute("aria-label", "优先级");
  for (const p of ["P1", "P0", "P2"]) {
    const opt = el("option", "", p);
    opt.value = p;
    prioSelect.append(opt);
  }

  const groupInput = el("input");
  groupInput.placeholder = "分组（可选）";
  groupInput.maxLength = 80;

  const ownerInput = el("input");
  ownerInput.placeholder = "负责人（可选）";
  ownerInput.maxLength = 80;

  const addBtn = el("button", "td-btn primary", "＋ 添加");
  addBtn.type = "submit";
  form.append(titleInput, prioSelect, groupInput, ownerInput, addBtn);

  const filtersRow = el("div", "td-filters");
  const tabsWrap = el("div", "td-tabs");
  const groupSelect = el("select");
  groupSelect.setAttribute("aria-label", "按分组筛选");
  groupSelect.onchange = () => {
    groupFilter = groupSelect.value;
    render();
  };
  const searchInput = el("input");
  searchInput.type = "search";
  searchInput.placeholder = "搜索待办/负责人/备注";
  searchInput.setAttribute("aria-label", "搜索待办");
  searchInput.oninput = () => {
    query = searchInput.value.trim().toLowerCase();
    render();
  };
  filtersRow.append(tabsWrap, groupSelect, searchInput);

  const listWrap = el("div", "td-list");
  const nativeBox = el("div", "td-native-box");

  wrap.append(head, form, filtersRow, listWrap, nativeBox);

  async function mutate(action, value) {
    if (!snapshot || snapshot.demo) {
      toast?.("示例项目不写入真实待办文件");
      return;
    }
    if (busy) return;
    busy = true;
    try {
      const res = await api(
        "/api/todos?project=" + encodeURIComponent(snapshot.project.id),
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            revision: snapshot.todos?.revision ?? 0,
            action,
            value,
          }),
        },
      );
      if (res?.snapshot) onSnapshot?.(res.snapshot);
      return res;
    } catch (err) {
      toast?.(err.message || "更新待办失败");
    } finally {
      busy = false;
    }
  }

  async function copyExport(harness) {
    if (!snapshot) return;
    try {
      const data = await api(
        `/api/todos/export?project=${encodeURIComponent(snapshot.project.id)}&harness=${encodeURIComponent(harness)}`,
      );
      const text = JSON.stringify(data.payload, null, 2);
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        toast?.(
          harness === "antigravity"
            ? "已复制反重力 update_steps 同步载荷"
            : "已复制 Codex update_plan 同步载荷",
        );
      } else {
        toast?.("已生成 " + data.tool + " 载荷");
      }
    } catch (err) {
      toast?.(err.message || "导出失败");
    }
  }

  form.onsubmit = async (e) => {
    e.preventDefault();
    const title = titleInput.value.trim();
    if (!title) return;
    const res = await mutate("add", {
      title,
      priority: prioSelect.value,
      group: groupInput.value.trim(),
      owner: ownerInput.value.trim(),
    });
    if (res) {
      titleInput.value = "";
      toast?.("已添加项目待办 " + (res.result?.id || ""));
    }
  };

  function filteredItems(items) {
    return items
      .filter((item) => {
        if (filter === "active")
          return !["done", "archived"].includes(item.status);
        if (filter === "all") return item.status !== "archived";
        return item.status === filter;
      })
      .filter((item) => !groupFilter || item.group === groupFilter)
      .filter((item) => {
        if (!query) return true;
        const hay = [
          item.id,
          item.title,
          item.group,
          item.owner,
          item.note,
          item.source,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        return hay.includes(query);
      })
      .sort(
        (a, b) =>
          (STATUS_ORDER[a.status] ?? 9) - (STATUS_ORDER[b.status] ?? 9) ||
          (PRIO_ORDER[a.priority] ?? 1) - (PRIO_ORDER[b.priority] ?? 1) ||
          a.id.localeCompare(b.id),
      );
  }

  function render() {
    if (!snapshot) return;
    const store = snapshot.todos || { revision: 0, items: [] };
    const items = Array.isArray(store.items) ? store.items : [];
    const activeCount = items.filter(
      (i) => !["done", "archived"].includes(i.status),
    ).length;
    const doingCount = items.filter((i) => i.status === "doing").length;
    const blockedCount = items.filter((i) => i.status === "blocked").length;
    const doneCount = items.filter((i) => i.status === "done").length;

    if (totalEl) totalEl.textContent = `(${activeCount} 活跃 / ${items.length} 总)`;
    if (badgeEl) {
      badgeEl.textContent = String(activeCount);
      badgeEl.hidden = activeCount === 0;
    }

    form.hidden = Boolean(snapshot.demo);

    stats.replaceChildren(
      el("span", "td-pill", `活跃 ${activeCount}`),
      el("span", "td-pill", `进行中 ${doingCount}`),
      ...(blockedCount
        ? [el("span", "td-pill warn", `受阻 ${blockedCount}`)]
        : []),
      el("span", "td-pill", `已完成 ${doneCount}`),
      el("span", "", `rev ${store.revision}`),
    );

    actions.replaceChildren(
      btn(
        "同步反重力 steps",
        "td-btn",
        () => copyExport("antigravity"),
        "复制 Antigravity 原生 update_steps JSON",
      ),
      btn(
        "同步 Codex plan",
        "td-btn",
        () => copyExport("codex"),
        "复制 Codex 原生 update_plan JSON",
      ),
    );

    const tabs = [
      ["active", `活跃 (${activeCount})`],
      ["doing", `进行中 (${doingCount})`],
      ["todo", "待办"],
      ["review", "待核验"],
      ["blocked", "受阻"],
      ["done", `已完成 (${doneCount})`],
      ["all", "全部"],
      ["archived", "归档"],
    ];
    tabsWrap.replaceChildren(
      ...tabs.map(([id, label]) =>
        btn(label, "td-tab" + (filter === id ? " active" : ""), () => {
          filter = id;
          render();
        }),
      ),
    );

    const groups = [...new Set(items.map((i) => i.group).filter(Boolean))].sort();
    groupSelect.replaceChildren(el("option", "", "全部分组"));
    groupSelect.firstChild.value = "";
    for (const g of groups) {
      const opt = el("option", "", g);
      opt.value = g;
      groupSelect.append(opt);
    }
    groupSelect.value = groups.includes(groupFilter) ? groupFilter : "";

    const rows = filteredItems(items);
    listWrap.replaceChildren();
    if (!rows.length) {
      listWrap.append(
        el(
          "p",
          "td-empty",
          items.length
            ? "当前筛选条件下没有待办。"
            : "暂无项目待办。可在上方添加，或从下方原生会话一键导入。",
        ),
      );
    } else {
      for (const item of rows) {
        const card = el(
          "div",
          "td-item" +
            (item.status === "done" ? " is-done" : "") +
            (item.status === "blocked" ? " is-blocked" : ""),
        );
        const check = el("input", "td-check");
        check.type = "checkbox";
        check.checked = item.status === "done";
        check.disabled = Boolean(snapshot.demo);
        check.setAttribute("aria-label", "完成 " + item.title);
        check.onchange = () => mutate("toggle", { id: item.id });

        const main = el("div", "td-main");
        const titleRow = el("div", "td-title-row");
        titleRow.append(el("span", "td-id", item.id));
        const prioBtn = btn(
          item.priority || "P1",
          `td-prio ${item.priority || "P1"}`,
          () =>
            mutate("update", {
              id: item.id,
              priority: NEXT_PRIO[item.priority || "P1"] || "P1",
            }),
          "点击切换优先级",
        );
        prioBtn.disabled = Boolean(snapshot.demo);
        titleRow.append(prioBtn, el("span", "td-title", item.title));
        main.append(titleRow);

        const meta = el("div", "td-meta");
        if (item.group) meta.append(el("span", "td-tag", item.group));
        if (item.owner) meta.append(el("span", "", `@${item.owner}`));
        if (item.source)
          meta.append(
            el(
              "span",
              "",
              `来源：${HARNESS_LABELS[item.source] || item.source}`,
            ),
          );
        if (item.evidence?.length)
          meta.append(el("span", "", `证据：${item.evidence.length} 项`));
        if (meta.childNodes.length) main.append(meta);
        if (item.note) {
          const noteFold = el("details", "td-note-fold");
          noteFold.append(
            el("summary", "td-note-summary", item.note),
            el("div", "td-note", item.note),
          );
          main.append(noteFold);
        }

        const controls = el("div", "td-controls");
        const sel = el("select", "td-status-select");
        sel.setAttribute("aria-label", "状态 " + item.id);
        sel.disabled = Boolean(snapshot.demo);
        for (const [val, label] of STATUS_OPTIONS) {
          const opt = el("option", "", label);
          opt.value = val;
          sel.append(opt);
        }
        sel.value = item.status;
        sel.onchange = () =>
          mutate("update", { id: item.id, status: sel.value });
        controls.append(sel);

        if (!snapshot.demo) {
          controls.append(
            btn(
              editingId === item.id ? "收起" : "编辑",
              "td-btn",
              () => {
                editingId = editingId === item.id ? null : item.id;
                render();
              },
            ),
            btn("删", "td-btn danger", () => mutate("delete", { id: item.id }), "删除该待办"),
          );
        }

        card.append(check, main, controls);

        if (editingId === item.id && !snapshot.demo) {
          const editRow = el("div", "td-edit-row");
          const eTitle = el("input");
          eTitle.value = item.title;
          eTitle.placeholder = "标题";
          const eGroup = el("input");
          eGroup.value = item.group || "";
          eGroup.placeholder = "分组";
          const eOwner = el("input");
          eOwner.value = item.owner || "";
          eOwner.placeholder = "负责人";
          const eNote = el("input");
          eNote.value = item.note || "";
          eNote.placeholder = "备注或验收说明";
          eNote.style.gridColumn = "1 / -1";
          const eActions = el("div", "td-edit-actions");
          eActions.append(
            btn("取消", "td-btn", () => {
              editingId = null;
              render();
            }),
            btn("保存", "td-btn primary", async () => {
              const res = await mutate("update", {
                id: item.id,
                title: eTitle.value.trim(),
                group: eGroup.value.trim(),
                owner: eOwner.value.trim(),
                note: eNote.value.trim(),
              });
              if (res) {
                editingId = null;
                toast?.("已更新 " + item.id);
              }
            }),
          );
          editRow.append(eTitle, eGroup, eOwner, eNote, eActions);
          card.append(editRow);
        }

        listWrap.append(card);
      }
    }

    // Native harness checklists (Antigravity update_steps + Codex update_plan)
    const natives = Array.isArray(snapshot.nativeTodos)
      ? snapshot.nativeTodos
      : [];
    nativeBox.replaceChildren();
    const nFold = el("details", "td-native-fold");
    const nHead = el("summary", "td-native-head");
    nHead.append(
      el(
        "span",
        "",
        `原生 Harness 待办快照（Antigravity / Codex · ${natives.length} 个会话，点击展开）`,
      ),
    );
    nFold.append(nHead);
    if (!natives.length) {
      nFold.append(
        el(
          "p",
          "td-empty",
          "暂未在本项目的 Antigravity / Codex 会话中检测到原生步骤清单。",
        ),
      );
    } else {
      const cards = el("div", "td-native-cards");
      for (const ns of natives) {
        const card = el("div", "td-native-card");
        const cHead = el("div", "td-native-card-head");
        const label = `[${HARNESS_LABELS[ns.harness] || ns.harness}] ${ns.sessionTitle || ns.nativeId}`;
        cHead.append(el("strong", "", label));
        if (!snapshot.demo) {
          cHead.append(
            btn(
              "收入项目待办",
              "td-btn",
              async () => {
                const res = await mutate("import_native", {
                  harness: ns.harness,
                  sessionId: ns.nativeId,
                  steps: ns.steps,
                });
                if (res?.result) {
                  toast?.(
                    `已同步：新增 ${res.result.created?.length || 0} 条，更新 ${res.result.updated?.length || 0} 条`,
                  );
                }
              },
              "将此原生会话的步骤去重导入并同步到 .byte-os/todos.json",
            ),
          );
        }
        const ul = el("ul", "td-native-steps");
        for (const st of ns.steps || []) {
          const li = el(
            "li",
            "td-native-step" + (st.status === "done" ? " done" : ""),
          );
          const mark =
            st.status === "done"
              ? "✓"
              : st.status === "doing"
                ? "▶"
                : st.status === "blocked"
                  ? "!"
                  : "○";
          li.append(
            el("span", "", mark),
            el(
              "span",
              "",
              `${st.title} (${STATUS_MAP[st.status] || st.rawStatus || st.status})`,
            ),
          );
          ul.append(li);
        }
        card.append(cHead, ul);
        cards.append(card);
      }
      nFold.append(cards);
    }
    nativeBox.append(nFold);
  }

  return {
    update(nextSnapshot) {
      snapshot = nextSnapshot;
      render();
    },
    clear() {
      snapshot = null;
      editingId = null;
      listWrap.replaceChildren();
      nativeBox.replaceChildren();
    },
  };
}
