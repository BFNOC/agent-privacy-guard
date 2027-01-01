// Exercise the real Mod handlers in CI without an installed CLI or a model account.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
const source = readFileSync(new URL("../plugins/claude-native/hooks/register.js", import.meta.url))
const { register } = await import("data:text/javascript;base64," + source.toString("base64"))
const handlers = []
const install = () => register((event, ...args) => {
  const handler = { event, run: args.at(-1), match: args.length === 2 ? args[0] : {} }
  handlers.push(handler)
  return { catch(fn) { handler.fail = fn } }
})
install()

let output
const api = {
  env: { get: async () => undefined },
  session: { surfaces: async () => ["terminal"] },
  ui: { log: message => assert.ok(!message.includes(label)) },
  plugin: { root: "/mod" },
  command: { register: spec => assert.equal(spec.name, "privacy") },
  process: { run: async (args, opts) => {
    assert.deepEqual(args, ["python3", "-IB", "/mod/filter.py"])
    assert.equal(opts.timeoutMs, 120000)
    return output(JSON.parse(opts.stdin))
  } },
}
async function fire(event, e, aborted = false) {
  const handler = handlers.find(h => h.event === event && Object.entries(h.match)
    .every(([k, v]) => [v].flat().includes(e[k])))
  if (!handler) return e
  const next = value => { next.called = true; return value }
  next.called = false
  next.signal = { aborted }
  try {
    return await handler.run(api, e, next)
  } catch (err) {
    if (!handler.fail) throw err
    next.error = { kind: err.hookTimeout ? "timeout" : "throw", message: err.message }
    return handler.fail(api, e, next)
  }
}
const row = (text, spans = [], dictionary = "abc") => () => ({
  exitCode: 0, stdout: JSON.stringify({ rows: [[text, spans]], dictionary }),
})
const label = "青柠松塔"
const a = "{{TEMP_aaaaaaaaaaaaaaaa}}"
const b = "{{TEMP_bbbbbbbbbbbbbbbb}}"
const display = async (text, surface="terminal") =>
  (await fire("ui.render", { component: "AssistantMessage", surface, props: { text } })).props.text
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
assert.ok((await fire("prompt.submit", { ...prompt, command: { name: "help", args: label } })).drop)
assert.ok((await fire("prompt.submit", { ...prompt, isMeta: true })).drop)
assert.equal(await display(a, "mobile"), a)
assert.equal((await fire("ui.render", {component:"UserMessage", surface:"terminal",props:{text:a}})).props.text, a)
output = row(b, [[b, b.length, 4]])
assert.ok((await fire("prompt.submit", { text: b + label })).drop)
output = row("masked")
assert.match((await fire("command.run", {command:"fork", args:label})).text, /refused/)
assert.equal((await fire("command.run", {command:"clear", args:""})).command, "clear")
assert.equal((await fire("prompt.attachment", {type:"file", text:label})).text, "masked")
output = () => ({exitCode:0,stdout:'{"allowed":false}'})
assert.ok((await fire("prompt.mention", {path:"/tmp/sample.pdf"})).deny)
output = () => ({exitCode:0,stdout:JSON.stringify({dictionary:"abc", rows:[["safe",[]],["filtered",[]]]})})
const input = { blocks:[{name:"claudeMd",text:label}], instructionFiles:[{kind:"project",path:"/fixture/CLAUDE.md",content:label}] }
const sanitized = await fire("prompt.context", input)
assert.equal(sanitized.blocks[0].text,"safe")
assert.equal(sanitized.instructionFiles[0].content,"filtered")
assert.deepEqual((await fire("prompt.submit",{text:label,context:[label]})).context, ["filtered"])
output = row("check")
assert.match((await fire("command.run", {command:"privacy"})).text, /APG ready/)
const sections = [{ scope:"session", id:"memory", text:label }]
assert.equal((await fire("prompt.compose", {sections})).sections[0].text, "check")
for (const tool of ["Edit", "Write", "MultiEdit", "NotebookEdit"]) {
  for (const content of [a, b, "【邮箱1】", "【…】", "{{EMAIL_abcdefgh}}"]) {
    assert.ok((await fire("tool.call", {tool, content})).deny)
  }
  assert.equal((await fire("tool.call", {tool, content:"ordinary"})).content, "ordinary")
}
assert.equal((await fire("tool.call", {tool:"Bash", command:a})).command, a)

async function step(messages, answer, agentId) {
  let sent = 0
  const e = {turnId:"local", index:0, agentId}
  api.session.messages = async opts => {
    assert.equal(opts.agentId, agentId)
    return messages
  }
  const next = async function* () { sent++; return {answer:"passed"} }
  output = answer
  const h = handlers.find(h => h.event === "turn.step")
  let value
  try { value = (await h.run(api, e, next).next()).value }
  catch { value = (await h.fail(api, e, next).next()).value }
  assert.equal(value.answer, sent ? "passed" : "")
  return sent
}
const approved = e => ({exitCode:0, stdout:JSON.stringify({allowed:e.audit[0]==="clean"})})
const history = text => [{role:"user",content:[{type:"tool_result", content:[{type:"text",text}]}]}]
assert.equal(await step(history("clean"), approved, "subagent"), 1)
assert.equal(await step(history(label), approved), 0)
assert.equal(await step([{role:"user",content:[{type:"image"}]}], approved), 0)
assert.equal(await step(history("clean"), () => { throw Error("timeout") }), 0)
assert.equal(await step({deny:"unreadable"}, approved), 0)
// Arguments the model wrote never stop a step. Its text and the tool result beside them are still checked.
const call = {type:"tool_use", id:"id", name:"Bash", input:{command:label}}
const strict = e => ({exitCode:0, stdout:JSON.stringify({allowed:!JSON.stringify(e.audit).includes(label)})})
assert.equal(await step([{role:"assistant",content:[call]}, ...history("clean")], strict), 1)
assert.equal(await step([{role:"assistant",content:[call]}, ...history(label)], strict), 0)
assert.equal(await step([{role:"assistant",content:[{type:"text",text:label}, call]}], strict), 0)
output = row("check")
const event = { door: "tool-result", message: { content: [
  { type: "tool_result", tool_use_id: "id", content: [{ type: "text", text: label }, { type: "image" }] },
] } }
for (const door of ["command", "note", "queue", "tool-result", "notice", "response", "prompt"]) {
  const [tool] = (await fire("session.append", {...event, door})).message.content
  assert.equal(tool.content[0].text, "check")
  names(tool.content[1].text, "this content format cannot be checked")
}
// A notice names the cause and never repeats checked text, an exception or a path.
function names(notice, cause) {
  assert.ok(notice.includes("Reason: " + cause + "."), notice)
  assert.ok(/^[ -~]+$/.test(notice) && !notice.includes("/private/") && !notice.includes("undefined"), notice)
}
async function refusedFor(cause, failure) {
  output = failure
  const { drop } = await fire("prompt.submit", prompt)
  const [tool] = (await fire("session.append", event)).message.content
  assert.equal(tool.tool_use_id, "id")
  assert.match(tool.content, /^\[Local privacy check failed\. Content withheld\. Reason: /)
  assert.match(drop, /^Local privacy check failed\. Reason: /)
  names(drop, cause)
  names(tool.content, cause)
}
const exit = exitCode => () => ({ exitCode, stdout: label, stderr: label + " /private/words.txt" })
const timedOut = "the privacy check timed out or the filter could not start"
const tooLarge = "the content is too large or has too many parts for one check"
const changed = "the private dictionary changed during this session"
for (const [cause, failure] of [
  [timedOut, () => { throw Error("timed out: " + label + " /private/filter.py") }],
  [tooLarge, exit(10)],
  [tooLarge, () => ({ ...row(label)(), isStdoutTruncated: true })],
  [changed, exit(11)],
  [changed, row(label, [], "changed")],
  ["the private dictionary is missing, unreadable or invalid", exit(12)],
  ["the filter engine, its queue or Docker failed or rejected the request", exit(13)],
  ["unknown error", exit(1)],
  ["unknown error", exit(99)],
  ["unknown error", () => ({ exitCode: 0, stdout: label })],
  ["unknown error", () => ({ exitCode: 0, stdout: "{}" })],
]) await refusedFor(cause, failure)
// Claude Code can also stop the hook itself.
const submit = handlers.find(h => h.event === "prompt.submit")
const { run } = submit
submit.run = () => { throw Object.assign(Error(label), { hookTimeout: true }) }
names((await fire("prompt.submit", prompt)).drop, timedOut)
submit.run = run
output = row("masked")
names((await fire("prompt.submit", { ...prompt, isMeta: true })).drop, "sensitive text in a command or automatic message cannot be masked")
const people = Array.from({ length: 4097 }, (_, i) => String.fromCodePoint(0x4e00 + i))
const tags = people.map((_, i) => b.replace("bbb", [i >> 10, i >> 5, i].map(n => "abcdefghijklmnopqrstuvwxyz234567"[n & 31]).join("")))
output = row(tags.join(""), tags.map((tag, i) => [tag, i, 1]))
names((await fire("prompt.submit", { text: people.join("") })).drop, "this session has too many display labels, use /clear")

output = exit(10)
const ctx = await fire("prompt.context", input)
assert.deepEqual(ctx.instructionFiles, [])
names(ctx.blocks[0].text, tooLarge)
assert.ok(!JSON.stringify(ctx).includes(label))
output = row("check")
assert.match((await fire("command.run", {command:"privacy"})).text, /unavailable/)
names((await fire("command.run", {command:"privacy"})).text, tooLarge)
await refusedFor("an earlier context scan failed, " + tooLarge, output)
await fire("session.end", {reason:"clear"})
output = exit(13)
assert.deepEqual(await fire("prompt.compose", {sections}), {sections:[]})
await refusedFor("an earlier context scan failed, the filter engine, its queue or Docker failed or rejected the request", row("check"))
await fire("session.end", {reason:"clear"})
assert.equal(await display(a), a)
output = row("🚲" + b, [[b, 1, 4]])
assert.equal((await fire("prompt.submit",prompt)).text, "🚲"+b)
assert.equal(await display(b), label)
const tool = "mcp__agent-privacy-guard__run_task"
const runTask = task => fire("tool.run", { tool, task })
assert.ok((await runTask("test")).deny)
const key = "a".repeat(64)
let spec
let requests = []
const runProcess = api.process.run
api.env.get = async name => name === "APG_TASK_BROKER" ? "123" : undefined
api.tool = { register: async value => { spec = value } }
api.process.run = async (args, opts) => {
  if (args.at(-1) !== "call") return runProcess(args, opts)
  assert.deepEqual(args, ["python3", "-IB", "/mod/tasks.py", "call"])
  const req = JSON.parse(opts.stdin)
  requests.push(req)
  const answer = req.open ? { key, tasks: ["test", "build"], dictionary:"abc" } : req.status ? { ready: true } :
    req.close ? { closed: true } : { result: "Exit code 0" }
  if (req.task === "build") return { exitCode: 1, stdout: label, stderr: label }
  return { exitCode: 0, stdout: JSON.stringify(answer) }
}
await fire("session.end", { reason: "clear" })
await fire("session.start", {})
assert.equal(spec.name, "run_task")
assert.equal(spec.runsCode, true)
assert.deepEqual(spec.inputSchema.properties.task.enum, ["test", "build"])
assert.equal(spec.inputSchema.additionalProperties, false)
assert.ok(!JSON.stringify(spec).includes(key))
assert.ok((await runTask("other")).deny)
assert.ok((await fire("tool.run", {tool, task:"test"}, true)).deny)
assert.deepEqual(requests, [{ open: true }])
assert.deepEqual(await runTask("test"), { result: "Exit code 0" })
assert.deepEqual(requests.at(-1), { key, task: "test" })
assert.match((await runTask("build")).deny, /unavailable/)
output = row("check")
assert.match((await fire("command.run", {command:"privacy"})).text, /tasks: test, build/)
await fire("session.end", { reason: "clear" })
assert.deepEqual(requests.at(-1), { key, close: true })
assert.ok((await runTask("test")).deny)
await fire("session.start", {})
const sshTool = "mcp__agent-privacy-guard__ssh_task"
const target = { host: "example.test", user: "demo", project: "/srv/app", argv: ["pnpm", "test"] }
const ssh = extra => fire("tool.run", { tool: sshTool, ...target, ...extra })
assert.ok((await ssh()).deny)
await fire("session.end", { reason: "clear" })
const ticket = "b".repeat(64)
const commands = []
let prompts = 0, allowed = false, cached = false, revokeFails = false
api.command.register = command => commands.push(command.name)
api.process.run = async (args, opts) => {
  if (args.at(-1) === "approve") {
    prompts++
    assert.deepEqual(args, ["/usr/bin/python3", "-IB", "/mod/tasks.py", "approve"])
    assert.deepEqual(opts, {terminal: true, env: {APG_SSH_APPROVAL: ticket}})
    return { exitCode: allowed ? 0 : 2, stdout: label, stderr: label }
  }
  if (args.at(-1) !== "call") return runProcess(args, opts)
  const req = JSON.parse(opts.stdin)
  requests.push(req)
  if (req.revoke && revokeFails) throw Error("timeout")
  if (req.revoke || req.clear) cached = false
  if (req.commit) cached = true
  const answer = req.open ? {key, ssh:true, tasks:[], dictionary:"abc"} : req.revoke ? {revoked:true} : req.clear ? {cleared:true} :
    req.status ? {ssh:cached ? "authorized" : "ready"} : req.close ? {closed:true} :
    req.ssh && !cached ? {approval:ticket} : {result:"safe"}
  return {exitCode:0, stdout:JSON.stringify(answer)}
}
requests = []
await fire("session.start", {})
assert.deepEqual(commands, ["privacy", "ssh-revoke"])
assert.equal(spec.name, "ssh_task")
assert.equal(spec.runsCode, true)
assert.equal(spec.inputSchema.additionalProperties, false)
assert.equal(spec.inputSchema.properties.password, undefined)
assert.match((await fire("command.run", {command:"privacy"})).text, /SSH ready/)
await ssh({agentId:"child"})
await ssh({password:label})
assert.ok((await fire("tool.run", {tool:sshTool, ...target}, true)).deny)
assert.deepEqual(requests, [{open:true}, {key, status:true}])
const deniedSSH = await ssh()
assert.match(deniedSSH.deny, /declined/)
assert.ok(deniedSSH.deny && !JSON.stringify(deniedSSH).includes(label))
assert.deepEqual(requests.at(-1), {key, ssh:target})
allowed = true
const also = [["pnpm", "run", "lint"]]
assert.deepEqual(await ssh({also}), {result:"safe"})
assert.deepEqual(requests.slice(-2), [{key, ssh:{...target, also}}, {key, commit:ticket}])
assert.deepEqual(await ssh({argv:also[0]}), {result:"safe"})
assert.equal(prompts, 2)
assert.match((await fire("command.run", {command:"privacy"})).text, /SSH authorized/)
revokeFails = true
assert.match((await fire("command.run", {command:"ssh-revoke"})).text, /blocked/)
assert.ok((await ssh()).deny)
assert.deepEqual(requests.at(-1), {key, revoke:true})
revokeFails = false
assert.match((await fire("command.run", {command:"ssh-revoke"})).text, /revoked/)
assert.deepEqual(requests.at(-1), {key, revoke:true})
const authorized = ssh()
assert.match((await ssh()).deny, /busy/)
assert.deepEqual(await authorized, {result:"safe"})
assert.equal(prompts, 3)
await fire("session.end", {reason:"clear"})
assert.deepEqual(requests.at(-1), {key, clear:true})
assert.match((await fire("command.run", {command:"privacy"})).text, /SSH ready/)
assert.deepEqual(await ssh(), {result:"safe"})
assert.equal(prompts, 4)
output = row("🚲" + b, [[b, 1, 4]])
await fire("prompt.submit", prompt)
assert.equal(await display(b), label)
await fire("session.attach", { surface:"terminal", clientId:"remote" })
assert.deepEqual(requests.at(-1), { key, close: true })
assert.ok((await runTask("test")).deny)
assert.ok((await ssh()).deny)
assert.equal(await display(b), b)
handlers.length = 0
install()
spec = undefined
api.session.surfaces = async () => []
await fire("session.start", {})
assert.equal(spec, undefined)
assert.ok((await ssh()).deny)
// Attached images: off unless enabled, then masked, checked by the user and sent as an id only.
handlers.length = 0
install()
const view = "mcp__agent-privacy-guard__view_masked_image"
const attached = { text: label, attachments: [{ type: "image", id: "one" }, { type: "image", id: "two" }] }
let enabled, choice, media, sent, removed, asked, timers, files, box, accept = true
let masking
api.env.get = async name => name === "APG_IMAGES" ? enabled : undefined
api.env.set = async (name, value) => { assert.equal(name, "APG_IMAGES_PID"); masking = value }
api.session.surfaces = async () => ["terminal"]
api.command.register = () => {}
Object.assign(api.ui, { status: () => {}, ask: async (question, { options }) => { asked.push(question); assert.equal(options[0], "Cancel"); return choice(question) } })
api.prompt = { media: async ({ id }) => media(id), submit: async value => { sent.push(value); return accept ? { text: value.text } : { drop: "no" } },
  read: async () => ({ text: box }), fill: async ({ text }) => { box = text } }
api.fs = { read: async path => ({ base64: files[path] }) }
api.clock = { after: (ms, fn) => timers.push(fn) }
api.process.run = async (args, opts) => {
  if (args[0] === "rm") { removed.push(...args.slice(3)); return { exitCode: 0 } }
  const request = JSON.parse(opts.stdin)
  if (!request.image) return runProcess(args, opts)
  assert.equal(request.dictionary, "abc")
  const path = "/tmp/apg-1/masked/" + request.image + ".png"
  files[path] = "MASKED_" + request.image
  return { exitCode: 0, stdout: JSON.stringify({ path, masked: request.image === "one" }) }
}
async function attach(e = attached, draft) {
  sent = []; removed = []; asked = []; timers = []; files = {}; box = draft
  output = row("safe")
  const result = await fire("prompt.submit", e)
  box ??= e.text
  assert.ok(result.drop && !result.text, "the original prompt never enters")
  for (const timer of timers) await timer()
  return result.drop
}
media = id => ({ type: "image", mediaType: "image/png", base64: id })
choice = () => "Send this copy"
spec = undefined
await fire("session.start", {})
assert.equal(spec, undefined)
assert.match(await attach(), /--images/)
assert.deepEqual([asked, sent], [[], []])
for (enabled of ["", "1", "auto", "auto:", "other:1"]) {
  await fire("session.start", {})
  assert.equal(spec ?? masking, undefined, "only the launcher's format enables images")
}
enabled = "ask:1"
await fire("session.start", {})
assert.equal(spec.name, "view_masked_image")
assert.equal(masking, "1", "Read opens once the Mod is ready")
assert.match(await attach(), /masked copy/)
assert.match(asked[0], /one\.png \(masked\), .*two\.png \(NOTHING MASKED\)/)
assert.equal(sent.length, 1)
assert.ok(sent[0].text.startsWith("safe\n\n") && sent[0].text.includes("one, two") && !sent[0].text.includes(label))
assert.ok(sent[0].wait === false && sent[0].asUser)
assert.deepEqual(removed, ["/tmp/apg-1/masked/one.png", "/tmp/apg-1/masked/two.png"])
assert.equal(box, "", "a sent prompt does not stay in the input box")
await attach(attached, "edited meanwhile")
assert.equal(box, "edited meanwhile")
accept = false
api.ui.log = message => asked.push(message)
await attach()
assert.match(asked.at(-1), /Could not send/)
assert.equal(box, label)
accept = true
assert.equal((await fire("tool.check", { tool: view })).decision, "allow")
assert.equal((await fire("tool.run", { tool: view, image: "one" })).content[0].source.data, "MASKED_one")
assert.ok((await fire("tool.run", { tool: view, image: "other" })).deny)
// Only this tool's own result may carry an image to the model.
const picture = [{ type: "tool_result", tool_use_id: "v", content: [{ type: "image" }] }]
const appended = async tool => (await fire("session.append", { door: "tool-result", origin: { kind: "tool", tool }, message: { content: picture } })).message.content[0].content[0].type
assert.equal(await appended(view), "image")
assert.equal(await appended("Read"), "text")
const viewed = name => [{ role: "assistant", content: [{ type: "tool_use", id: "v", name }] }, { role: "user", content: picture }]
const allow = () => ({ exitCode: 0, stdout: '{"allowed":true}' })
assert.equal(await step(viewed(view), allow), 1)
assert.equal(await step(viewed("Read"), allow), 0)
assert.equal(await step([...viewed(view), { role: "user", content: [{ type: "image" }] }], allow), 0)
// Every other outcome sends nothing and removes the files.
for (const answer of [() => "Cancel", () => "yes", () => { throw Error("dismissed") }]) {
  choice = answer
  assert.equal(await attach(), "Image not sent.")
  assert.equal(sent.length, 0)
  assert.equal(removed.length, 2)
  assert.equal(box, label)
}
choice = () => "Send this copy"
for (const [failure, cause] of [
  [() => ({ type: "image", base64: "one", next: 4 }), tooLarge],
  [() => ({ deny: "gone" }), "this content format cannot be checked"],
  [() => ({ unreadable: "broken" }), "this content format cannot be checked"],
]) {
  media = id => id === "one" ? { type: "image", base64: id } : failure()
  names(await attach(), cause)
  assert.deepEqual([asked, sent, removed], [[], [], []])
}
media = id => ({ type: "image", base64: id })
for (const extra of [{ isMeta: true }, { command: { name: "x", args: "" } }, { attachments: [{ type: "document", id: "one" }] }]) {
  await attach({ ...attached, ...extra })
  assert.deepEqual([asked, sent], [[], []])
}
// Images in tool results: the same check, and the text beside an image survives every outcome.
const shot = id => ({ type: "image", source: { type: "base64", data: id } })
async function toolResult(blocks = [{ type: "text", text: label }, shot("one"), shot("two")], door = "tool-result") {
  sent = []; removed = []; asked = []; files = {}
  output = row("safe")
  const message = { content: [{ type: "tool_result", tool_use_id: "r", content: blocks }] }
  const [result] = (await fire("session.append", { door, origin: { kind: "tool", tool: "Read" }, message })).message.content
  assert.equal(result.tool_use_id, "r")
  assert.ok(result.content.every(b => b.type === "text") && !JSON.stringify(result).includes(label))
  return result.content.map(b => b.text)
}
choice = () => "Send this copy"
let parts = await toolResult()
assert.equal(parts[0], "safe")
assert.match(parts[1], /view_masked_image: one\]$/)
assert.match(parts[2], /view_masked_image: two\]$/)
assert.equal(asked.length, 1)
assert.equal(removed.length, 2)
choice = () => "Cancel"
parts = await toolResult()
assert.equal(parts[0], "safe")
assert.match(parts[1] + parts[2], /not shared.*not shared/)
// Two parallel results with different images: each answer applies to its own image.
choice = async question => question.includes("one.png") ? "Send this copy" : "Cancel"
const [first, second] = await Promise.all(["one", "three"].map(async id => JSON.stringify(await fire("session.append",
  { door: "tool-result", origin: { kind: "tool", tool: "Read" }, message: { content: [{ type: "tool_result", tool_use_id: id, content: [shot(id)] }] } }))))
assert.match(first, /view_masked_image: one\]/)
assert.match(second, /not shared/)
assert.ok((await fire("tool.run", { tool: view, image: "three" })).deny)
// The text is checked first, so nobody reviews an image in a withheld result.
asked = []
const scan = api.process.run
api.process.run = async (args, opts) => JSON.parse(opts.stdin).texts ? { exitCode: 10 } : scan(args, opts)
const long = [{ type: "tool_result", tool_use_id: "r", content: [{ type: "text", text: label }, shot("one")] }]
names((await fire("session.append", { door: "tool-result", message: { content: long } })).message.content[0].content, tooLarge)
assert.deepEqual(asked, [])
api.process.run = scan
choice = () => "Send this copy"
names((await toolResult([{ type: "text", text: label }, { type: "image", source: { type: "url" } }]))[1], "this content format cannot be checked")
names((await toolResult([{ type: "text", text: label }, { type: "document" }]))[1], "this content format cannot be checked")
names((await toolResult(undefined, "prompt"))[1], "this content format cannot be checked")
assert.deepEqual(asked, [])
const mask = api.process.run
api.process.run = async (args, opts) => args[0] !== "rm" && JSON.parse(opts.stdin).image ? { exitCode: 13 } : mask(args, opts)
parts = await toolResult()
assert.equal(parts[0], "safe")
names(parts[1], "the filter engine, its queue or Docker failed or rejected the request")
api.process.run = async (args, opts) => args[0] !== "rm" && JSON.parse(opts.stdin).image ? { exitCode: 14 } : mask(args, opts)
names((await toolResult())[1], "this content format cannot be checked")
api.process.run = mask
// auto sends without a question and says what happened.
enabled = "auto:1"
await fire("session.start", {})
api.ui.log = message => asked.push(message)
choice = () => assert.fail("auto must not ask")
assert.match(await attach(), /masked copy/)
assert.equal(sent.length, 1)
assert.match((await toolResult())[1], /view_masked_image: one\]$/)
assert.deepEqual(asked, ["Image sent without review: masked, NOTHING MASKED"])
output = row("check")
assert.match((await fire("command.run", { command: "privacy" })).text, /image masking on, sent without review/)
enabled = "ask:1"
await fire("session.start", {})
// /clear while the question is open belongs to another conversation.
choice = async () => { await fire("session.end", { reason: "clear" }); return "Send this copy" }
assert.equal(await attach(), "Image not sent.")
assert.equal(sent.length, 0)
assert.ok((await fire("tool.run", { tool: view, image: "one" })).deny)
// The same between the answer and the delayed submit.
choice = () => "Send this copy"
const later = api.clock.after
api.clock.after = (ms, fn) => later(ms, async () => { await fire("session.end", { reason: "clear" }); await fn() })
await attach()
assert.equal(sent.length, 0)
assert.equal(asked.at(-1), "Image not sent.")
api.clock.after = later
// Read closes again and the copies are gone once a client attaches or the Mod unloads.
await attach()
assert.ok((await fire("tool.run", { tool: view, image: "one" })).content)
assert.equal(masking, "1")
await fire("session.end", { reason: "unload" })
assert.equal(masking, undefined)
await fire("session.start", {})
await attach()
await fire("session.attach", { surface: "remote" })
assert.equal(masking, undefined)
assert.ok((await fire("tool.run", { tool: view, image: "one" })).deny)
assert.match(await attach(), /--images/)
assert.deepEqual([asked, sent], [[], []])
names((await toolResult())[1], "this content format cannot be checked")
console.log("PASS attached and tool images need opt-in, ask or auto, originals never enter the conversation")
console.log("PASS SSH tool, approval, decline, reuse, revoke and local terminal restriction")
console.log("PASS named tasks, scoped requests, tool errors, clear and attach")
console.log("PASS native Mod registration, aliases, display, reset, scan failure and attachment handling")
