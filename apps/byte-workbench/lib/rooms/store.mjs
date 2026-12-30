import { Deliveries } from "./delivery.mjs";
import { randomUUID } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import { hash } from "../files.mjs";
import { host } from "./roster.mjs";

export function check(condition, message = "无权访问该研讨室") {
  if (!condition) throw Error(message);
}

function content(text, max) {
  check(typeof text === "string" && text.trim() && text.length <= max, "内容为空或过长");
  return text.trim();
}

export class RoomStore {
  constructor(path, roster, options = {}) {
    this.roster = roster;
    this.db = new DatabaseSync(path);
    this.db.exec(`
      PRAGMA busy_timeout=2000;
      PRAGMA foreign_keys=ON;
      CREATE TABLE IF NOT EXISTS rooms(
        id TEXT PRIMARY KEY, title TEXT NOT NULL, created INTEGER NOT NULL,
        creator TEXT NOT NULL, closed INTEGER, summary TEXT
      );
      CREATE TABLE IF NOT EXISTS members(
        room TEXT REFERENCES rooms(id), actor TEXT NOT NULL, label TEXT NOT NULL,
        fetched INTEGER DEFAULT 0, PRIMARY KEY(room,actor)
      );
      CREATE TABLE IF NOT EXISTS posts(
        room TEXT REFERENCES rooms(id), seq INTEGER, actor TEXT NOT NULL,
        text TEXT NOT NULL, mention TEXT, replyTo INTEGER, at INTEGER NOT NULL,
        PRIMARY KEY(room,seq)
      );
      CREATE TABLE IF NOT EXISTS requests(
        actor TEXT, id TEXT, digest TEXT NOT NULL, result TEXT NOT NULL,
        PRIMARY KEY(actor,id)
      );
    `);
    this.delivery = new Deliveries(this.db, options);
  }

  close() {
    this.db.close();
  }

  access(actor, write = false) {
    const { people, locked, lead = null } = this.roster();
    const active = people.filter((p) => !p.paused);
    if (actor !== host) check(!locked && active.some((p) => p.id === actor));
    if (write) check(!locked, "项目暂停或仅收尾，研讨室只读");
    return { people, active, locked, lead };
  }

  room(actor, id) {
    check(typeof id === "string");
    const row = this.db.prepare("SELECT * FROM rooms WHERE id=?").get(id);
    check(row);
    const members = this.db
      .prepare("SELECT actor AS id,label,fetched FROM members WHERE room=? ORDER BY rowid")
      .all(id);
    check(actor === host || members.some((m) => m.id === actor));
    const { last, lastAt } = this.db
      .prepare("SELECT coalesce(max(seq),0) AS last, max(at) AS lastAt FROM posts WHERE room=?")
      .get(id);
    return { ...row, members, last, lastAt: lastAt ?? row.created };
  }

  list(actor, { before } = {}) {
    const { people, active, locked, lead } = this.access(actor);
    const operator = actor === host;
    const cursor = before ?? Number.MAX_SAFE_INTEGER;
    check(Number.isSafeInteger(cursor) && cursor > 0, "房间游标无效");
    const rows = this.db
      .prepare(
        `SELECT rowid AS position,id FROM rooms
      WHERE rowid < ? AND (?=? OR EXISTS
        (SELECT 1 FROM members WHERE room=rooms.id AND actor=?))
      ORDER BY rowid DESC LIMIT ?`,
      )
      .all(cursor, actor, host, actor, operator ? -1 : 13);
    const nextBefore = !operator && rows.length > 12 ? rows[11].position : null;
    const rooms = (nextBefore ? rows.slice(0, 12) : rows).map((r) => {
      const { id, title, created, closed, members, last, lastAt } = this.room(actor, r.id);
      // The index never sends other discussions' posts or minutes to the model.
      if (operator) return { id, title, created, closed, last, lastAt, members };
      const fetchedThrough = members.find((m) => m.id === actor).fetched;
      const pending = this.delivery.pendingInfo(id, actor);
      return {
        id,
        title,
        closed,
        last,
        fetchedThrough,
        lastMention: pending.lastMention,
        pendingMentions: pending.pendingCount,
        members: members.map((m) => m.id),
      };
    });
    return operator
      ? { actor, locked, lead, people, rooms, nextBefore }
      : { actor, locked, people: active, rooms, nextBefore };
  }

  read(actor, { roomId, after }) {
    this.access(actor);
    const room = this.room(actor, roomId);
    // Without a cursor, resume at the recent window. Explicit cursors never skip posts.
    const latest = after === undefined;
    const start = latest ? 0 : after;
    check(Number.isSafeInteger(start) && start >= 0 && start <= room.last, "消息游标无效");
    const messages = [];
    let size = 0;
    for (const row of this.db
      .prepare(
        `SELECT seq,actor,text,mention,replyTo,at FROM posts
      WHERE room=? AND seq>? AND seq<=? ORDER BY seq ${latest ? "DESC" : "ASC"} LIMIT 12`,
      )
      .all(room.id, start, room.last)) {
      size += row.text.length;
      if (size > 12000) break;
      messages.push(row);
    }
    if (latest) messages.reverse();
    const cursor = latest && messages.length ? messages[0].seq - 1 : start;
    const next = messages.at(-1)?.seq ?? cursor;
    if (actor !== host && messages.length)
      this.db
        .prepare("UPDATE members SET fetched=max(fetched,?) WHERE room=? AND actor=?")
        .run(next, room.id, actor);
    this.delivery.page(roomId, messages, actor);
    return { room, messages, after: cursor, next, more: next < room.last };
  }

  write(actor, op, args, runtime = {}) {
    const { active } = this.access(actor, true);
    const { requestId, ...payload } = args;
    check(typeof requestId === "string" && /^[a-zA-Z0-9_-]{8,96}$/.test(requestId), "需要唯一的请求编号");
    const digest = hash({ op, payload });
    this.db.exec("BEGIN IMMEDIATE");
    try {
      const previous = this.db
        .prepare("SELECT digest,result FROM requests WHERE actor=? AND id=?")
        .get(actor, requestId);
      if (previous) {
        check(previous.digest === digest, "请求编号已用于不同内容");
        this.db.exec("COMMIT");
        return { ...JSON.parse(previous.result), replay: true };
      }
      const result =
        op === "create" ? this.create(actor, active, payload) : this.change(actor, op, payload, runtime);
      this.db
        .prepare("INSERT INTO requests VALUES(?,?,?,?)")
        .run(actor, requestId, digest, JSON.stringify(result));
      this.db.exec("COMMIT");
      return result;
    } catch (error) {
      this.db.exec("ROLLBACK");
      throw error;
    }
  }

  create(actor, active, { title, members }) {
    check(
      Array.isArray(members) && members.length >= 2 && new Set(members).size === members.length,
      "至少选择两个不同的会话",
    );
    check(actor === host || members.includes(actor), "发起者须在场");
    const roomId = randomUUID();
    this.db
      .prepare("INSERT INTO rooms(id,title,created,creator) VALUES(?,?,?,?)")
      .run(roomId, content(title, 96), Date.now(), actor);
    for (const id of members) {
      const member = active.find((p) => p.id === id);
      check(member, "只能邀请项目中可用的 App 会话");
      this.db.prepare("INSERT INTO members(room,actor,label) VALUES(?,?,?)").run(roomId, id, member.label);
    }
    return { roomId };
  }

  change(actor, op, { roomId, text, mention = null, replyTo = null, summary, wake, seq: receiptSeq }, runtime = {}) {
    const room = this.room(actor, roomId);
    check(!room.closed, "研讨已结束");
    if (op === "ack" || op === "review") return this.delivery.receipt(actor, op, roomId, receiptSeq);
    if (op === "close") {
      check(actor === host, "仅工作台主持人可结束研讨");
      this.db
        .prepare("UPDATE rooms SET closed=?,summary=? WHERE id=?")
        .run(Date.now(), content(summary, 2000), roomId);
      this.delivery.stop(roomId);
      return { roomId, closed: true };
    }
    check(op === "post", "未知操作");
    check(
      mention === null ||
        (room.members.some((m) => m.id === mention) &&
          this.access(actor).active.some((m) => m.id === mention)),
      "只能点名在场会话",
    );
    check(
      replyTo === null || (Number.isSafeInteger(replyTo) && replyTo > 0 && replyTo <= room.last),
      "只能引用本室已有消息",
    );
    const seq = room.last + 1;
    this.db
      .prepare("INSERT INTO posts VALUES(?,?,?,?,?,?,?)")
      .run(roomId, seq, actor, content(text, 3000), mention, replyTo, Date.now());
    this.delivery.post(actor, roomId, seq, {
      mention,
      replyTo,
      wake,
      targetWaiting: !!runtime.targetWaiting,
      canCoordinatorDispatch: runtime.canCoordinatorDispatch ?? null,
    });
    return { roomId, seq };
  }
}
