// Byte Desktop 0.7 — 16-bit Pixel Art Research Office (Gather.town / Kairosoft vibe).
// Crisp low-res pixel buffer scaled sharply with image-rendering: pixelated.
// Driven strictly by real project state: program lanes, active rooms, compute lease, and health pulse.

const DARK_MQ = window.matchMedia?.("(prefers-color-scheme: dark)");
const REDUCED_MQ = window.matchMedia?.("(prefers-reduced-motion: reduce)");

function getPalette(forceNight = null) {
  const dark = forceNight === null ? !!DARK_MQ?.matches : !!forceNight;
  if (dark) {
    return {
      dark: true,
      bg: "#161622",
      wallTop: "#25263a",
      wallUpper: "#2d2f48",
      wallLower: "#222336",
      wallTrim: "#3f4160",
      baseboard: "#191a28",
      skyTop: "#0f172a",
      skyBot: "#1e294a",
      moon: "#fde68a",
      star: "#fef3c7",
      cloud: "#334155",
      winFrame: "#4b5578",
      beam: "rgba(147,197,253,0.08)",
      woodA: "#2a232b",
      woodB: "#251f26",
      woodGrain: "#1e1920",
      woodSeam: "#1a151b",
      tileA: "#1b2433",
      tileB: "#17202e",
      tileLine: "#24344a",
      glassBg: "rgba(56,189,248,0.10)",
      glassEdge: "#38bdf8",
      glassFrame: "#64748b",
      carpetOuter: "#3730a3",
      carpetMid: "#4338ca",
      carpetInner: "#312e81",
      carpetGold: "#f59e0b",
      deskTop: "#5c4033",
      deskLight: "#704f3f",
      deskSide: "#3e2b22",
      deskLeg: "#2c1e18",
      chair: "#3b4252",
      chairLight: "#4c566a",
      tableTop: "#6d4c3d",
      tableLight: "#825c4a",
      tableSide: "#493126",
      rackShell: "#1e2536",
      rackFace: "#0f1420",
      rackTop: "#2c354c",
      rackEdge: "#475569",
      gateShell: "#142620",
      gateScreen: "#0b1a15",
      gateEdge: "#34d399",
      ok: "#4ade80",
      warn: "#fbbf24",
      danger: "#f87171",
      cyan: "#38bdf8",
      lead: "#818cf8",
      leadDark: "#4338ca",
      codex: "#34d399",
      codexDark: "#059669",
      ag: "#60a5fa",
      agDark: "#2563eb",
      skin: "#f6c9a5",
      skinShade: "#e0a980",
      outline: "#0d0f17",
      text: "#f8fafc",
      muted: "#94a3b8",
      shadow: "rgba(0,0,0,0.38)",
      hair: ["#222634", "#5c3d2e", "#3b2f54", "#1f3a3a"],
      books: ["#f87171", "#fbbf24", "#4ade80", "#60a5fa", "#a78bfa", "#fb7185"],
      coffee: "#78350f",
      mug: "#e2e8f0",
      steam: "rgba(241,245,249,0.7)",
      plantDark: "#14532d",
      plantMid: "#16a34a",
      plantLight: "#4ade80",
      pot: "#7c4a32",
      potShade: "#5c3523",
    };
  }
  return {
    dark: false,
    bg: "#e7dec8",
    wallTop: "#c8b89a",
    wallUpper: "#efe6d4",
    wallLower: "#d8ccb5",
    wallTrim: "#b5a384",
    baseboard: "#8f7859",
    skyTop: "#60a5fa",
    skyBot: "#bae6fd",
    moon: "#fef08a",
    star: "#ffffff",
    cloud: "#ffffff",
    winFrame: "#786248",
    beam: "rgba(255,248,214,0.34)",
    woodA: "#d9b98b",
    woodB: "#cfa978",
    woodGrain: "#c29968",
    woodSeam: "#b38a59",
    tileA: "#cbd5e1",
    tileB: "#bcc8d6",
    tileLine: "#94a3b8",
    glassBg: "rgba(14,165,233,0.14)",
    glassEdge: "#0284c7",
    glassFrame: "#64748b",
    carpetOuter: "#4338ca",
    carpetMid: "#6366f1",
    carpetInner: "#e0e7ff",
    carpetGold: "#d97706",
    deskTop: "#b8824c",
    deskLight: "#cf9961",
    deskSide: "#8c5f34",
    deskLeg: "#5e3e20",
    chair: "#475569",
    chairLight: "#64748b",
    tableTop: "#c48d56",
    tableLight: "#d9a46c",
    tableSide: "#8c5f34",
    rackShell: "#334155",
    rackFace: "#1e293b",
    rackTop: "#475569",
    rackEdge: "#64748b",
    gateShell: "#1f3d34",
    gateScreen: "#0f2922",
    gateEdge: "#10b981",
    ok: "#22c55e",
    warn: "#f59e0b",
    danger: "#ef4444",
    cyan: "#0ea5e9",
    lead: "#6366f1",
    leadDark: "#3730a3",
    codex: "#10b981",
    codexDark: "#047857",
    ag: "#3b82f6",
    agDark: "#1d4ed8",
    skin: "#fad1b0",
    skinShade: "#e3ab82",
    outline: "#2b211a",
    text: "#1e1b18",
    muted: "#57534e",
    shadow: "rgba(43,33,26,0.22)",
    hair: ["#2d2622", "#6e4731", "#4a3363", "#2b4743"],
    books: ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899"],
    coffee: "#6b3e26",
    mug: "#ffffff",
    steam: "rgba(255,255,255,0.85)",
    plantDark: "#166534",
    plantMid: "#22c55e",
    plantLight: "#86efac",
    pot: "#b85d3b",
    potShade: "#8a4228",
  };
}

function shortLabel(label, isLead) {
  const s = String(label || "").replace(/\s*·\s*/g, " ").trim();
  if (!s) return isLead ? "总控" : "成员";
  if (s.includes("课题 1") || s.includes("课题1")) return "课题1";
  if (s.includes("课题 3") || s.includes("课题3")) return "课题3";
  if (s.includes("编辑")) return "编辑";
  if (s.includes("总控")) return "总控";
  return s.length <= 4 ? s : `${s.slice(0, 3)}…`;
}

function relativeShort(iso) {
  if (!iso) return "待命";
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return "待命";
  const mins = Math.floor(Math.max(0, Date.now() - ts) / 60000);
  if (mins < 1) return "刚刚";
  if (mins < 60) return `${mins}m 前`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h 前`;
  return `${Math.floor(hrs / 24)}d 前`;
}

function ownerMatchesLease(memberId, memberLabel, ownerKey) {
  if (!ownerKey) return false;
  const k = String(ownerKey).toLowerCase();
  const id = String(memberId || "").toLowerCase();
  const lb = String(memberLabel || "").toLowerCase();
  if (k === "t1" || k === "topic1" || k === "ag") {
    return lb.includes("课题 1") || lb.includes("课题1") || id.includes("topic1");
  }
  if (k === "t3" || k === "topic3") {
    return lb.includes("课题 3") || lb.includes("课题3") || id.includes("topic3");
  }
  return lb.includes(k) || id.includes(k);
}

function createEl(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

export function createStudio2D(callbacks = {}) {
  const rootEl = createEl("section", "studio-card");
  rootEl.setAttribute("aria-label", "像素风协作办公室");

  const head = createEl("div", "studio-head");
  const headLeft = createEl("div", "studio-head-left");
  headLeft.append(
    createEl("span", "studio-live-dot"),
    createEl("span", "studio-title", "PIXEL LAB · 像素科研办公室"),
    createEl("span", "studio-hint", "点击像素角色看进展 · 点击地板巡检"),
  );
  const headRight = createEl("div", "studio-head-right");
  const badgeRoom = createEl("span", "studio-badge");
  badgeRoom.hidden = true;
  const themeBtn = createEl("button", "text-btn muted", "日/夜");
  themeBtn.type = "button";
  const collapseBtn = createEl("button", "text-btn muted", "收起");
  collapseBtn.type = "button";
  collapseBtn.addEventListener("click", () => callbacks.onToggleCollapse?.());
  headRight.append(badgeRoom, themeBtn, collapseBtn);
  head.append(headLeft, headRight);

  const canvasWrap = createEl("div", "studio-canvas-wrap");
  const canvas = document.createElement("canvas");
  canvas.className = "studio-canvas pixel-canvas";
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "16-bit 像素风格项目协作办公室");
  canvasWrap.append(canvas);

  // Crisp overlay layer for ultra-readable Chinese nameplates & bubbles (no blurry pixel fonts!)
  const overlay = createEl("div", "pixel-overlay");
  canvasWrap.append(overlay);

  const footer = createEl("div", "studio-footer");
  const footerInfo = createEl("div", "studio-footer-info");
  const footerActions = createEl("div", "studio-footer-actions");
  footer.append(footerInfo, footerActions);

  rootEl.append(head, canvasWrap, footer);

  const ctx = canvas.getContext("2d", { alpha: false });

  // Logical 16-bit pixel resolution
  const LW = 340;
  const LH = 160;
  const WALL_H = 38;
  canvas.width = LW;
  canvas.height = LH;

  let active = true;
  let rafId = null;
  let lastTs = 0;
  let simTime = 0;
  let hitstopUntil = 0;
  let forceNight = null; // null = follow system, true = night, false = day

  themeBtn.addEventListener("click", () => {
    if (forceNight === null) forceNight = !DARK_MQ?.matches;
    else forceNight = !forceNight;
    themeBtn.textContent = forceNight ? "夜间" : "日间";
    draw();
  });

  let snap = {
    members: [],
    lanes: [],
    lead: null,
    rooms: [],
    compute: null,
    health: null,
    selectedId: null,
  };

  const actors = new Map();
  let desks = [];
  let roomTable = null;
  let rackBox = null;
  let gateBox = null;
  let serverX = 252;
  let particles = []; // pixel sparkles on click
  let hoverTarget = null;
  let hoverRaw = null;
  let hoverLeaveAt = 0;
  const COYOTE_MS = 180;

  // Low-level integer pixel helper
  function px(x, y, w, h, color) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
  }

  function renderFooter() {
    footerInfo.replaceChildren();
    footerActions.replaceChildren();

    const sel = snap.selectedId
      ? snap.members.find((m) => m.id === snap.selectedId)
      : null;

    if (sel) {
      const lane = snap.lanes.find((l) => l.owner === sel.id);
      const unhandled = lane ? (lane.events || []).filter((e) => e.state !== "handled").length : 0;
      const roleTag = sel.isLead
        ? "总控"
        : sel.harness === "codex"
          ? (/编辑/.test(sel.label || "") ? "Codex 编辑" : "Codex")
          : "Antigravity";
      const avatar = createEl("span", "studio-avatar-dot", (sel.label || "B").slice(0, 1));
      avatar.style.background = sel.isLead ? "#6366f1" : sel.harness === "codex" ? "#10b981" : "#3b82f6";
      footerInfo.append(
        avatar,
        createEl("span", "studio-sel-name", sel.label),
        createEl(
          "span",
          "studio-sel-meta",
          `${roleTag} · ${relativeShort(sel.updatedAt)}${unhandled > 0 ? ` · ${unhandled} 事件流转中` : ""}`,
        ),
      );
      if (lane) {
        const btnLane = createEl("button", "ghost-btn studio-mini-btn", "展开课题线");
        btnLane.type = "button";
        btnLane.addEventListener("click", () => callbacks.onFocusLane?.(lane.id));
        footerActions.append(btnLane);
      }
      if (!sel.paused) {
        const btnRoom = createEl("button", "text-btn", "拉起研讨");
        btnRoom.type = "button";
        btnRoom.addEventListener("click", () => callbacks.onStartRoom?.(sel.id));
        footerActions.append(btnRoom);
      }
      return;
    }

    const activeCount = snap.members.filter((m) => !m.paused).length;
    const openRooms = snap.rooms.filter((r) => !r.closed);
    const parts = [`${activeCount} 位像素研究员在岗`, "全自动 Loop"];
    if (openRooms.length) parts.push(`${openRooms.length} 场研讨进行中`);
    if (snap.compute?.colab?.activeAssignments > 0) {
      parts.push(`Colab ${snap.compute.colab.activeAssignments} 卡`);
    }
    if (snap.compute?.gpu0?.status === "leased") parts.push("GPU 0 运行中");
    footerInfo.append(createEl("span", "studio-sel-meta", parts.join(" · ")));

    const quickRoomBtn = createEl("button", "text-btn", "＋ 新建研讨");
    quickRoomBtn.type = "button";
    quickRoomBtn.addEventListener("click", () => callbacks.onStartRoom?.(null));
    footerActions.append(quickRoomBtn);
  }

  function computeLayout() {
    const hasRight = !!(snap.compute || snap.health);
    serverX = hasRight ? 248 : LW;
    const activeMembers = snap.members.filter((m) => !m.paused);
    const leadMember = activeMembers.find((m) => m.isLead) || activeMembers[0] || null;
    const peers = activeMembers.filter((m) => m !== leadMember);
    const ordered = leadMember ? [leadMember, ...peers] : peers;
    const activeRoom = snap.rooms.find((r) => !r.closed) || null;
    const activeRoomMembers = new Set(
      (activeRoom?.members || [])
        .map((m) => (typeof m === "string" ? m : m?.id))
        .filter(Boolean),
    );

    // Central round table for meetings
    roomTable = {
      x: hasRight ? 186 : 230,
      y: 96,
      r: 21,
      activeRoom,
    };

    // Neatly arranged pixel desks on left wood floor (up to 4 comfortably, scales to 6)
    const deskSlots = ordered.length <= 3
      ? [
          { x: 26, y: 49 },
          { x: 26, y: 105 },
          { x: 96, y: 105 },
        ]
      : [
          { x: 20, y: 48 },
          { x: 86, y: 48 },
          { x: 20, y: 106 },
          { x: 86, y: 106 },
          { x: 152, y: 48 },
          { x: 152, y: 106 },
        ];

    desks = [];
    ordered.forEach((m, idx) => {
      const slot = deskSlots[idx] || { x: 20 + (idx % 3) * 64, y: 52 + Math.floor(idx / 3) * 52 };
      const lane = snap.lanes.find((l) => l.owner === m.id);
      const events = lane?.events || [];
      const unhandled = events.filter((e) => e.state !== "handled").length;
      const hasConflict = events.some((e) => e.state === "conflict");
      const inMeeting = activeRoom ? activeRoomMembers.has(m.id) || activeRoomMembers.size === 0 : false;
      let lease = null;
      if (snap.compute?.gpu0?.status === "leased" && ownerMatchesLease(m.id, m.label, snap.compute.gpu0.owner)) {
        lease = "GPU0";
      } else if ((snap.compute?.colab?.activeLeases || []).some((l) => ownerMatchesLease(m.id, m.label, l.owner))) {
        lease = "Colab";
      }

      desks.push({
        id: m.id,
        idx,
        laneId: lane?.id || null,
        x: slot.x,
        y: slot.y,
        w: 44,
        h: 18,
        label: shortLabel(m.label, m.isLead),
        fullLabel: m.label,
        isLead: !!m.isLead,
        harness: m.harness,
        unhandled,
        hasConflict,
        inMeeting,
        lease,
      });

      let homeX = slot.x + 22;
      let homeY = slot.y + 24;
      if (activeRoom && inMeeting) {
        const ang = (idx / Math.max(1, ordered.length)) * Math.PI * 2 - Math.PI * 0.6;
        homeX = roomTable.x + Math.cos(ang) * 29;
        homeY = roomTable.y + Math.sin(ang) * 22;
      }

      const prev = actors.get(m.id);
      if (!prev) {
        actors.set(m.id, {
          x: homeX,
          y: homeY,
          homeX,
          homeY,
          tx: homeX,
          ty: homeY,
          bounce: 0,
          wanderUntil: 0,
          phase: idx * 1.7 + 0.4,
        });
      } else {
        prev.homeX = homeX;
        prev.homeY = homeY;
        if (Date.now() > prev.wanderUntil) {
          prev.tx = homeX;
          prev.ty = homeY;
        }
      }
    });

    for (const id of [...actors.keys()]) {
      if (!ordered.some((m) => m.id === id)) actors.delete(id);
    }

    rackBox = snap.compute ? { x: 258, y: 46, w: 72, h: 52 } : null;
    gateBox = snap.health ? { x: 258, y: rackBox ? 106 : 64, w: 72, h: 42 } : null;

    if (activeRoom) {
      badgeRoom.textContent = `研讨中 · ${activeRoom.title.slice(0, 12)}`;
      badgeRoom.hidden = false;
    } else {
      badgeRoom.hidden = true;
    }

    renderOverlay();
  }

  function renderOverlay() {
    overlay.replaceChildren();
    // Crisp HTML pixel-styled tags positioned cleanly in % matching LW x LH
    const addTag = (lx, ly, text, cls, title) => {
      const node = createEl("span", `px-tag ${cls || ""}`, text);
      node.style.left = `${(lx / LW) * 100}%`;
      node.style.top = `${(ly / LH) * 100}%`;
      if (title) node.title = title;
      overlay.append(node);
    };

    for (const d of desks) {
      const tone = d.isLead ? "lead" : d.harness === "codex" ? "codex" : "ag";
      addTag(d.x + d.w / 2, d.y + 34, d.label, `px-name ${tone}`, d.fullLabel);
      const a = actors.get(d.id);
      if (a) {
        if (d.hasConflict) addTag(a.x, a.y - 25, "!", "px-bub danger");
        else if (d.lease) addTag(a.x + 13, a.y - 18, d.lease, "px-bub ok");
        else if (d.inMeeting) addTag(a.x, a.y - 24, "研讨", "px-bub warn");
      }
    }

    if (roomTable?.activeRoom) {
      addTag(roomTable.x, roomTable.y + 2, "研讨中", "px-table-tag active", roomTable.activeRoom.title);
    }

    if (rackBox && snap.compute) {
      const cu = snap.compute.colab?.balanceCU;
      const g0 = snap.compute.gpu0?.status === "leased";
      addTag(
        rackBox.x + rackBox.w / 2,
        rackBox.y - 2,
        cu != null ? `Colab ${Math.round(cu)} CU` : "算力机房",
        `px-zone ${g0 ? "warn" : "ok"}`,
      );
      if (snap.compute.gpu1?.status === "reserved_colleague_forbidden") {
        addTag(rackBox.x + rackBox.w - 14, rackBox.y + rackBox.h - 9, "🔒", "px-lock");
      }
    }

    if (gateBox && snap.health) {
      const ev = snap.health.evolve;
      addTag(
        gateBox.x + gateBox.w / 2,
        gateBox.y + 30,
        ev ? `${ev.encodedRulesCount}规·${ev.gateLocksCount}锁` : "门禁",
        "px-zone ok",
      );
    }

    if (hoverTarget?.label) {
      addTag(LW / 2, 12, hoverTarget.label, "px-hover-pill");
    }
  }

  function pointerToLogical(ev) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: ((ev.clientX - rect.left) / rect.width) * LW,
      y: ((ev.clientY - rect.top) / rect.height) * LH,
    };
  }

  function hitTest(lx, ly) {
    for (const d of desks) {
      const a = actors.get(d.id);
      if (a && Math.abs(lx - a.x) <= 13 && ly >= a.y - 22 && ly <= a.y + 6) {
        return { kind: "member", id: d.id, label: d.fullLabel };
      }
      if (lx >= d.x - 4 && lx <= d.x + d.w + 4 && ly >= d.y - 8 && ly <= d.y + d.h + 14) {
        return { kind: "member", id: d.id, label: d.fullLabel };
      }
    }
    if (rackBox && lx >= rackBox.x && lx <= rackBox.x + rackBox.w && ly >= rackBox.y && ly <= rackBox.y + rackBox.h) {
      return { kind: "compute", label: "算力机房 · 点击展开租约" };
    }
    if (gateBox && lx >= gateBox.x && lx <= gateBox.x + gateBox.w && ly >= gateBox.y && ly <= gateBox.y + gateBox.h) {
      return { kind: "health", label: "门禁控制台 · 点击展开体检" };
    }
    if (roomTable && Math.hypot(lx - roomTable.x, ly - roomTable.y) <= roomTable.r + 6) {
      return {
        kind: "room",
        roomId: roomTable.activeRoom?.id || null,
        label: roomTable.activeRoom ? `进入研讨 · ${roomTable.activeRoom.title}` : "协作圆桌 · 点击新建研讨",
      };
    }
    return null;
  }

  function spawnPixelBurst(x, y, color) {
    for (let i = 0; i < 6; i++) {
      const ang = (i / 6) * Math.PI * 2 + 0.3;
      particles.push({
        x,
        y,
        vx: Math.cos(ang) * 26,
        vy: Math.sin(ang) * 22 - 12,
        life: 0.45,
        color,
      });
    }
  }

  canvas.addEventListener("pointermove", (ev) => {
    const { x, y } = pointerToLogical(ev);
    const hit = hitTest(x, y);
    hoverRaw = hit;
    if (hit) {
      const changed = hoverTarget?.label !== hit.label;
      hoverTarget = hit;
      hoverLeaveAt = 0;
      canvas.style.cursor = "pointer";
      if (changed) renderOverlay();
    } else {
      if (!hoverLeaveAt) hoverLeaveAt = performance.now();
      canvas.style.cursor = "default";
    }
  });

  canvas.addEventListener("pointerleave", () => {
    hoverRaw = null;
    if (!hoverLeaveAt) hoverLeaveAt = performance.now();
    canvas.style.cursor = "default";
  });

  canvas.addEventListener("click", (ev) => {
    const { x, y } = pointerToLogical(ev);
    const hit = hitTest(x, y);
    const p = getPalette(forceNight);
    hitstopUntil = performance.now() + 85;

    if (!hit) {
      const targetId = snap.selectedId && actors.has(snap.selectedId) ? snap.selectedId : desks[0]?.id;
      const a = targetId ? actors.get(targetId) : null;
      if (a) {
        a.tx = Math.max(16, Math.min(serverX - 16, x));
        a.ty = Math.max(WALL_H + 14, Math.min(LH - 10, y));
        a.wanderUntil = Date.now() + 2200;
        a.bounce = 0.7;
        spawnPixelBurst(x, y, p.ag);
      }
      return;
    }

    if (hit.kind === "member") {
      snap.selectedId = hit.id;
      const a = actors.get(hit.id);
      if (a) {
        a.bounce = 1;
        spawnPixelBurst(a.x, a.y - 12, p.warn);
      }
      renderFooter();
      renderOverlay();
      callbacks.onSelectMember?.(hit.id);
    } else if (hit.kind === "compute") {
      spawnPixelBurst(rackBox.x + rackBox.w / 2, rackBox.y + 20, p.cyan);
      callbacks.onToggleCompute?.();
    } else if (hit.kind === "health") {
      spawnPixelBurst(gateBox.x + gateBox.w / 2, gateBox.y + 20, p.ok);
      callbacks.onToggleHealth?.();
    } else if (hit.kind === "room") {
      spawnPixelBurst(roomTable.x, roomTable.y, p.warn);
      callbacks.onOpenRoom?.(hit.roomId);
    }
  });

  // --- 16-bit Pixel Art Drawing Routines ---

  function drawFloorsAndWalls(p) {
    // Upper & lower wainscoting wall
    px(0, 0, LW, 4, p.wallTop);
    px(0, 4, LW, 18, p.wallUpper);
    px(0, 22, LW, 2, p.wallTrim);
    px(0, 24, LW, 11, p.wallLower);
    px(0, 35, LW, 3, p.baseboard);

    // Warm wooden plank tiles (left studio)
    for (let y = WALL_H; y < LH; y += 8) {
      const row = Math.floor((y - WALL_H) / 8);
      for (let x = 0; x < serverX; x += 24) {
        const alt = (row + Math.floor(x / 24)) % 2 === 0;
        const ox = row % 2 === 0 ? 0 : 12;
        px(x, y, 24, 8, alt ? p.woodA : p.woodB);
        px(x, y + 7, 24, 1, p.woodSeam);
        px(x + ox, y, 1, 7, p.woodSeam);
        px(x + 4, y + 2, 7, 1, p.woodGrain);
        px(x + 14, y + 5, 6, 1, p.woodGrain);
      }
    }

    // Technical server room anti-static checkerboard floor (right)
    if (serverX < LW) {
      for (let y = WALL_H; y < LH; y += 10) {
        for (let x = serverX; x < LW; x += 10) {
          const alt = ((x - serverX) / 10 + (y - WALL_H) / 10) % 2 === 0;
          px(x, y, 10, 10, alt ? p.tileA : p.tileB);
        }
      }
      // Glass partition wall with metal frame
      px(serverX - 2, WALL_H, 4, LH - WALL_H, p.glassBg);
      px(serverX - 2, WALL_H, 1, LH - WALL_H, p.glassFrame);
      px(serverX + 1, WALL_H, 1, LH - WALL_H, p.glassEdge);
      // Partition diagonal sheen pixels
      for (let sy = WALL_H + 6; sy < LH - 8; sy += 24) {
        px(serverX - 1, sy, 2, 1, "#ffffff44");
        px(serverX, sy + 1, 1, 2, "#ffffff33");
      }
      // Doorway opening
      px(serverX - 2, 86, 4, 22, p.tileA);
      px(serverX - 2, 85, 4, 2, p.glassFrame);
      px(serverX - 2, 108, 4, 2, p.glassFrame);
    }

    // 2 Panoramic Pixel Windows with animated clouds / stars & moon
    const wins = [26, 104];
    for (const wx of wins) {
      const ww = 38;
      px(wx - 2, 7, ww + 4, 23, p.winFrame);
      px(wx, 9, ww, 10, p.skyTop);
      px(wx, 19, ww, 9, p.skyBot);
      if (p.dark) {
        // Twinkling pixel stars + crescent moon
        const blink = Math.floor(simTime * 2) % 2 === 0;
        px(wx + 6, 12, 1, 1, p.star);
        px(wx + 15, 16, 1, 1, blink ? p.star : "#94a3b8");
        px(wx + 29, 13, 1, 1, blink ? "#94a3b8" : p.star);
        px(wx + 23, 11, 4, 4, p.moon);
        px(wx + 25, 11, 3, 3, p.skyTop);
      } else {
        // Drifting fluffy pixel clouds
        const drift = Math.floor((simTime * 3 + wx) % 34);
        const cx = wx + ((drift) % (ww - 10));
        px(cx + 1, 13, 7, 3, p.cloud);
        px(cx, 15, 9, 2, p.cloud);
        px(wx + 24, 20, 8, 2, p.cloud);
      }
      // Mullion crossbars
      px(wx + Math.floor(ww / 2), 9, 1, 19, p.winFrame);
      px(wx, 19, ww, 1, p.winFrame);
      // Warm sun / cool moon diagonal floor beam
      ctx.fillStyle = p.beam;
      ctx.beginPath();
      ctx.moveTo(wx, WALL_H);
      ctx.lineTo(wx + ww, WALL_H);
      ctx.lineTo(wx + ww + 18, WALL_H + 34);
      ctx.lineTo(wx + 12, WALL_H + 34);
      ctx.closePath();
      ctx.fill();
    }

    // Bookshelf between wall & table
    const bsx = 72;
    px(bsx, 12, 24, 24, p.deskSide);
    px(bsx + 2, 14, 20, 6, p.deskLeg);
    px(bsx + 2, 22, 20, 6, p.deskLeg);
    px(bsx + 2, 30, 20, 4, p.deskLeg);
    for (let i = 0; i < 6; i++) {
      px(bsx + 3 + i * 3, 15, 2, 5, p.books[(i + 1) % p.books.length]);
      px(bsx + 3 + i * 3, 23, 2, 5, p.books[(i + 3) % p.books.length]);
    }

    // Whiteboard with mini pixel line chart
    const wbx = 160;
    px(wbx, 11, 44, 20, p.winFrame);
    px(wbx + 2, 13, 40, 16, p.dark ? "#1e293b" : "#f8fafc");
    px(wbx + 6, 23, 6, 1, p.ag);
    px(wbx + 12, 22, 6, 1, p.ag);
    px(wbx + 18, 19, 6, 1, p.ag);
    px(wbx + 24, 17, 6, 1, p.codex);
    px(wbx + 30, 16, 6, 1, p.codex);
    px(wbx + 36, 15, 2, 2, p.warn);

    // Pixel wall clock (hands move slowly)
    const clx = 218;
    const cly = 13;
    px(clx, cly, 12, 12, p.winFrame);
    px(clx + 2, cly + 2, 8, 8, p.dark ? "#1e293b" : "#ffffff");
    px(clx + 5, cly + 5, 2, 2, p.outline);
    px(clx + 5, cly + 3, 1, 3, p.danger);
    const tick = Math.floor(simTime) % 4;
    const hx = [0, 2, 0, -2][tick];
    const hy = [-2, 0, 2, 0][tick];
    px(clx + 6 + hx, cly + 5 + hy, 1, 1, p.outline);

    // AC / vent grille in server room wall
    if (serverX < LW) {
      px(266, 12, 54, 12, p.rackTop);
      px(268, 14, 50, 8, p.rackFace);
      for (let gx = 272; gx < 314; gx += 4) px(gx, 16, 2, 4, p.cyan);
    }
  }

  function drawPlant(x, y, p) {
    // Ground shadow
    px(x - 5, y + 6, 12, 3, p.shadow);
    // Terracotta pot
    px(x - 4, y + 1, 8, 6, p.pot);
    px(x + 2, y + 1, 2, 6, p.potShade);
    px(x - 5, y, 10, 2, p.pot);
    // Layered pixel foliage
    px(x - 6, y - 5, 5, 5, p.plantDark);
    px(x + 1, y - 6, 6, 5, p.plantDark);
    px(x - 4, y - 8, 8, 6, p.plantMid);
    px(x - 2, y - 10, 5, 4, p.plantLight);
    px(x + 2, y - 4, 3, 2, p.plantLight);
  }

  function drawCoffeeMachine(x, y, p) {
    px(x - 2, y + 10, 18, 3, p.shadow);
    px(x, y + 2, 14, 9, p.chair);
    px(x + 1, y, 12, 3, p.chairLight);
    px(x + 3, y + 4, 8, 5, p.outline);
    px(x + 10, y + 3, 2, 1, p.ok);
    // Tiny white cup with rising pixel steam
    px(x + 5, y + 6, 4, 3, p.mug);
    const st = Math.floor(simTime * 3) % 3;
    px(x + 6, y + 3 - st, 1, 2, p.steam);
  }

  function drawRoundTable(p) {
    const { x, y, r, activeRoom } = roomTable;
    // Woven geometric pixel carpet
    px(x - 36, y - 24, 72, 48, p.carpetOuter);
    px(x - 34, y - 22, 68, 44, p.carpetMid);
    px(x - 29, y - 17, 58, 34, p.carpetInner);
    // Gold corner accents
    px(x - 32, y - 20, 2, 2, p.carpetGold);
    px(x + 30, y - 20, 2, 2, p.carpetGold);
    px(x - 32, y + 18, 2, 2, p.carpetGold);
    px(x + 30, y + 18, 2, 2, p.carpetGold);

    // 4 pixel chairs tucked around
    const chairs = [
      [x - 24, y - 10],
      [x + 16, y - 10],
      [x - 24, y + 4],
      [x + 16, y + 4],
    ];
    for (const [cx, cy] of chairs) {
      px(cx, cy, 8, 8, p.chair);
      px(cx + 1, cy + 1, 6, 5, p.chairLight);
    }

    // Active meeting blinking golden pixel ring
    if (activeRoom) {
      const pulse = Math.floor(simTime * 3) % 2 === 0;
      const col = pulse ? p.warn : p.carpetGold;
      px(x - r - 2, y - 13, 2, 26, col);
      px(x + r, y - 13, 2, 26, col);
      px(x - r + 2, y - 15, (r - 2) * 2, 2, col);
      px(x - r + 2, y + 13, (r - 2) * 2, 2, col);
    }

    // 2.5D Pixel round table
    px(x - 18, y + 11, 36, 4, p.shadow);
    px(x - 19, y - 10, 38, 22, p.tableSide);
    px(x - 18, y - 12, 36, 20, p.tableTop);
    px(x - 16, y - 10, 32, 3, p.tableLight);
    // Tiny teapot + notebooks on table
    px(x - 10, y - 5, 6, 4, "#e2e8f0");
    px(x - 8, y - 6, 2, 1, p.ag);
    px(x + 6, y - 4, 5, 4, p.mug);
    px(x + 7, y - 3, 3, 2, p.coffee);
  }

  function drawDesk(d, p) {
    const accent = d.isLead ? p.lead : d.harness === "codex" ? p.codex : p.ag;
    const sel = snap.selectedId === d.id;

    // Ground shadow + desk legs
    px(d.x + 2, d.y + 15, d.w, 6, p.shadow);
    px(d.x + 3, d.y + 13, 3, 6, p.deskLeg);
    px(d.x + d.w - 6, d.y + 13, 3, 6, p.deskLeg);
    // Desk front & top surface
    px(d.x, d.y + 11, d.w, 5, p.deskSide);
    px(d.x, d.y, d.w, 12, p.deskTop);
    px(d.x + 1, d.y + 1, d.w - 2, 2, p.deskLight);
    if (sel) {
      px(d.x - 1, d.y - 1, d.w + 2, 1, accent);
      px(d.x - 1, d.y + 12, d.w + 2, 1, accent);
    }

    // Pixel dual monitor with animated code lines
    const mw = d.isLead ? 24 : 18;
    const mx = d.x + Math.floor((d.w - mw) / 2);
    px(mx, d.y - 8, mw, 10, p.outline);
    px(mx + 1, d.y - 7, mw - 2, 8, p.dark ? "#0f172a" : "#1e293b");
    px(mx + Math.floor(mw / 2) - 2, d.y + 2, 4, 2, p.chair);
    // Scrolling tiny pixel code bars
    const phase = Math.floor(simTime * 3 + d.idx);
    px(mx + 3, d.y - 5, 5 + (phase % 5), 1, accent);
    px(mx + 3, d.y - 3, 4 + ((phase + 2) % 7), 1, p.ok);
    px(mx + 3, d.y - 1, 6 + ((phase + 1) % 4), 1, p.warn);

    // Keyboard & mouse
    px(d.x + 13, d.y + 6, 15, 3, p.dark ? "#cbd5e1" : "#f8fafc");
    px(d.x + 30, d.y + 6, 3, 3, p.muted);

    // Hot coffee mug with 3-frame pixel steam
    px(d.x + 4, d.y + 5, 4, 4, p.mug);
    px(d.x + 5, d.y + 5, 2, 1, p.coffee);
    const st = Math.floor(simTime * 3 + d.idx) % 3;
    px(d.x + 5, d.y + 3 - st, 1, 1, p.steam);
  }

  function drawSprite(d, p) {
    const a = actors.get(d.id);
    if (!a) return;
    const walking = Math.hypot(a.tx - a.x, a.ty - a.y) > 1.5;
    const step = walking ? (Math.floor(simTime * 8 + a.phase) % 2) : 0;
    const jump = a.bounce > 0 ? Math.round(Math.sin(a.bounce * Math.PI) * 7) : 0;
    const breathe = !walking && Math.floor(simTime * 2 + a.phase) % 2 === 0 ? 0 : 1;
    const cx = Math.round(a.x);
    const cy = Math.round(a.y) - jump;

    const coat = d.isLead ? p.lead : d.harness === "codex" ? p.codex : p.ag;
    const coatDark = d.isLead ? p.leadDark : d.harness === "codex" ? p.codexDark : p.agDark;
    const hair = p.hair[d.idx % p.hair.length];
    const blink = Math.sin(simTime * 1.4 + a.phase) > 0.96;

    // Ground oval shadow
    px(cx - 5, Math.round(a.y) + 1, 10, 3, p.shadow);

    // Selection ring
    if (snap.selectedId === d.id) {
      px(cx - 7, Math.round(a.y), 14, 1, coat);
      px(cx - 7, Math.round(a.y) + 4, 14, 1, coat);
    }

    // Feet (2-frame walk animation)
    px(cx - 4, cy - 1 + (step ? -1 : 0), 3, 2, p.outline);
    px(cx + 1, cy - 1 + (step ? 0 : -1), 3, 2, p.outline);

    // Torso / Lab Coat with 1px dark outline
    px(cx - 5, cy - 8 + breathe, 10, 7, p.outline);
    px(cx - 4, cy - 7 + breathe, 8, 5, coat);
    px(cx + 2, cy - 7 + breathe, 2, 5, coatDark);
    // White shirt collar
    px(cx - 1, cy - 7 + breathe, 2, 2, "#f8fafc");

    // Head (10x9 crisp pixel head)
    px(cx - 5, cy - 17 + breathe, 10, 9, p.outline);
    px(cx - 4, cy - 15 + breathe, 8, 6, p.skin);
    px(cx - 4, cy - 10 + breathe, 8, 1, p.skinShade);

    // Hair cap + bangs
    px(cx - 5, cy - 18 + breathe, 10, 4, hair);
    px(cx - 4, cy - 14 + breathe, 2, 2, hair);
    px(cx + 2, cy - 14 + breathe, 2, 1, hair);

    // Rosy cheeks
    px(cx - 3, cy - 11 + breathe, 1, 1, "#f472b6");
    px(cx + 2, cy - 11 + breathe, 1, 1, "#f472b6");

    // Eyes (natural blink)
    if (!blink) {
      px(cx - 2, cy - 12 + breathe, 1, 2, p.outline);
      px(cx + 1, cy - 12 + breathe, 1, 2, p.outline);
    } else {
      px(cx - 2, cy - 11 + breathe, 1, 1, p.outline);
      px(cx + 1, cy - 11 + breathe, 1, 1, p.outline);
    }

    // Lead golden headphones
    if (d.isLead) {
      px(cx - 6, cy - 14 + breathe, 2, 4, p.warn);
      px(cx + 4, cy - 14 + breathe, 2, 4, p.warn);
      px(cx - 4, cy - 19 + breathe, 8, 1, p.warn);
    }
    // Codex editor pixel glasses
    if (d.harness === "codex") {
      px(cx - 3, cy - 12 + breathe, 3, 2, "#e2e8f055");
      px(cx, cy - 12 + breathe, 3, 2, "#e2e8f055");
      px(cx - 3, cy - 13 + breathe, 6, 1, p.outline);
    }
  }

  function drawComputeRack(p) {
    if (!rackBox || !snap.compute) return;
    const { x, y, w, h } = rackBox;
    const c = snap.compute;
    const g0 = c.gpu0?.status === "leased";
    const activeC = (c.colab?.activeAssignments || 0) > 0;

    // Tall 16-bit server twin cabinets
    px(x + 2, y + h - 2, w, 5, p.shadow);
    px(x, y, w, h, p.rackShell);
    px(x + 2, y + 2, w - 4, 4, p.rackTop);
    px(x + 3, y + 8, w - 6, h - 11, p.rackFace);

    // 4 blinking blade trays
    for (let i = 0; i < 4; i++) {
      const ty = y + 10 + i * 10;
      px(x + 5, ty, w - 10, 8, "#0b1120");
      const ledSeq = Math.floor(simTime * 4 + i * 2);
      const col1 = i === 3 ? p.danger : i === 1 && g0 ? p.warn : p.ok;
      px(x + 7, ty + 2, 2, 2, ledSeq % 2 === 0 ? col1 : "#334155");
      px(x + 11, ty + 2, 2, 2, activeC && ledSeq % 3 === 0 ? p.cyan : "#334155");
      px(x + 15, ty + 2, 2, 2, p.ok);
      // Mini bar graph
      const barW = i === 0 ? (activeC ? 34 : 10) : i === 1 ? (g0 ? 38 : 6) : i === 2 ? 22 : 0;
      if (barW > 0) px(x + 22, ty + 3, Math.min(40, barW), 2, i === 1 && g0 ? p.warn : p.cyan);
      else px(x + 22, ty + 3, 28, 2, "#7f1d1d");
    }
  }

  function drawGateConsole(p) {
    if (!gateBox || !snap.health) return;
    const { x, y, w, h } = gateBox;
    const healthy = !snap.health.evolve || snap.health.evolve.lastStatus === "healthy";
    px(x + 2, y + h - 2, w, 5, p.shadow);
    px(x, y, w, h, p.gateShell);
    px(x + 2, y + 2, w - 4, h - 18, p.gateScreen);
    // Moving laser scan bar
    const scanY = y + 3 + (Math.floor(simTime * 10) % Math.max(8, h - 24));
    px(x + 3, scanY, w - 6, 1, healthy ? p.ok : p.warn);
    // Pixel shield icon
    const sx = x + Math.floor(w / 2) - 4;
    const sy = y + 6;
    px(sx, sy, 8, 7, healthy ? p.ok : p.warn);
    px(sx + 2, sy + 7, 4, 2, healthy ? p.ok : p.warn);
    px(sx + 2, sy + 3, 4, 2, p.gateScreen);
    // Status LEDs at base
    px(x + 8, y + h - 10, 3, 3, healthy ? p.ok : p.warn);
    px(x + 14, y + h - 10, 3, 3, p.cyan);
  }

  function drawPixelDataStream(p) {
    if (!rackBox || !snap.compute) return;
    for (const d of desks) {
      if (!d.lease) continue;
      const sx = rackBox.x;
      const sy = rackBox.y + 24;
      const ex = d.x + d.w;
      const ey = d.y + 6;
      const col = d.lease === "GPU0" ? p.warn : p.cyan;
      const dots = 6;
      for (let i = 0; i < dots; i++) {
        const t = (simTime * 0.6 + i / dots + d.idx * 0.13) % 1;
        const dx = sx + (ex - sx) * t;
        const dy = sy + (ey - sy) * t - Math.sin(t * Math.PI) * 14;
        px(dx, dy, 2, 2, col);
      }
    }
  }

  function draw() {
    const p = getPalette(forceNight);
    ctx.imageSmoothingEnabled = false;
    drawFloorsAndWalls(p);
    drawPlant(8, LH - 14, p);
    drawPlant(serverX - 18, LH - 14, p);
    drawCoffeeMachine(serverX - 38, 42, p);
    drawRoundTable(p);
    drawComputeRack(p);
    drawGateConsole(p);
    drawPixelDataStream(p);

    for (const d of desks) drawDesk(d, p);
    const sorted = [...desks].sort((a, b) => (actors.get(a.id)?.y || 0) - (actors.get(b.id)?.y || 0));
    for (const d of sorted) drawSprite(d, p);

    // Pixel click sparkle bursts
    for (const pt of particles) {
      px(pt.x, pt.y, 2, 2, pt.color);
    }
  }

  function tick(ts) {
    if (!active || document.hidden || REDUCED_MQ?.matches) {
      rafId = null;
      draw();
      return;
    }
    const dt = lastTs ? Math.min(0.05, (ts - lastTs) / 1000) : 0.016;
    lastTs = ts;

    if (!hoverRaw && hoverLeaveAt && ts - hoverLeaveAt > COYOTE_MS) {
      hoverTarget = null;
      hoverLeaveAt = 0;
      renderOverlay();
    }

    if (ts >= hitstopUntil) {
      simTime += dt;
      const now = Date.now();
      let moved = false;
      for (const a of actors.values()) {
        if (now > a.wanderUntil) {
          a.tx = a.homeX;
          a.ty = a.homeY;
        }
        const dx = a.tx - a.x;
        const dy = a.ty - a.y;
        if (Math.abs(dx) > 0.3 || Math.abs(dy) > 0.3) {
          a.x += dx * Math.min(1, dt * 5);
          a.y += dy * Math.min(1, dt * 5);
          moved = true;
        }
        if (a.bounce > 0) a.bounce = Math.max(0, a.bounce - dt * 3.5);
      }
      for (const pt of particles) {
        pt.x += pt.vx * dt;
        pt.y += pt.vy * dt;
        pt.vy += 45 * dt;
        pt.life -= dt;
      }
      particles = particles.filter((pt) => pt.life > 0);
      if (moved) renderOverlay();
    }

    draw();
    rafId = requestAnimationFrame(tick);
  }

  function startLoop() {
    if (!active || document.hidden || rafId !== null) return;
    if (REDUCED_MQ?.matches) {
      draw();
      return;
    }
    lastTs = 0;
    rafId = requestAnimationFrame(tick);
  }

  function stopLoop() {
    if (rafId !== null) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }
  }

  const onVis = () => {
    if (document.hidden) stopLoop();
    else startLoop();
  };
  document.addEventListener("visibilitychange", onVis);
  DARK_MQ?.addEventListener?.("change", () => draw());

  function update(next = {}) {
    snap = {
      members: Array.isArray(next.members) ? next.members : [],
      lanes: Array.isArray(next.lanes) ? next.lanes : [],
      lead: next.lead || null,
      rooms: Array.isArray(next.rooms) ? next.rooms : [],
      compute: next.compute || null,
      health: next.health || null,
      selectedId: next.selectedId ?? snap.selectedId ?? null,
    };
    computeLayout();
    renderFooter();
    draw();
  }

  function setActive(flag) {
    active = !!flag;
    if (active) {
      computeLayout();
      draw();
      startLoop();
    } else {
      stopLoop();
    }
  }

  function resize() {
    draw();
    renderOverlay();
  }

  function destroy() {
    stopLoop();
    document.removeEventListener("visibilitychange", onVis);
  }

  return { rootEl, update, setActive, resize, destroy };
}
