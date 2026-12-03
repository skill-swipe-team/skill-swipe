import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { createConnection } from "node:net";
import { build, preview } from "vite";

const root = fileURLToPath(new URL("../../", import.meta.url));
const frontend = join(root, "frontend");
const knownHosts = fileURLToPath(new URL("./localhost-run-known-hosts", import.meta.url));
const windows = process.platform === "win32";
const python = join(root, ".venv", windows ? "Scripts/python.exe" : "bin/python");
let tunnel, api, server, timeout;

function stop(code, reason) {
  if (reason) console.error(reason);
  clearTimeout(timeout);
  tunnel?.kill();
  if (api?.pid && api.exitCode === null && api.signalCode === null) {
    if (windows) spawnSync("taskkill", ["/PID", String(api.pid), "/T", "/F"], { stdio: "ignore" });
    else api.kill();
  }
  server?.httpServer.close();
  process.exit(code);
}
process.once("SIGINT", () => stop(0));
process.once("SIGTERM", () => stop(0));

async function checkApiPort() {
  const socket = createConnection({ host: "127.0.0.1", port: 8000 });
  try {
    await once(socket, "connect");
  } catch (error) {
    if (error.code === "ECONNREFUSED") return;
    throw error;
  } finally {
    socket.destroy();
  }
  throw new Error("Порт 8000 занят. Сначала останови текущий backend через Shift+F5.");
}

async function run() {
  await checkApiPort();
  await build({ root: frontend });
  tunnel = spawn("ssh", [
    "-F", windows ? "NUL" : "/dev/null",
    "-o", `UserKnownHostsFile="${knownHosts}"`,
    "-o", "StrictHostKeyChecking=yes", "-o", "HostKeyAlgorithms=ssh-ed25519",
    "-o", "IdentityAgent=none", "-o", "IdentityFile=none", "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=12", "-o", "ExitOnForwardFailure=yes",
    "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=2",
    "-T", "-R", "80:127.0.0.1:4173", "nokey@localhost.run",
  ], { stdio: ["ignore", "pipe", "inherit"] });
  tunnel.on("error", err => stop(1, err.message));
  tunnel.on("exit", () => stop(1, "Туннель закрыт. Запусти профиль заново."));
  timeout = setTimeout(() => stop(1, "localhost.run не выдал HTTPS-адрес за минуту."), 60000);
  let url;
  for await (const line of createInterface({ input: tunnel.stdout })) {
    const assigned = line.match(/tunneled with tls termination, (https:\/\/[\w.-]+)/i)?.[1];
    if (!assigned || assigned === url) continue;
    if (url) throw new Error("Адрес туннеля изменился. Перезапусти профиль и отправь /menu.");
    clearTimeout(timeout);
    url = assigned;
    server = await preview({
      root: frontend,
      preview: { host: "127.0.0.1", port: 4173, strictPort: true, allowedHosts: [new URL(url).hostname] },
    });
    api = spawn(python, ["backend/main.py"], {
      cwd: root, env: { ...process.env, MINI_APP_URL: url }, stdio: "inherit",
    });
    api.on("error", err => stop(1, err.message));
    api.on("exit", code => stop(code ?? 1));
    console.log(`Mini App: ${url}\nПосле запуска бота отправь /menu и открой новую кнопку.`);
  }
}
run().catch(error => stop(1, error.message));
