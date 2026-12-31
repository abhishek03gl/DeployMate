import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";
import { readFileSync } from "node:fs";

export default defineConfig(({ mode, command }) => {
  if (command === "build") return { plugins: [react()] };
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const target = new URL(env.VITE_API_URL || "http://127.0.0.1:8000");
  if (!["localhost", "127.0.0.1", "[::1]"].includes(target.hostname)) {
    throw new Error("VITE_API_URL is for the loopback development proxy. Production uses /api.");
  }
  const proxy = { "/api": { target: target.origin, changeOrigin: true } };
  const deployment = JSON.parse(readFileSync(new URL("./vercel.json", import.meta.url), "utf8"));
  const headers = Object.fromEntries(deployment.headers
    .find((rule) => rule.source === "/:path*").headers.map(({ key, value }) => [key, value]));
  return { plugins: [react()], server: { proxy }, preview: { proxy, headers } };
});
