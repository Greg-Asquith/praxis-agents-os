// apps/web/vite-frame-pages.ts

import { createHash } from "node:crypto"
import { mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"
import { build, type Plugin } from "vite"

import { FRAME_SECURITY_HEADERS } from "./docker/render-nginx-config.mjs"

// The email frames run in opaque origins, which can't load module scripts, so
// each entry is built on its own as a classic script.
const FRAMES = {
  "editor-frame": { entry: "src/frames/editor-frame.ts", title: "Email editor" },
  "preview-frame": { entry: "src/frames/preview-frame.ts", title: "Email preview" },
} as const
type FrameName = keyof typeof FRAMES

const FRAME_PAGE_STYLES = [
  "html,body{margin:0;background:#fff}",
  "body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;font-size:14px;",
  "line-height:1.5;color:#111827;word-break:break-word;overflow-x:hidden}",
  "#root{padding:12px}",
  "img{max-width:100%;height:auto}",
].join("")

const root = import.meta.dirname
// The frame scripts import only from these folders, so a change elsewhere keeps them.
const FRAME_SOURCES = [path.resolve(root, "src/frames"), path.resolve(root, "src/lib")]

function framePage(name: FrameName, scriptPath: string) {
  return [
    '<!doctype html><html lang="en"><head><meta charset="utf-8">',
    `<title>${FRAMES[name].title}</title><style>${FRAME_PAGE_STYLES}</style></head>`,
    `<body><div id="root"></div><script src="${scriptPath}"></script></body></html>`,
  ].join("")
}

async function buildFrameScript(name: FrameName, mode: string) {
  const result = await build({
    configFile: false,
    define: { "process.env.NODE_ENV": JSON.stringify(mode) },
    logLevel: "warn",
    mode,
    resolve: { alias: { "@": path.resolve(root, "src") } },
    root,
    build: {
      emptyOutDir: false,
      lib: {
        entry: path.resolve(root, FRAMES[name].entry),
        formats: ["iife"],
        name: "PraxisFrame",
      },
      minify: mode === "production",
      write: false,
    },
  })
  const outputs = Array.isArray(result) ? result : [result]
  for (const output of outputs) {
    if ("output" in output) {
      const chunk = output.output.find((item) => item.type === "chunk")
      if (chunk) {
        return chunk.code
      }
    }
  }
  throw new Error(`The ${name} script didn't build.`)
}

export function framePages(): Plugin {
  let outDir = "dist"
  let isBuild = false
  return {
    name: "praxis-frame-pages",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir)
      isBuild = config.command === "build"
    },
    configureServer(server) {
      const scripts = new Map<FrameName, Promise<string>>()
      server.watcher.on("change", (file) => {
        if (FRAME_SOURCES.some((folder) => file.startsWith(folder))) {
          scripts.clear()
        }
      })
      server.middlewares.use((request, response, next) => {
        const match = /^\/(editor-frame|preview-frame)(\.html|\.js)$/.exec(
          request.url?.split("?")[0] ?? ""
        )
        const name =
          match?.[1] === "editor-frame" || match?.[1] === "preview-frame" ? match[1] : null
        if (!match || !name) {
          next()
          return
        }
        if (match[2] === ".html") {
          response.writeHead(200, { "Content-Type": "text/html", ...FRAME_SECURITY_HEADERS })
          response.end(framePage(name, `/${name}.js`))
          return
        }
        const script = scripts.get(name) ?? buildFrameScript(name, "development")
        scripts.set(name, script)
        script.then(
          (code) => {
            response.writeHead(200, {
              "Content-Type": "text/javascript",
              "Cache-Control": "no-cache",
            })
            response.end(code)
          },
          (error: unknown) => {
            scripts.delete(name)
            next(error)
          }
        )
      })
    },
    async closeBundle() {
      if (!isBuild) {
        return
      }
      mkdirSync(path.join(outDir, "assets"), { recursive: true })
      for (const name of Object.keys(FRAMES) as FrameName[]) {
        const code = await buildFrameScript(name, "production")
        const hash = createHash("sha256").update(code).digest("hex").slice(0, 10)
        const scriptPath = `/assets/${name}-${hash}.js`
        writeFileSync(path.join(outDir, scriptPath), code)
        writeFileSync(path.join(outDir, `${name}.html`), framePage(name, scriptPath))
      }
    },
  }
}
