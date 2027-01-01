// This module only restores known dictionary labels while drawing a reply.
// Never rewrite a tool argument or the stored response with the original.
// Fixed wording only, because the model can read it. Never add exception text,
// checked content, dictionary entries or paths.
const reasons = {
  start: "the privacy check timed out or the filter could not start",
  size: "the content is too large or has too many parts for one check",
  changed: "the private dictionary changed during this session",
  dictionary: "the private dictionary is missing, unreadable or invalid",
  engine: "the filter engine, its queue or Docker failed or rejected the request",
  labels: "this session has too many display labels, use /clear",
  format: "this content format cannot be checked",
  command: "sensitive text in a command or automatic message cannot be masked",
  unknown: "unknown error",
}
for (const [key, text] of Object.entries(reasons)) reasons["context-" + key] = "an earlier context scan failed, " + text
// Exit codes of filter.py. Any other code is an unknown error.
const exits = { 10: "size", 11: "changed", 12: "dictionary", 13: "engine", 14: "format" }
const withheld = key => "[Local privacy check failed. Content withheld. Reason: " + reasons[key] + ".]"
const refused = key => ({ drop: "Local privacy check failed. Reason: " + reasons[key] +
  ". Check /privacy and restart after changing the dictionary." })
const token = /\{\{TEMP_[a-z2-7]{16}\}\}/g

function newSession(dictionary) {
  return { aliases: new Map(), labels: new Map(), images: new Map(), dictionary }
}

// The message is only a lookup key. An unlisted one may quote private text.
function reason(next) {
  const { kind, message } = next.error || {}
  if (kind === "timeout") return "start"
  return Object.hasOwn(reasons, message) ? message : "unknown"
}

async function local($, input) {
  let result
  try {
    // Total time for one call. maxWait in service.go allows the same time for queueing alone.
    result = await $.process.run(["python3", "-IB", $.plugin.root + "/filter.py"], {
      stdin: JSON.stringify(input), timeoutMs: 120000,
    })
  } catch {
    // Claude Code rejects both a timeout and a failed start, without a stable way to tell them apart.
    throw Error("start")
  }
  if (result.exitCode !== 0) throw Error(exits[result.exitCode] || "unknown")
  if (result.isStdoutTruncated) throw Error("size")
  return JSON.parse(result.stdout)
}

async function filter($, state, texts, model = true) {
  if (state.contextFailed) throw Error("context-" + state.contextFailed)
  const { dictionary, rows, unmasked = "" } = await local($, { texts, model, dictionary: state.dictionary })
  if (typeof dictionary !== "string" || !Array.isArray(rows) || rows.length !== texts.length)
    throw Error("invalid filter state")
  if (state.dictionary !== undefined && state.dictionary !== dictionary) throw Error("changed")
  state.dictionary = dictionary
  state.unmasked = unmasked
  const output = rows.map(([text, spans], i) => {
    if (typeof text !== "string" || (!text.trim() && texts[i].trim())) throw Error("invalid text")
    const chars = spans.length ? Array.from(texts[i]) : []
    const rename = new Map()
    for (const [tag, start, length] of spans) {
      const value = chars.slice(start, start + length).join("")
      if (!Number.isInteger(start) || !Number.isInteger(length) || start < 0 || length < 1 ||
          !value || start + length > chars.length || !/^\{\{TEMP_[a-z2-7]{16}\}\}$/.test(tag) ||
          !text.includes(tag) || texts[i].includes(tag) || state.labels.has(tag)) throw Error("invalid label")
      if (!state.aliases.has(value)) {
        if (state.aliases.size >= 4096) throw Error("labels")
        state.aliases.set(value, tag)
        state.labels.set(tag, value)
      }
      rename.set(tag, state.aliases.get(value))
    }
    return text.replace(token, id => rename.get(id) || id)
  })
  return output
}

const VIEW = "mcp__agent-privacy-guard__view_masked_image"
const sendImage = "Send this copy"

// Mask images locally and keep the copies for view_masked_image. Returns no ids if the user declines.
async function shareImages($, state, sources, auto, current) {
  const copies = []
  try {
    $.ui.status("Masking image locally")
    for (const image of sources) {
      const { path, masked } = await local($, { image, dictionary: state.dictionary })
      copies.push({ path, masked })
      // Keep the reviewed bytes, so a later change to the file cannot be sent.
      copies.at(-1).data = (await $.fs.read(path, { as: "bytes" })).base64
      if (!copies.at(-1).data) throw Error("unknown")
    }
    $.ui.status(undefined)
    if (!auto) {
      const list = copies.map(c => c.path + (c.masked ? " (masked)" : " (NOTHING MASKED)")).join(", ")
      let answer
      try {
        // Cancel comes first, because the question can open while the user is typing and Enter picks the first option.
        answer = await $.ui.ask("Open and check for missed text, faces and QR codes: " + list +
          ". Edits to the file are not sent. Send to Claude?", { header: "Image", options: ["Cancel", sendImage] })
      } catch {}
      if (answer !== sendImage) return []
    }
    if (!current()) return []
    const ids = copies.map(c => c.path.replace(/^.*\/|\.png$/g, ""))
    ids.forEach((id, i) => state.images.set(id, copies[i].data))
    // shortcut: keeps the last 64 copies in memory, raise it if long sessions need older ones
    for (const id of [...state.images.keys()].slice(0, -64)) state.images.delete(id)
    if (auto) $.ui.log("Image sent without review: " + copies.map(c => c.masked ? "masked" : "NOTHING MASKED").join(", "))
    return ids
  } finally {
    $.ui.status(undefined)
    if (copies.length) await $.process.run(["rm", "-f", "--", ...copies.map(c => c.path)])
  }
}

// A hook can neither replace an attached image nor remove one sent while Claude is replying.
// Drop the whole prompt, then send its text again with the ids of the copies.
async function maskImages($, state, e, auto, current) {
  const [text, ...context] = await filter($, state, [e.text, ...(e.context || [])])
  const sources = []
  for (const { id } of e.attachments) {
    const media = await $.prompt.media({ id })
    if (media.next) throw Error("size")
    if (media.type !== "image" || !media.base64) throw Error("format")
    sources.push(media.base64)
  }
  const ids = await shareImages($, state, sources, auto, current)
  if (!ids.length) return { drop: "Image not sent." }
  const note = "[The local privacy filter removed the attached images. View the masked copies with " +
    "view_masked_image before answering: " + ids.join(", ") + "]"
  // The host refuses a submit from inside this event.
  $.clock.after(50, () => resend($, e.text, [text, ...context, note].join("\n\n"), current))
  return { drop: "Original image withheld. Sending the masked copy." }
}

// Every tool result passes session.append, so this covers Read, MCP screenshots and subagents.
// Returns the text that stands in for each image.
async function toolImages($, state, sources, auto, current) {
  try {
    if (!sources.every(data => typeof data === "string" && data)) throw Error("format")
    const ids = await shareImages($, state, sources, auto, current)
    return sources.map((_, i) => ids.length ? "[The local privacy filter removed this image. View the masked copy with " +
      "view_masked_image: " + ids[i] + "]" : "[This image was not shared. The user declined or could not be asked.]")
  } catch (error) {
    return sources.map(() => withheld(Object.hasOwn(reasons, error.message) ? error.message : "unknown"))
  }
}

async function resend($, draft, text, current) {
  if (!current()) return $.ui.log("Image not sent.")
  // Claude Code puts a dropped prompt back in the input box. Clear it unless the user has edited it.
  const restored = (await $.prompt.read()).text === draft
  if (restored) await $.prompt.fill({ text: "", mode: "replace" })
  try {
    if ((await $.prompt.submit({ text, asUser: true, wait: false })).drop) throw Error("dropped")
  } catch {
    if (restored) await $.prompt.fill({ text: draft, mode: "insert" })
    $.ui.log("Could not send the checked image copy. Attach the image again.")
  }
}

// Modify only API text blocks, preserving tool IDs and other pinned fields.
// A failed scan replaces the whole visible text with a constant.
function rewrite(blocks, transform, image = () => withheld("format")) {
  if (!Array.isArray(blocks) || !blocks.length) return [{ type: "text", text: withheld("format") }]
  return blocks.flatMap(block => {
    if (!block || typeof block.type !== "string") return [{ type: "text", text: withheld("format") }]
    if (block.type === "text") return [{ ...block, text: transform(block.text) }]
    if (block.type === "tool_result") {
      const parts = block.content
      const content = typeof parts === "string" ? transform(parts)
        : Array.isArray(parts) ? rewrite(parts, transform, image) : withheld("format")
      return [{ ...block, content }]
    }
    if (block.type === "image") return [{ type: "text", text: image(block) }]
    if (["document", "audio"].includes(block.type)) return [{ type: "text", text: withheld("format") }]
    return [block]
  })
}

// Adapted from claude-code-redact scrub.ts (MIT). Drop unscanned nested payloads as a unit.
function withhold(blocks, key) {
  if (!Array.isArray(blocks) || !blocks.length) return [{ type: "text", text: withheld(key) }]
  return blocks.map(block => {
    if (!block || typeof block.type !== "string" || ["image", "document", "audio"].includes(block.type))
      return { type: "text", text: withheld("format") }
    if (block.type === 'text') return { ...block, text: withheld(key) }
    if (block.type === 'tool_result') return { ...block, content: withheld(key) }
    return block
  })
}

function stopStep($, e) {
  try {
    $.ui.log("Privacy check blocked this request. Check /privacy or use /clear for older messages.")
  } catch {}
  return { index: e.index, turnId: e.turnId, stopReason: null, usage: null, toolUses: [], answer: "" }
}

// Scoped task requests only. The terminal helper and broker exchange the
// password directly. Never put it in a tool argument or a Mod result.
async function taskRequest($, request) {
  const reply = await $.process.run(["python3", "-IB", $.plugin.root + "/tasks.py", "call"], {
    stdin: JSON.stringify(request), timeoutMs: request.task || request.ssh || request.commit ? 550000 : 5000,
  })
  if (reply.exitCode !== 0 || reply.isStdoutTruncated) throw Error("task unavailable")
  return JSON.parse(reply.stdout)
}

async function closeTasks($, broker) {
  if (broker) {
    try { await taskRequest($, { key: broker.key, close: true }) }
    catch { $.ui.log("Could not confirm task shutdown. Exit Claude to end broker access.") }
  }
}

async function taskStatus($, broker) {
  if (!broker) return ""
  try {
    const status = await taskRequest($, { key: broker.key, status: true })
    const local = broker.tasks.length ? (status.ready ? " · tasks: " + broker.tasks.join(", ") : " · tasks expired") : ""
    const ssh = broker.blocked ? " · SSH blocked · retry /ssh-revoke" :
      status.ssh === "authorized" ? " · SSH authorized · /ssh-revoke" : " · SSH ready"
    return local + (broker.ssh ? ssh : "")
  } catch {}
  return " · tasks unavailable or busy"
}

async function registerSSH($) {
  const argv = { type: "array", items: { type: "string", minLength: 1, maxLength: 320 }, minItems: 1, maxItems: 32 }
  await $.tool.register({
    name: "ssh_task", runsCode: true, isDeferred: false,
    description: "Use for user-requested SSH work on a known host. The user approves locally and enters " +
      "credentials in their terminal. Never request or include a password in chat or arguments. " +
      "Use printable ASCII argv, at most 320 characters per quoted command. In also, propose the other exact commands " +
      "needed for this task up front. Later call with the same target and one approved argv at a time. " +
      "Each call starts a new connection. Use a full address, no SSH config aliases. " +
      "Stop on refusal, do not fall back to Bash.",
    inputSchema: { type: "object", properties: {
      host: { type: "string" }, port: { type: "integer", minimum: 1, maximum: 65535 },
      user: { type: "string" }, project: { type: "string", description: "Absolute remote working directory without spaces" },
      argv, also: { type: "array", items: argv, maxItems: 7 },
    }, required: ["host", "user", "project", "argv"], additionalProperties: false },
  })
  await $.command.register({ name: "ssh-revoke", description: "Revoke the current SSH approval" })
}

const noSSH = { deny: "SSH task unavailable. Stop and check /privacy with the user." }
const noTask = { deny: "Local task unavailable. Restart with --tasks and check /privacy." }

async function runTask($, e, active, stopped) {
  const ssh = e.tool === "mcp__agent-privacy-guard__ssh_task"
  const unavailable = ssh ? noSSH : noTask
  if (!active || stopped()) return unavailable
  if (ssh ? !active.ssh || e.agentId || e.password !== undefined : !active.tasks.includes(e.task))
    return unavailable
  if (active.busy) return { deny: "Task broker busy. Run one command at a time." }
  active.busy = true
  try {
    const { key } = active
    const { host, user, port, project, argv, also } = e
    let reply = await taskRequest($, ssh ? { key, ssh: { host, user, port, project, argv, also } } : { key, task: e.task })
    if (stopped()) return unavailable
    if (ssh && typeof reply.approval === "string" && /^[a-f0-9]{64}$/.test(reply.approval)) {
      // The ticket expires in the broker. Don't take the terminal back
      // from a user who may still be entering a password.
      const approved = await $.process.run(["/usr/bin/python3", "-IB", $.plugin.root + "/tasks.py", "approve"], {
        terminal: true, env: { APG_SSH_APPROVAL: reply.approval },
      })
      if (stopped()) return unavailable
      if (approved.exitCode === 2) return { deny: "SSH approval declined. Stop." }
      if (approved.exitCode !== 0) return { deny: "SSH terminal approval failed or expired. Check the local terminal." }
      reply = await taskRequest($, { key, commit: reply.approval })
    }
    if (stopped()) return unavailable
    if (typeof reply.deny === "string") return { deny: reply.deny }
    return typeof reply.result === "string" ? { result: reply.result } : unavailable
  } finally {
    active.busy = false
  }
}

export function register(on) {
  let state = newSession()
  let broker
  // A remote surface can choose its own name. Disable display restoration for
  // the rest of the process once any client attaches, even a "terminal".
  let shared = false
  let headless = false
  let images // "ask" or "auto" under --images
  on("session.attach", async ($, e, next) => {
    shared = true
    state.images.clear()
    const active = broker
    broker = undefined
    if (images) await $.env.set("APG_IMAGES_PID", undefined)
    await closeTasks($, active)
    return next(e)
  })
  on("session.end", async ($, e, next) => {
    const active = broker
    broker = undefined
    state = newSession(state.dictionary)
    // Without this Mod nothing masks an image, so guard.py has to block Read again.
    if (images && e.reason === "unload") await $.env.set("APG_IMAGES_PID", undefined)
    // /clear does not fire session.start again. Keep only the empty SSH
    // broker after it confirms disposal of all task values and approvals.
    if (e.reason === "clear" && active?.ssh && !shared) {
      try {
        const reply = await taskRequest($, { key: active.key, clear: true })
        if (reply.cleared && !shared) broker = { key: active.key, ssh: true, tasks: [] }
      } catch {}
    }
    if (!broker) await closeTasks($, active)
    return next(e)
  })
  on("session.start", async ($, e, next) => {
    state = newSession()
    const session = state
    try {
      const surfaces = await $.session.surfaces()
      // A local piped session has no display. Keep reply restoration off
      // there while allowing explicitly selected tasks.
      headless ||= surfaces.length === 0
      shared ||= !Array.isArray(surfaces) || surfaces.length > 1 || (surfaces.length === 1 && surfaces[0] !== "terminal")
    } catch {
      shared = true
    }
    await $.command.register({ name: "privacy", description: "Check the local privacy filter" })
    images = undefined
    const [, mode, pid] = /^(ask|auto):(\d+)$/.exec(await $.env.get("APG_IMAGES")) || []
    if (mode && !shared && !headless) {
      await $.tool.register({
        name: "view_masked_image", isDeferred: false,
        description: "View the locally masked copy of an image. Use the id from the user's message or a tool result.",
        inputSchema: { type: "object", properties: { image: { type: "string" } }, required: ["image"], additionalProperties: false },
      })
      images = mode
      await $.env.set("APG_IMAGES_PID", pid)
    }
    if (!shared && await $.env.get("APG_TASK_BROKER")) {
      let pending
      try {
        const opened = await taskRequest($, { open: true })
        const { key, tasks, dictionary } = opened
        const ssh = opened.ssh === true && !headless
        if (typeof key !== "string" || !/^[a-f0-9]{64}$/.test(key)) throw Error("invalid broker")
        pending = { key, tasks, ssh }
        if (typeof dictionary !== "string" || (session.dictionary !== undefined && dictionary !== session.dictionary) ||
            !Array.isArray(tasks) || (!tasks.length && !ssh) ||
            !tasks.every(t => typeof t === "string" && /^[a-z][a-z0-9_-]{0,47}$/.test(t)))
          throw Error("invalid tasks")
        session.dictionary = dictionary
        if (ssh) await registerSSH($)
        if (tasks.length) await $.tool.register({
          name: "run_task", runsCode: true, isDeferred: false,
          description: "Run a configured local development task with its private environment. " +
            "Use this instead of Bash for these tasks. Supply only the task name, never credentials.",
          inputSchema: { type: "object", properties: { task: { type: "string", enum: tasks } },
            required: ["task"], additionalProperties: false },
        })
        if (shared || session !== state) await closeTasks($, pending)
        else broker = pending
      } catch {
        await closeTasks($, pending)
        $.ui.log("Task broker unavailable. Check the dictionary and launch Claude directly, then restart.")
      }
    }
    return next(e)
  })
  // tool.run follows Claude's normal permission check. tool.call would skip it.
  on("tool.run", { tool: ["mcp__agent-privacy-guard__ssh_task", "mcp__agent-privacy-guard__run_task"] }, ($, e, next) => {
    const active = broker
    return runTask($, e, active, () => active !== broker || shared || state.contextFailed || next.signal?.aborted ||
      (e.tool === "mcp__agent-privacy-guard__ssh_task" && (headless || active.blocked)))
  }).catch(($, e) => e.tool === "mcp__agent-privacy-guard__ssh_task" ? noSSH : noTask)
  // The user has already checked this exact copy or started with --images auto.
  on("tool.check", { tool: VIEW }, () => ({ decision: "allow" }))
  on("tool.run", { tool: VIEW }, ($, e) => {
    const data = state.images.get(e.image)
    return data ? { result: "masked copy", content: [{ type: "image", source: { type: "base64", media_type: "image/png", data } }] }
      : { deny: "Masked copy unavailable. Ask the user to attach the image again, or read it again." }
  })
  on("command.run", { command: "ssh-revoke" }, async ($, e) => {
    const active = broker
    if (!active?.ssh) return { text: "SSH unavailable.", isTextDisplayOnly: true }
    active.blocked = true
    const reply = await taskRequest($, { key: active.key, revoke: true })
    if (reply.revoked !== true) throw Error("not revoked")
    active.blocked = false
    return { text: "SSH approval revoked.", isTextDisplayOnly: true }
  }).catch(() => ({ text: "SSH blocked. Retry /ssh-revoke after the task finishes or exit Claude.", isTextDisplayOnly: true }))
  on("command.run", { command: "privacy" }, async ($, e) => {
    if (state.contextFailed) return { text: "APG unavailable. Context scan failed. Reason: " + reasons[state.contextFailed] + ". Fix it and restart.", isTextDisplayOnly: true }
    try {
      await filter($, state, ["APG local check"])
      return { text: "APG ready · " + (state.dictionary ? "dictionary loaded" : "no private dictionary") +
        (shared || headless ? " · display restoration disabled" : " · labels in memory: " + state.labels.size) +
        (images && !shared ? " · image masking on" + (images === "auto" ? ", sent without review" : "") : "") +
        (state.unmasked ? " · unmasked: " + state.unmasked : " · full masking") +
        await taskStatus($, broker), isTextDisplayOnly: true }
    } catch {
      return { text: "APG unavailable. Check Docker and dictionary, then restart.", isTextDisplayOnly: true }
    }
  })
  // Forked commands do not necessarily raise prompt.submit. Refuse changed
  // arguments instead of running a command on a different file or session.
  const blocked = { text: "Local privacy check refused command arguments.", isTextDisplayOnly: true }
  on("command.run", async ($, e, next) => {
    if (e.command !== "privacy" && e.args?.trim()) {
      const [safe] = await filter($, state, [e.args])
      if (safe !== e.args) return blocked
    }
    return next(e)
  }).catch(($, e, next) => next.called ? next(e) : blocked)

  // @file reads do not raise the classic PreToolUse(Read) event.
  const denied = { deny: "Local privacy check withheld this file." }
  on("prompt.mention", async ($, e, next) => {
    const result = await local($, { mention: e.path, dictionary: state.dictionary })
    return result.allowed === true ? next(e) : denied
  }).catch(($, e, next) => next.called ? next(e) : denied)
  on("prompt.attachment", async ($, e, next) => {
    if (!e.text || e.type === "pdf_reference") return { text: null }
    const [text] = await filter($, state, [e.text], ["file", "already_read_file"].includes(e.type))
    return next({ ...e, text })
  }).catch(($, e, next) => next.called ? next(e) : { text: null })

  on("prompt.submit", async ($, e, next) => {
    if (e.attachments?.length) {
      if (!images || shared || e.command || e.isMeta || e.attachments.some(a => a.type !== "image"))
        return { drop: "Attachments withheld, masked copies included. Paste the text. Only PNG and JPEG images can be masked and sent, from a local terminal started with --images." }
      const session = state
      return maskImages($, session, e, images === "auto", () => session === state && !shared && !next.signal?.aborted)
    }
    const [text, ...context] = await filter($, state, [e.text, ...(e.context || [])])
    if ((e.command || e.isMeta) && text !== e.text) return refused("command")
    return next({ ...e, text, ...(context.length ? { context } : {}) })
  }).catch(($, e, next) => next.called ? next(e) : refused(reason(next)))

  on("prompt.context", async ($, e, next) => {
    // A directory change may send the files even when block edits are ignored.
    const files = e.instructionFiles || []
    const texts = [...e.blocks.map(b => b.text), ...files.map(f => f.content)]
    if (!texts.length) return next(e)
    const safe = await filter($, state, texts, false)
    const blocks = e.blocks.map((b, i) => ({ ...b, text: safe[i] }))
    const instructionFiles = files.map((f, i) => ({ ...f, content: safe[blocks.length + i] }))
    return next({ ...e, blocks, ...(files.length ? { instructionFiles } : {}) })
  }).catch(($, e, next) => {
    if (next.called) return next(e)
    const key = reason(next)
    state.contextFailed ||= key
    return { instructionFiles: [], blocks: e.blocks.map(b => ({ ...b, text: withheld(key) })) }
  })

  on("prompt.compose", async ($, e, next) => {
    const { sections } = await next(e)
    if (!sections.length) return { sections }
    const safe = await filter($, state, sections.map(s => s.text), false)
    return { sections: sections.map((s, i) => ({ ...s, text: safe[i] })) }
  }).catch(($, e, next) => {
    state.contextFailed ||= reason(next)
    return { sections: [] }
  })

  // A placeholder in a file edit can quietly corrupt the file. Never expand
  // originals into tool input, even when we know the corresponding label.
  const noEdit = { deny: "Privacy placeholders cannot be written to files. Ask for a local edit." }
  on("tool.call", { tool: ["Edit", "Write", "MultiEdit", "NotebookEdit"] }, ($, e, next) => {
    if (/\{\{[A-Z_]+_[a-z2-7]{8,16}\}\}|【(?:私密词|邮箱|密钥|凭据|姓名|学校|称呼|手机|证件|…)\d*】/.test(JSON.stringify(e))) return noEdit
    return next(e)
  }).catch(($, e, next) => next.called ? next(e) : noEdit)

  // Resumed rows can predate this Mod. Inspect the API view before every
  // step, including subagents. No copy of the history is cached by the Mod.
  on("turn.step", async function* ($, e, next) {
    const messages = await $.session.messages({ as: "api", ...(e.agentId ? { agentId: e.agentId } : {}) })
    if (state.contextFailed || !Array.isArray(messages)) return stopStep($, e)
    const texts = []
    const views = new Set()
    for (const row of messages) for (const b of row.content) if (b.type === "tool_use" && b.name === VIEW) views.add(b.id)
    function inspect(blocks) {
      for (const b of blocks) {
        if (b.type === "text") texts.push(b.text)
        if (b.type === "tool_result") {
          if (typeof b.content === "string") texts.push(b.content)
          else inspect((b.content || []).filter(c => c.type !== "image" || !views.has(b.tool_use_id)))
        }
        // Skip tool_use: the model wrote it, so the provider has it. It cannot be masked here, and one
        // false match, such as a decorator read as an email address, would stop every later step.
        if (["image", "document", "audio"].includes(b.type)) throw Error("unscanned media")
      }
    }
    for (const row of messages) inspect(row.content)
    const result = await local($, { audit: texts, dictionary: state.dictionary })
    if (result.allowed !== true) return stopStep($, e)
    return yield* next(e)
  }).catch(async function* ($, e, next) {
    if (next.called) return yield* next(e)
    return stopStep($, e)
  })

  on("session.append",
    async ($, e, next) => {
      if (e.door === "tool-result" && e.origin?.kind === "tool" && e.origin.tool === VIEW) return next(e)
      const texts = []
      const sources = []
      const original = e.message.content
      const session = state
      rewrite(original, text => { texts.push(text); return text }, block => { sources.push(block.source?.data); return "" })
      const safe = texts.length ? await filter($, session, texts, e.door === "tool-result") : []
      // After the text, so that nobody checks an image in a result that is withheld anyway.
      const notes = sources.length && images && !shared && e.door === "tool-result"
        ? await toolImages($, session, sources, images === "auto", () => session === state && !shared && !next.signal?.aborted) : []
      let i = 0
      let n = 0
      const content = rewrite(original, () => safe[i++], () => notes[n++] ?? withheld("format"))
      return next({ ...e, message: { ...e.message, content } })
    }).catch(($, e, next) => {
      if (next.called) return next(e)
      return next({ ...e, message: { ...e.message, content: withhold(e.message?.content, reason(next)) } })
    })
  on("ui.render", { component: "AssistantMessage" }, ($, e, next) => {
    if (shared || headless || e.surface !== "terminal" || !state.labels.size || !e.props.text.includes("{{TEMP_")) return next(e)
    // Avoid inserting labels into Markdown links, HTML or URL targets.
    if (/[:][\/]|\]\s*[(\[]|[<>]|^\s*\[.*?\]:/m.test(e.props.text)) return next(e)
    const text = e.props.text.replace(token, id => state.labels.get(id) || id)
    return next({ ...e, props: { ...e.props, text } })
  })
}
