// Real extension handlers, synthetic event APIs. An absent helper makes
// every additional filter attempt fail closed, including repeated input.
import assert from "node:assert/strict"
import { createHash } from "node:crypto"
import { readFileSync } from "node:fs"
import { stripTypeScriptTypes } from "node:module"

const text = "你好 {{TERM_abcdefgh}}"
const digest = createHash("sha256").update(text).digest("hex")
delete process.env.APG_PREVIEW
for (const source of ["pi.ts", "opencode/index.ts"]) {
  const code = readFileSync(new URL("../adapters/" + source, import.meta.url), "utf8")
    .replace('import { Plugin } from "@opencode/plugin"', "const Plugin = { define: x => x }")
  const plugin = (await import("data:text/javascript;base64," +
    Buffer.from(stripTypeScriptTypes(code)).toString("base64"))).default
  async function prepare() {
    process.env.APG_PREPARED_SHA256 = digest
    const handlers = {}
    const hook = (name, run) => { handlers[name] = run }
    if (source === "pi.ts") plugin({ on: hook })
    else await plugin.setup({ session: { hook }, tool: { hook } })
    assert.equal(process.env.APG_PREPARED_SHA256, undefined)
    return async (value, files = []) => {
      if (handlers.input) return (await handlers.input({ text: value, images: files }, {})).text
      const event = { prompt: { text: value, files } }
      await handlers.prompt(event)
      assert.deepEqual(event.prompt.files, [])
      return event.prompt.text
    }
  }
  const prompt = await prepare()
  assert.equal(await prompt(text), text)
  assert.notEqual(await prompt(text), text)
  const changed = await prepare()
  assert.notEqual(await changed(text + " 广东"), text + " 广东")
  assert.notEqual(await changed(text), text)
  assert.notEqual(await (await prepare())(text, ["attachment"]), text)
  console.log("PASS", source, "only identical first text reuses the preview")
}
