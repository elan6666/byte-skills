#!/usr/bin/env node
// Read-only router and integrity checker for the vendored pstack method pack.
// Default commands never access the network; only `check-update` queries GitHub.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const PSTACK_DIR = fileURLToPath(new URL("../references/pstack", import.meta.url));
const MANIFEST_FILE = join(PSTACK_DIR, "manifest.json");
const UPSTREAM_FILE = join(PSTACK_DIR, "UPSTREAM.json");
const UPDATE_URL = "https://api.github.com/repos/cursor/plugins/commits?path=pstack&per_page=1";

function readJson(file) {
  return JSON.parse(readFileSync(file, "utf8"));
}

function sha256File(file) {
  return createHash("sha256").update(readFileSync(file)).digest("hex");
}

function findNamed(dir, targetName, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) findNamed(full, targetName, out);
    else if (entry.name === targetName) out.push(full);
  }
  return out;
}

function cmdList(args) {
  let mode = null;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--mode" && args[i + 1]) {
      mode = args[++i].toLowerCase();
    } else if (args[i].startsWith("--mode=")) {
      mode = args[i].slice("--mode=".length).toLowerCase();
    }
  }
  const manifest = readJson(MANIFEST_FILE);
  const rows = manifest.entries
    .filter((e) => !mode || e.byteMode === mode)
    .map((e) => ({
      name: e.name,
      kind: e.kind,
      byteMode: e.byteMode,
      use: e.use,
      file: e.file,
    }));
  console.log(JSON.stringify({ mode, count: rows.length, entries: rows }, null, 2));
}

function cmdRoute(args) {
  const query = args.join(" ").trim();
  const q = query.toLowerCase();
  if (!q) {
    console.log(
      JSON.stringify({
        query,
        matches: [],
        note: "未提供任务描述，交由当前代理结合 byte-do 模式自行判断。",
      }, null, 2),
    );
    return;
  }
  const manifest = readJson(MANIFEST_FILE);
  const scored = [];
  for (const entry of manifest.entries) {
    let score = 0;
    const hitTriggers = [];
    for (const trig of entry.triggers || []) {
      const t = String(trig).toLowerCase();
      if (t && q.includes(t)) {
        score += 1 + Math.min(t.length, 24) / 24;
        hitTriggers.push(trig);
      }
    }
    if (score > 0) {
      scored.push({
        name: entry.name,
        kind: entry.kind,
        file: join("skills/byte-do/references/pstack", entry.file),
        byteMode: entry.byteMode,
        score: Number(score.toFixed(3)),
        matchedTriggers: hitTriggers,
      });
    }
  }
  scored.sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  const matches = scored.slice(0, 3);
  const out = matches.length
    ? { query, matches }
    : {
        query,
        matches: [],
        note: "未命中预设触发词，交由当前代理结合 byte-do 模式自行判断。",
      };
  console.log(JSON.stringify(out, null, 2));
}

function cmdPath(args) {
  const name = args[0];
  if (!name) {
    console.error("Usage: pstack.mjs path <name>");
    process.exit(2);
  }
  const manifest = readJson(MANIFEST_FILE);
  const entry = manifest.entries.find((e) => e.name === name);
  if (!entry) {
    console.error(`Unknown pstack entry: ${name}`);
    process.exit(1);
  }
  const abs = resolve(PSTACK_DIR, entry.file);
  if (!existsSync(abs) || !statSync(abs).isFile()) {
    console.error(`Missing vendored file: ${abs}`);
    process.exit(1);
  }
  console.log(abs);
}

function cmdVerify() {
  const errors = [];
  const stray = findNamed(PSTACK_DIR, "SKILL.md");
  if (stray.length) {
    errors.push(`Found forbidden SKILL.md files: ${stray.join(", ")}`);
  }
  if (!existsSync(UPSTREAM_FILE)) {
    errors.push("Missing UPSTREAM.json");
  } else {
    const meta = readJson(UPSTREAM_FILE);
    for (const rec of meta.files || []) {
      const full = join(PSTACK_DIR, rec.file);
      if (!existsSync(full)) {
        errors.push(`Missing file: ${rec.file}`);
        continue;
      }
      const actual = sha256File(full);
      if (actual !== rec.vendoredSha256) {
        errors.push(`Hash mismatch: ${rec.file} (${actual} != ${rec.vendoredSha256})`);
      }
    }
    const manifest = readJson(MANIFEST_FILE);
    for (const e of manifest.entries || []) {
      const full = join(PSTACK_DIR, e.file);
      if (!existsSync(full)) errors.push(`Manifest entry missing on disk: ${e.file}`);
    }
  }
  if (errors.length) {
    console.error(JSON.stringify({ ok: false, errors }, null, 2));
    process.exit(1);
  }
  const meta = readJson(UPSTREAM_FILE);
  console.log(
    JSON.stringify({
      ok: true,
      commit: meta.commit,
      fileCount: meta.fileCount,
      straySkillMd: 0,
    }, null, 2),
  );
}

async function cmdCheckUpdate() {
  const meta = readJson(UPSTREAM_FILE);
  const pinnedCommit = meta.commit;
  const pinnedDate = meta.date;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    const res = await fetch(UPDATE_URL, {
      signal: controller.signal,
      headers: {
        Accept: "application/vnd.github+json",
        "User-Agent": "byte-skills-pstack-check",
      },
    });
    clearTimeout(timer);
    if (!res.ok) throw Error(`HTTP ${res.status}`);
    const data = await res.json();
    const latest = Array.isArray(data) ? data[0] : null;
    if (!latest?.sha) throw Error("Empty commit response");
    const latestDate = latest.commit?.committer?.date || latest.commit?.author?.date || null;
    const pinnedTs = pinnedDate ? Date.parse(pinnedDate) : 0;
    const latestTs = latestDate ? Date.parse(latestDate) : 0;
    const status =
      latest.sha === pinnedCommit || (pinnedTs && latestTs && latestTs <= pinnedTs)
        ? "up_to_date"
        : "update_available";
    console.log(
      JSON.stringify(
        {
          status,
          pinnedRepoCommit: pinnedCommit,
          pinnedDate,
          latestPstackCommit: latest.sha,
          latestPstackDate: latestDate,
          latestMessage: latest.commit?.message?.split("\n")[0] || "",
          note: "仅只读检查，绝不自动拉取或覆盖。",
        },
        null,
        2,
      ),
    );
  } catch (err) {
    console.log(
      JSON.stringify(
        {
          status: "unknown",
          pinnedRepoCommit: pinnedCommit,
          reason: err?.message || "network unavailable",
          note: "联网检查失败，保留固定内嵌版本。",
        },
        null,
        2,
      ),
    );
  }
}

function usage() {
  console.error(`Usage:
  node pstack.mjs list [--mode <mode>]
  node pstack.mjs route "<task text>"
  node pstack.mjs path <name>
  node pstack.mjs verify
  node pstack.mjs check-update`);
  process.exit(2);
}

const [cmd, ...rest] = process.argv.slice(2);
if (cmd === "list") cmdList(rest);
else if (cmd === "route") cmdRoute(rest);
else if (cmd === "path") cmdPath(rest);
else if (cmd === "verify") cmdVerify();
else if (cmd === "check-update") await cmdCheckUpdate();
else usage();
