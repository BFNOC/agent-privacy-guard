import { createHash } from "node:crypto"
import { spawnSync } from "node:child_process"
import { isAbsolute } from "node:path"
import { Plugin } from "@opencode/plugin"

const withheld = "[Local filter withheld this input]"
function filter(text: string) {
  if (typeof text !== "string") return withheld
  if (!text.trim()) return text
  const helper = process.env.APG_PREVIEW
  if (!helper || !isAbsolute(helper)) return withheld
  const r = spawnSync(helper, ["preview"], {
    input: text, encoding: "utf8", timeout: 330000, maxBuffer: 1024 * 1024,
  })
  return r.status === 0 && r.stdout ? r.stdout : withheld
}
export default Plugin.define({
  id: "agent-private",
  async setup(ctx) {
    let prepared = process.env.APG_PREPARED_SHA256
    delete process.env.APG_PREPARED_SHA256
    await ctx.session.hook("prompt", (event) => {
      const once = prepared
      prepared = undefined
      const text = event.prompt.text
      const files = event.prompt.files?.length
      event.prompt.text = withheld
      event.prompt.files = []
      if (!files && typeof text === "string") {
        const same = once && createHash("sha256").update(text).digest("hex") === once
        event.prompt.text = same ? text : filter(text)
      }
    })
    await ctx.tool.hook("execute.after", (event) => {
      if (event.status !== "completed") {
        if (event.error) event.error.message = withheld
        return
      }
      // OpenCode can present content[] to the model separately from typed output.
      // Drop extra metadata, attachments and unsupported result shapes.
      const result = event.result
      const blocked = { type: "text", text: withheld }
      event.result = { output: withheld, content: [blocked], metadata: {} }
      const parts = Array.isArray(result.content)
        ? result.content.map((p) => p.type === "text" && typeof p.text === "string"
            ? { type: "text", text: filter(p.text) } : blocked)
        : [blocked]
      const raw = result.output
      let output: unknown = withheld
      if (typeof raw === "string") output = filter(raw)
      else if (raw?.type === "text" && typeof raw.content === "string")
        output = { type: "text", content: filter(raw.content), offset: raw.offset }
      event.result = { output, content: parts, metadata: {} }
    })
  },
})
