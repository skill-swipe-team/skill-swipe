import { randomBytes } from "node:crypto";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [
    {
      name: "miniapp-startup",
      transformIndexHtml(_html, context) {
        if (context.server) return;
        return [
          {
            tag: "link",
            attrs: {
              rel: "preload",
              as: "script",
              referrerpolicy: "no-referrer",
              href: "https://telegram.org/js/telegram-web-app.js",
            },
            injectTo: "head-prepend",
          },
        ];
      },
      configurePreviewServer(server) {
        const dist = resolve(server.config.root, server.config.build.outDir);
        server.middlewares.use((req, res, next) => {
          const [path, query] = (req.url ?? "").split("?", 2);
          // A missing file may fall back to index.html, which must stay fresh.
          if (
            (req.method === "GET" || req.method === "HEAD") &&
            /^\/assets\/[\w.-]+-[\w-]{8}\.(js|css)$/.test(path) &&
            existsSync(resolve(dist, path.slice(1)))
          ) {
            res.setHeader(
              "Cache-Control",
              "public, max-age=31536000, immutable",
            );
          }
          if (
            req.method === "GET" &&
            (path === "/" || path === "/index.html")
          ) {
            const id = randomBytes(6).toString("hex");
            res.setHeader("Server-Timing", 'miniapp;desc="' + id + '"');
            console.info(
              "[MiniApp] requested",
              new Date().toISOString(),
              "id=" + id,
            );
          }
          if (path !== "/__miniapp/startup" || req.method !== "POST")
            return next();

          // Print only known outcomes, IDs and integer timings from the WebView.
          const params = new URLSearchParams(query);
          const id = params.get("id") ?? "";
          const outcome = params.get("outcome") ?? "";
          const start = params.get("start") ?? "";
          const duration = params.get("total_ms") ?? "";
          if (
            !/^[a-f0-9]{12}$/.test(id) ||
            !/^\d{13}$/.test(start) ||
            !/^\d{1,9}$/.test(duration) ||
            !/^(home|skills|upload|feed|matches|registration|sdk_error|auth_error|skills_error)$/.test(
              outcome,
            )
          ) {
            res.writeHead(400).end();
            return;
          }
          const fields = [
            "attempt",
            "html_ms",
            "js_ms",
            "js_bytes",
            "css_ms",
            "css_bytes",
            "app_ms",
            "sdk_wait_ms",
            "auth_ms",
            "skills_ms",
            "total_ms",
          ];
          const timings = fields
            .filter((key) => /^\d{1,9}$/.test(params.get(key) ?? ""))
            .map((key) => key + "=" + params.get(key));
          console.info(
            "[MiniApp] startup",
            "id=" + id,
            "outcome=" + outcome,
            "started_at=" + new Date(Number(start)).toISOString(),
            "ended_at=" +
              new Date(Number(start) + Number(duration)).toISOString(),
            ...timings,
          );
          res.writeHead(204).end();
        });
      },
    },
  ],
  server: { proxy: { "/api/v1/": "http://127.0.0.1:8000" } },
});
