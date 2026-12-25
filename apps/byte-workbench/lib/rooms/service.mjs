import { join } from "node:path";
import { EventEmitter } from "node:events";
import { randomUUID } from "node:crypto";
import { demoProject } from "../demo.mjs";
import { host, roomRoster, demoRoster } from "./roster.mjs";
import { RoomStore, check } from "./store.mjs";
import { roomConfig } from "./config.mjs";
import { roomMcp, body } from "./mcp.mjs";

function sample() {
  const db = new RoomStore(":memory:", () => demoRoster);
  const [a, b, c] = demoRoster.people.map((p) => p.id);
  function start(title, members, messages) {
    const { roomId } = db.write(host, "create", { requestId: randomUUID(), title, members });
    for (const [actor, text, mention, replyTo] of messages)
      db.write(actor, "post", { roomId, text, mention, replyTo, requestId: randomUUID() });
  }
  start(
    "核对数据切分",
    [a, b],
    [
      [a, "两份结果用的是同一版切分吗？", b],
      [b, "我先核对切分编号和样本数。", null, 1],
    ],
  );
  start(
    "如何判断新方法值得保留？",
    [a, b, c],
    [
      [host, "这次只讨论评估方案。什么证据会让大家改变判断？"],
      [a, "我建议先比较相同数据和预算下的简单基线。", b],
      [b, "同意。还要单独看表现变差的场景，避免平均值掩盖问题。", null, 2],
      [c, "我会把两种判断分别列出来，标清哪些已有证据，哪些还待验证。"],
    ],
  );
  return db;
}

export function createRooms({ root, home, send, notify, desktop = false, wakeTtlMs }) {
  const config = root ? roomConfig(home, root) : null;
  const storeOptions = wakeTtlMs === undefined ? undefined : { wakeTtlMs };
  const live =
    config &&
    new RoomStore(join(config.dir, "rooms.sqlite"), () => roomRoster(config.root), storeOptions);
  const changes = new EventEmitter();
  let demo,
    stopping = false;
  const readers = new Map();

  function waiting(roomId, actor) {
    const times = readers.get(roomId + ":" + actor);
    return times?.size ? Math.max(...times.values()) : 0;
  }

  function isNoProject(memberId) {
    return !!config && memberId.startsWith("antigravity:app:") && config.noProject().includes(memberId);
  }

  function canDispatchTarget(lead, target) {
    if (target.startsWith("codex:app:")) return true;
    if (target.startsWith("antigravity:app:")) {
      return Boolean(lead?.startsWith("antigravity:app:") && !isNoProject(target));
    }
    return false;
  }

  function dispatch(store, actor, { roomId, target, ticket, result, checkOnly }) {
    check(
      !stopping &&
        store === live &&
        typeof target === "string" &&
        (target.startsWith("codex:app:") || target.startsWith("antigravity:app:")) &&
        actor !== target,
    );
    const { lead } = store.roster();
    const targetIsCodex = target.startsWith("codex:app:");
    const targetIsAg = target.startsWith("antigravity:app:");
    if (targetIsCodex) {
      check(actor === host || (actor.startsWith("codex:app:") && actor === lead));
    } else if (targetIsAg) {
      check(actor === host || (actor.startsWith("antigravity:app:") && actor === lead));
      check(!isNoProject(target), "No Project 会话不支持同项目原生 send_message 转发");
    }
    if (checkOnly === true) {
      check(typeof ticket === "string");
      let roster;
      try {
        roster = store.access(actor, true);
      } catch {
        return { ready: false };
      }
      let room;
      try {
        room = store.room(actor, roomId);
      } catch {
        return { ready: false };
      }
      if (
        room.closed ||
        !roster.active.some((m) => m.id === target) ||
        !room.members.some((m) => m.id === target) ||
        waiting(roomId, target) > Date.now()
      )
        return { ready: false };
      return { ready: store.delivery.checkClaim(actor, roomId, target, ticket) };
    }
    if (ticket !== undefined || result !== undefined) {
      const room = store.room(actor, roomId);
      if (room.closed) {
        const prev = store.db
          .prepare("SELECT route FROM room_delivery WHERE room=? AND target=? AND dispatcher=? AND ticket=?")
          .get(roomId, target, actor, ticket);
        if (prev?.route === "unknown") return { result: "unknown", closed: true };
      }
      // Allow settling an already-claimed ticket even if the project was paused mid-flight.
      return store.delivery.settle(actor, roomId, target, ticket, result);
    }
    const { active } = store.access(actor, true);
    const room = store.room(actor, roomId);
    if (room.closed) return { event: null, closed: true };
    check(active.some((m) => m.id === target) && room.members.some((m) => m.id === target));
    if (waiting(roomId, target) > Date.now()) return { event: null, waiting: true };
    return { event: store.delivery.claim(actor, roomId, target) };
  }

  async function awaitMessage(project, room, actor, seconds, response) {
    const key = room + ":" + actor,
      id = randomUUID(),
      times = readers.get(key) ?? new Map();
    times.set(id, Date.now() + seconds * 1000);
    readers.set(key, times);
    notify(project);
    try {
      await wait(room, seconds, response);
    } finally {
      times.delete(id);
      if (!times.size) readers.delete(key);
      notify(project);
    }
  }

  function wait(roomId, seconds, response) {
    return new Promise((resolve) => {
      if (response.destroyed || stopping) return resolve();
      const timer = setTimeout(done, Math.max(1, seconds * 1000));
      function done() {
        clearTimeout(timer);
        changes.off(roomId, done);
        changes.off("shutdown", done);
        response.off("close", done);
        resolve();
      }
      changes.once(roomId, done);
      changes.once("shutdown", done);
      response.once("close", done);
    });
  }

  async function call(project, actor, op, args, response) {
    const store = project === demoProject.id ? (demo ??= sample()) : live;
    const seconds = args.waitSeconds ?? 0;
    check(Number.isInteger(seconds) && seconds >= 0 && seconds <= 25, "等待时间超出范围");
    if (op === "dispatch") {
      let result = dispatch(store, actor, args);
      if (seconds && args.ticket === undefined && args.result === undefined && !args.checkOnly) {
        const deadline = Date.now() + seconds * 1000;
        while (
          result.event === null &&
          !result.waiting &&
          !result.closed &&
          !response.destroyed &&
          !stopping
        ) {
          const remaining = deadline - Date.now();
          if (remaining <= 0) break;
          await wait(args.roomId, remaining / 1000, response);
          if (response.destroyed || stopping) return;
          result = dispatch(store, actor, args);
        }
      }
      if (result.event || result.result) notify(project);
      return result;
    }
    if (desktop && config && store === live && actor === host && op === "noProject") {
      const { member, enable } = args;
      const { active } = store.access(actor, enable === true);
      check(
        typeof enable === "boolean" && typeof member === "string" && member.startsWith("antigravity:app:"),
      );
      if (enable) check(active.some((m) => m.id === member));
      config.setNoProject(member, enable);
      return { member, enable };
    }
    if (op === "list") {
      const listResult = store.list(actor, args);
      if (config && store === live && actor === host) {
        const approved = config.noProject();
        for (const p of listResult.people)
          if (p.harness === "antigravity") p.noProject = approved.includes(p.id);
      }
      return listResult;
    }
    if (op === "read") {
      let page = store.read(actor, args);
      if (!page.messages.length && !page.room.closed && seconds) {
        await awaitMessage(project, page.room.id, actor, seconds, response);
        if (response.destroyed) return;
        page = store.read(actor, args); // Recheck membership and pause after waiting.
      }
      for (const m of page.room.members) m.waitingUntil = waiting(page.room.id, m.id);
      if (actor !== host && page.messages.length) notify(project);
      return page;
    }
    if (op === "post" && store === demo && args.wake)
      throw Error("示例空间未连接原会话，不能请求唤醒");
    const targetWaiting =
      op === "post" && !!(args.mention && waiting(args.roomId, args.mention) > Date.now());
    const canCoordinatorDispatch =
      op === "post" && store === live && !!args.mention
        ? canDispatchTarget(store.roster().lead, args.mention)
        : null;
    const result = store.write(actor, op, args, { targetWaiting, canCoordinatorDispatch });
    if (!result.replay) {
      changes.emit(result.roomId);
      notify(project);
    }
    return result;
  }

  const mcp = config && roomMcp(config.keys, (...args) => call(config.id, ...args), send);
  return {
    project: config?.id ?? null,
    publish(port) {
      config?.publish(port);
    },
    shutdown() {
      stopping = true;
      live?.delivery.stop();
      changes.emit("shutdown");
    },
    close() {
      demo?.close();
      live?.close();
    },
    async handle(url, req, res) {
      if (config && url.pathname === "/mcp/rooms/" + config.id) return mcp(req, res);
      if (url.pathname !== "/api/rooms") return send(res, 404, { error: "未启用研讨室" });
      const project = url.searchParams.get("project");
      if (project !== demoProject.id) {
        if (!config || project !== config.id) return send(res, 403, { error: "该项目未启用研讨室" });
        if (req.headers.authorization !== "Bearer " + config.keys.operator)
          return send(res, 403, { error: "请从本机专用入口 open.html 进入研讨室" });
      }
      if (req.method !== "POST" || req.headers.origin !== "http://" + req.headers.host)
        return send(res, 403, { error: "限本机工作台访问" });
      const { op, ...args } = await body(req);
      send(res, 200, await call(project, host, op, args, res));
    },
  };
}
