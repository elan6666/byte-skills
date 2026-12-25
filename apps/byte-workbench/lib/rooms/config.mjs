import { randomBytes } from "node:crypto";
import { existsSync, lstatSync, mkdirSync, realpathSync, writeFileSync, renameSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { hash, json } from "../files.mjs";
import { readNoProject } from "./no-project.mjs";
import { check } from "./store.mjs";

const token = () => randomBytes(32).toString("hex");
const quote = (s) => "'" + s.replaceAll("'", "'\\''") + "'";

// Prepare local, owner-only snippets. Never edit either host's settings.
export function roomConfig(home, root) {
  root = realpathSync(root);
  const id = hash(root).slice(0, 24);
  const dir = join(home, ".config/byte-workbench/rooms", id);
  mkdirSync(dir, { recursive: true, mode: 0o700 });
  const stat = lstatSync(dir);
  check(
    stat.isDirectory() &&
      stat.uid === process.getuid() &&
      !(stat.mode & 0o077) &&
      realpathSync(dir) === join(realpathSync(home), ".config/byte-workbench/rooms", id),
    "研讨室配置目录需要仅本人可读写",
  );
  const save = (file, value) => {
    const tmp = join(dir, token());
    writeFileSync(tmp, typeof value === "string" ? value : JSON.stringify(value, null, 2), {
      mode: 0o600,
      flag: "wx",
    });
    renameSync(tmp, join(dir, file));
  };
  const noProject = () => readNoProject(dir);
  const file = join(dir, "keys.json");
  if (!existsSync(file))
    writeFileSync(
      file,
      JSON.stringify({
        codex: token(),
        antigravity: token(),
        operator: token(),
        key: token(),
      }),
      { flag: "wx", mode: 0o600 },
    );
  check(lstatSync(file).isFile() && !(lstatSync(file).mode & 0o077), "研讨室密钥文件权限不正确");
  const keys = json(file);
  for (const k of ["codex", "antigravity", "operator", "key"])
    check(/^[0-9a-f]{64}$/.test(keys[k]), "研讨室密钥格式错误");
  return {
    id,
    root,
    keys,
    dir,
    noProject,
    setNoProject(member, enable) {
      const ids = new Set(noProject());
      if (enable) ids.add(member);
      else ids.delete(member);
      check(ids.size <= 128, "请先解除不用的 No Project 授权");
      save("no-project.json", [...ids]);
    },
    publish(port) {
      const base = "http://127.0.0.1:" + port;
      const url = base + "/mcp/rooms/" + id;
      const hook = fileURLToPath(new URL("./antigravity.mjs", import.meta.url));
      save(
        "codex.toml",
        `[mcp_servers.byte_rooms]
url = "${url}"
http_headers = { Authorization = "Bearer ${keys.codex}" }
tool_timeout_sec = 45
`,
      );
      const agServer = {
        mcpServers: {
          byte_rooms: {
            url,
            serverUrl: url,
            headers: { Authorization: "Bearer " + keys.antigravity },
            tools: Object.fromEntries(
              ["room_list", "room_read", "room_post", "room_create", "room_ack", "room_dispatch"].map(
                (k) => [k, { eager: k === "room_read" }],
              ),
            ),
          },
        },
      };
      save("antigravity.json", agServer);
      save("hook-key.json", { root, key: keys.key });
      const command = [process.execPath, hook, join(dir, "hook-key.json")].map(quote).join(" ");
      const reminder = fileURLToPath(new URL("./reminder.mjs", import.meta.url));
      const before = [process.execPath, reminder, dir, root].map(quote).join(" ");
      const hooksConfig = {
        "byte-rooms": {
          PreInvocation: [{ type: "command", command: before, timeout: 3 }],
          PreToolUse: [
            {
              matcher: "^(mcp_byte_rooms_.*|call_mcp_tool)$",
              hooks: [{ type: "command", command, timeout: 5 }],
            },
          ],
        },
      };
      save("hooks.json", hooksConfig);
      // Ready-to-mount project plugin bundle in private owner-only dir (never writes root/.agents/).
      const pluginsRoot = join(dir, "plugins");
      const pluginDir = join(pluginsRoot, "byte-rooms");
      mkdirSync(pluginDir, { recursive: true, mode: 0o700 });
      save(join("plugins", "byte-rooms", "plugin.json"), {
        name: "byte-rooms",
        description: "Byte local discussion rooms MCP and identity hooks (owner-only generated bundle).",
      });
      save(join("plugins", "byte-rooms", "mcp_config.json"), agServer);
      save(join("plugins", "byte-rooms", "hooks.json"), hooksConfig);
      save("project-plugins-snippet.json", { entries: [{ path: pluginsRoot }] });
      save(
        "open.html",
        `<!doctype html><meta charset="utf-8"><meta name="referrer" content="no-referrer"><a href="${base}/?project=${id}#rooms=${keys.operator}">进入 Byte 研讨室</a>`,
      );
    },
  };
}
