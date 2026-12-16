import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";
import { join } from "node:path";
import { createConnection } from "node:net";
import { build, preview } from "vite";
import { assignedUrl, openTunnel } from "./telegram-tunnel.mjs";

const root = fileURLToPath(new URL("../../", import.meta.url));
const frontend = join(root, "frontend");
const useTunnelHunt = process.argv.includes("--tunnelhunt");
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

async function checkPort(port) {
  const socket = createConnection({ host: "127.0.0.1", port });
  try {
    await once(socket, "connect");
  } catch (error) {
    if (error.code === "ECONNREFUSED") return;
    throw error;
  } finally {
    socket.destroy();
  }
  throw new Error(`Порт ${port} занят. Сначала останови текущий запуск через Shift+F5.`);
}

async function run() {
  await checkPort(8000);
  await checkPort(4173);
  await build({ root: frontend });
  if (useTunnelHunt) {
    console.log("TunnelHunt: сторонний HTTPS-туннель для тестовых данных. Без регистрации до 15 минут.");
  }
  tunnel = openTunnel(root, 4173, useTunnelHunt);
  tunnel.on("error", err => stop(1, err.message));
  let url;
  tunnel.on("exit", () => {
    if (useTunnelHunt && !url) {
      console.error(
        "Если TunnelHunt ответил Permission denied (publickey), добавь в аккаунт только публичный ключ " +
        ".tools/tunnelhunt/id_ed25519.pub или выбери профиль localhost.run.",
      );
    }
    stop(1, "Туннель закрыт. Запусти профиль заново.");
  });
  timeout = setTimeout(() => stop(1, "Туннель не выдал HTTPS-адрес за минуту."), 60000);
  for await (const line of createInterface({ input: tunnel.stdout })) {
    const assigned = assignedUrl(line, useTunnelHunt);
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
