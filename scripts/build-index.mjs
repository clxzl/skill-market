import { execFileSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative, sep } from "node:path";

const root = process.cwd();
const skillsDir = join(root, "skills");
const MAX_FILES = 200;
const MAX_BYTES = 5 * 1024 * 1024;
const MAX_SKILL_MD = 50000;
const SKIP = new Set([".git", ".skill-source.json", ".DS_Store", "Thumbs.db"]);

function frontmatterField(head, key) {
  const line = head.split(/\r?\n/).find((item) => item.trim().startsWith(`${key}:`));
  return line ? line.trim().slice(key.length + 1).trim().replace(/^["']|["']$/g, "") : "";
}

function describe(text, name) {
  const trimmed = text.replace(/^﻿/, "");
  const match = trimmed.match(/^---\r?\n([\s\S]*?)\r?\n---/);
  const head = match ? match[1] : "";
  const body = match ? trimmed.slice(match[0].length) : trimmed;
  const description =
    frontmatterField(head, "description") ||
    body
      .split(/\r?\n/)
      .map((line) => line.trim())
      .find((line) => line && !line.startsWith("#") && !line.startsWith("```")) ||
    "";
  return {
    name,
    description: description.slice(0, 400),
    category: frontmatterField(head, "category").slice(0, 60),
    author: frontmatterField(head, "author").slice(0, 80),
  };
}

function walk(dir, base = dir, out = []) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (SKIP.has(entry.name)) continue;
    const full = join(dir, entry.name);
    if (entry.isSymbolicLink()) throw new Error(`不允许符号链接：${relative(root, full)}`);
    if (entry.isDirectory()) walk(full, base, out);
    else if (entry.isFile()) out.push({ rel: relative(base, full).split(sep).join("/"), full });
  }
  return out;
}

const skills = [];
if (existsSync(skillsDir)) {
  for (const entry of readdirSync(skillsDir, { withFileTypes: true }).sort((a, b) =>
    a.name.localeCompare(b.name),
  )) {
    if (!entry.isDirectory() || entry.name.startsWith(".")) continue;
    const dir = join(skillsDir, entry.name);
    if (!existsSync(join(dir, "SKILL.md"))) throw new Error(`skills/${entry.name} 缺少 SKILL.md`);
    const files = walk(dir);
    if (files.length > MAX_FILES) throw new Error(`${entry.name} 文件数超过 ${MAX_FILES}`);
    let total = 0;
    for (const file of files) total += statSync(file.full).size;
    if (total > MAX_BYTES) throw new Error(`${entry.name} 总大小超过 5 MB`);
    const text = readFileSync(join(dir, "SKILL.md"), "utf8");
    const meta = describe(text, entry.name);
    let author = meta.author;
    if (!author) {
      try {
        author = execFileSync("git", ["log", "-1", "--format=%an", "--", `skills/${entry.name}`], {
          cwd: root,
          encoding: "utf8",
        }).trim();
      } catch {
        // 非 Git 环境或尚无提交时留空，App 显示为匿名
      }
    }
    skills.push({ ...meta, author: author.slice(0, 80), skillMd: text.slice(0, MAX_SKILL_MD), files: files.map((f) => f.rel) });
  }
}

writeFileSync(join(root, "index.json"), JSON.stringify({ skills }, null, 2) + "\n");
console.log(`index.json: ${skills.length} 个技能`);
