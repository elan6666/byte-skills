import { existsSync, lstatSync } from "node:fs";
import { join } from "node:path";
import { json } from "../files.mjs";

// Only the desktop operator grants this exception. The service still checks its current roster.
export function readNoProject(dir) {
  const file = join(dir, "no-project.json");
  if (!existsSync(file)) return [];
  const stat = lstatSync(file);
  if (!stat.isFile() || stat.uid !== process.getuid() || stat.mode & 0o077)
    throw Error("No Project 授权文件必须为本人私有");
  const ids = json(file, 32768);
  if (
    !Array.isArray(ids) ||
    !ids.every((id) => typeof id === "string" && /^antigravity:app:[a-zA-Z0-9_-]{1,120}$/.test(id))
  )
    throw Error("No Project 原会话地址无效");
  return ids;
}
