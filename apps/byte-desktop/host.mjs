// One WebView and one explicitly selected project per local service.
import { createDesktopServer } from "./server.mjs";
import { hash, rootPath } from "../byte-workbench/lib/files.mjs";
import { randomBytes } from "node:crypto";
import { join } from "node:path";
import { homedir } from "node:os";
import { readFileSync, mkdirSync, writeFileSync, existsSync, realpathSync } from "node:fs";
import { once } from "node:events";

process.umask(0o077);
const [folder] = process.argv.slice(2);
const root = folder ? rootPath(folder) : null;
if (root === "/" || root === homedir()) throw Error("请选择具体项目目录");

const stateDir = join(homedir(), "Library/Application Support/Byte");
mkdirSync(stateDir, { recursive: true, mode: 0o700 });
const dataHome = realpathSync(stateDir);
const secret = randomBytes(32).toString("hex");
const project = root ? hash(root).slice(0, 24) : "";
const portFile = root ? join(dataHome, project + ".port") : null;
let port = 0;
if (portFile && existsSync(portFile)) {
  const saved = Number(readFileSync(portFile, "utf8").trim());
  if (!Number.isInteger(saved) || saved < 1024 || saved > 65535) throw Error("本地端口无效");
  port = saved;
}

const server = createDesktopServer({
  root,
  nativeHome: homedir(),
  dataHome,
  secret,
});

server.listen(port, "127.0.0.1");
await once(server, "listening");
const number = server.address().port;
let config = "";
if (root) {
  config = join(dataHome, ".config/byte-workbench/rooms", project);
  if (!port && portFile) writeFileSync(portFile, String(number), { flag: "wx", mode: 0o600 });
}

// Never emit operator keys or MCP tokens to stdout or child env.
console.log(JSON.stringify({ number, secret, project, config }));

let closing = false;
async function shutdown() {
  if (closing) return;
  closing = true;
  setTimeout(() => process.exit(0), 2000).unref();
  await server.closeDesktop();
  process.exit(0);
}
process.on("SIGTERM", shutdown);
process.on("SIGINT", shutdown);
process.stdin.once("end", shutdown);
process.stdin.resume();
