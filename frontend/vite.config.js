import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode, command }) => {
  if (command === "build") return { plugins: [react()] };
  const env = loadEnv(mode, process.cwd(), "VITE_");
  const target = new URL(env.VITE_DEV_PROXY_TARGET || "http://127.0.0.1:8000");
  if (!["localhost", "127.0.0.1", "[::1]"].includes(target.hostname)) {
    throw new Error("The development proxy requires a loopback backend.");
  }
  const proxy = { "/api": { target: target.origin, changeOrigin: true } };
  return { plugins: [react()], server: { proxy }, preview: { proxy } };
});
