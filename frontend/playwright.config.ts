import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 2,
  use: {
    viewport: { width: 390, height: 844 },
    launchOptions: { executablePath: process.env.CHROME_PATH || undefined },
  },
  webServer: [
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5183",
      url: "http://127.0.0.1:5183",
      env: { VITE_BOT_URL: "https://t.me/testbot" },
    },
    {
      command:
        "npm run build -- --outDir .test-dist && npm run preview -- --outDir .test-dist --host 127.0.0.1 --port 4183 --strictPort",
      url: "http://127.0.0.1:4183",
      env: { VITE_BOT_URL: "https://t.me/testbot", VITE_API_URL: "" },
    },
  ],
});
