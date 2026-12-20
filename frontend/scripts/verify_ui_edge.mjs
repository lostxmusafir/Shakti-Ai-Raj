#!/usr/bin/env node
/**
 * Visual & DOM smoke verification for Universal Analyst frontend using headless Edge/Chrome.
 * Usage: node scripts/verify_ui_edge.mjs [--out <dir>] [--port 3199]
 */

import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_DIR = path.resolve(__dirname, "..");

const args = process.argv.slice(2);
const outIdx = args.indexOf("--out");
const portIdx = args.indexOf("--port");
const PORT = portIdx >= 0 && args[portIdx + 1] ? Number(args[portIdx + 1]) : 3199;
const OUT_DIR =
  outIdx >= 0 && args[outIdx + 1]
    ? path.resolve(args[outIdx + 1])
    : path.join(os.tmpdir(), "shakti_ui_audit");

const BROWSER_CANDIDATES = [
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
];

function findBrowser() {
  for (const candidate of BROWSER_CANDIDATES) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return null;
}

async function waitForServer(url, timeoutMs = 20000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(url);
      if (res.ok) return true;
    } catch {
      /* server starting */
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`Next.js server did not become ready at ${url}`);
}

async function main() {
  if (!fs.existsSync(path.join(FRONTEND_DIR, ".next"))) {
    throw new Error(".next production build not found. Run `npm run build` first.");
  }
  const browser = findBrowser();
  if (!browser) {
    throw new Error("No headless Edge/Chrome binary found on Windows.");
  }

  fs.mkdirSync(OUT_DIR, { recursive: true });
  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "edge_audit_"));

  const server = spawn(
    process.execPath,
    [path.join(FRONTEND_DIR, "node_modules", "next", "dist", "bin", "next"), "start", "-p", String(PORT)],
    { cwd: FRONTEND_DIR, stdio: "ignore", windowsHide: true },
  );

  const report = [];
  try {
    await waitForServer(`http://127.0.0.1:${PORT}/login`);

    const targets = [
      { route: "/login", name: "login_desktop", w: 1440, h: 900 },
      { route: "/login", name: "login_mobile", w: 520, h: 844 },
      { route: "/files", name: "files_shell", w: 1440, h: 900 },
      { route: "/policies", name: "policies_shell", w: 1440, h: 900 },
      { route: "/chat", name: "chat_shell", w: 1440, h: 900 },
    ];

    for (const t of targets) {
      const url = `http://127.0.0.1:${PORT}${t.route}`;
      const shotPath = path.join(OUT_DIR, `${t.name}.png`);
      execFileSync(
        browser,
        [
          "--headless=new",
          "--no-first-run",
          "--disable-gpu",
          `--user-data-dir=${profileDir}`,
          `--window-size=${t.w},${t.h}`,
          "--virtual-time-budget=2500",
          `--screenshot=${shotPath}`,
          url,
        ],
        { stdio: "pipe" },
      );

      const dom = execFileSync(
        browser,
        [
          "--headless=new",
          "--no-first-run",
          "--disable-gpu",
          `--user-data-dir=${profileDir}`,
          "--virtual-time-budget=2000",
          "--dump-dom",
          url,
        ],
        { encoding: "utf8", stdio: ["pipe", "pipe", "pipe"] },
      );

      const bytes = fs.existsSync(shotPath) ? fs.statSync(shotPath).size : 0;
      const hasBody = /<body[\s>]/i.test(dom) && dom.length > 500;
      report.push({
        target: t.name,
        route: t.route,
        viewport: `${t.w}x${t.h}`,
        screenshotBytes: bytes,
        domBytes: dom.length,
        ok: bytes > 1000 && hasBody,
      });
    }
  } finally {
    server.kill();
    fs.rmSync(profileDir, { recursive: true, force: true });
  }

  console.log(JSON.stringify({ outDir: OUT_DIR, checks: report }, null, 2));
  if (report.some((r) => !r.ok)) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err.message || err);
  process.exit(1);
});
