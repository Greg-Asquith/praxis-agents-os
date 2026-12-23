// apps/web/vite.config.ts

import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig, loadEnv } from "vite"

import { renderFrameSources } from "./docker/render-nginx-config.mjs"
import { framePages } from "./vite-frame-pages.ts"

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, ["VITE_API_BASE_URL", "WEB_ARTIFACT_ORIGIN"])
  return {
    plugins: [react(), tailwindcss(), framePages()],
    resolve: {
      alias: {
        "@": path.resolve(import.meta.dirname, "./src"),
      },
    },
    server: {
      host: "127.0.0.1",
      port: 3000,
      // The production policy's frame limit, so a framed page can't move itself here either.
      headers: {
        "Content-Security-Policy": renderFrameSources({
          apiBaseUrl: env["VITE_API_BASE_URL"] ?? "http://localhost:8000/api/v1",
          artifactOrigin: env["WEB_ARTIFACT_ORIGIN"],
        }),
      },
      // Bind mounts don't emit native FS events in containers; poll so HMR works.
      watch: { usePolling: true },
    },
    preview: {
      host: "127.0.0.1",
      port: 8080,
    },
  }
})
