import { spawnSync } from "node:child_process"
import { isAbsolute } from "node:path"

function filter(text: string) {
  if (!text.trim()) return text
  const helper = process.env.APG_PREVIEW
  if (!helper || !isAbsolute(helper)) throw new Error("Missing preview helper")
  const r = spawnSync(helper, ["preview"], {
    input: text, encoding: "utf8", timeout: 330000, maxBuffer: 1024 * 1024,
  })
  if (r.status !== 0 || !r.stdout) throw new Error("Local filter unavailable")
  return r.stdout
}
export default function privacy(pi: any) {
  pi.on("input", async (event: any, ctx: any) => {
    try {
      if (event.images?.length || !event.text?.trim()) throw new Error()
      return { action: "transform", text: filter(event.text), images: [] }
    } catch {
      ctx.ui?.notify?.("输入含附件或本地过滤失败，已停止。", "error")
      return { action: "handled" }
    }
  })
  pi.on("tool_result", async (event: any) => {
    try {
      const content = event.content.map((part: any) => {
        if (part.type !== "text") throw new Error()
        return { type: "text", text: filter(part.text) }
      })
      return { content, details: {}, structuredContent: {} }
    } catch {
      return { content: [{type:"text", text:"[Local filter withheld this tool result]"}],
               details: {}, structuredContent: {}, isError: true }
    }
  })
}
