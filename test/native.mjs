// Exercise the real Mod handlers in CI without an installed CLI or a model account.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
const source = readFileSync(new URL("../plugins/claude-native/hooks/register.js", import.meta.url))
const { register } = await import("data:text/javascript;base64," + source.toString("base64"))
const handlers = new Map()
register((event, ...args) => {
  const handler = { run: args.at(-1) }
  handlers.set(event, handler)
  return { catch(fn) { handler.fail = fn } }
})

let output
const api = {
  plugin: { root: "/mod" },
  command: { register: spec => assert.equal(spec.name, "privacy") },
  process: { run: async (args, opts) => {
    assert.deepEqual(args, ["python3", "-IB", "/mod/filter.py"])
    assert.ok(opts.timeoutMs > 0)
    return output(JSON.parse(opts.stdin))
  } },
}
async function fire(event, e) {
  const handler = handlers.get(event)
  const next = value => { next.called = true; return value }
  try {
    return await handler.run(api, e, next)
  } catch (err) {
    if (!handler.fail) throw err
    return handler.fail(api, e, next)
  }
}
const row = (text, spans = [], dictionary = "abc") => () => ({
  exitCode: 0, stdout: JSON.stringify({ rows: [[text, spans]], dictionary }),
})
const label = "青柠松塔"
const a = "{{TEMP_aaaaaaaaaaaaaaaa}}"
const b = "{{TEMP_bbbbbbbbbbbbbbbb}}"
const display = async text => (await fire("ui.render", { props: { text } })).props.text
const prompt = { text: "🚲" + label }
await fire("session.start", {})
output = row("🚲" + a, [[a, 1, 4]])
assert.equal((await fire("prompt.submit", prompt)).text, "🚲" + a)
output = row("🚲" + b, [[b, 1, 4]])
assert.equal((await fire("prompt.submit", prompt)).text, "🚲" + a)
assert.equal(await display(a + b), label + b)
for (const value of ["[link](./" + a + ")", "https://example.test/" + a, "<a>" + a + "</a>"])
  assert.equal(await display(value), value)
assert.ok((await fire("prompt.submit", { ...prompt, attachments: [{}] })).drop)
assert.ok((await fire("prompt.submit", { ...prompt, command: "help" })).drop)
assert.ok((await fire("prompt.submit", { text: b + label })).drop)
output = row("check")
assert.match((await fire("command.run", {})).text, /APG ready/)
const event = { door: "tool-result", message: { content: [
  { type: "tool_result", tool_use_id: "id", content: [{ type: "text", text: label }, { type: "image" }] },
] } }
for (const failure of [
  () => { throw Error("timeout") }, () => ({ exitCode: 1 }), () => ({ ...row(label)(), isStdoutTruncated: true }),
  () => ({ exitCode: 0, stdout: "bad data" }), row(label, [], "changed"),
]) {
  output = failure
  assert.ok((await fire("prompt.submit", prompt)).drop)
  const [tool] = (await fire("session.append", event)).message.content
  assert.equal(tool.tool_use_id, "id")
  assert.equal(tool.content.length, 1)
  assert.match(tool.content[0].text, /withheld/)
}
const ctx = await fire("prompt.context", { blocks: [{ name: "claudeMd", text: label }] })
assert.match(ctx.blocks[0].text, /withheld/)
output = row("check")
assert.match((await fire("command.run", {})).text, /unavailable/)
assert.ok((await fire("prompt.submit", prompt)).drop)
await fire("session.start", {})
assert.equal(await display(a), a)
console.log("PASS native Mod registration, aliases, display, reset, scan failure and attachment handling")
