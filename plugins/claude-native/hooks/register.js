// This module only restores known dictionary labels while drawing a reply.
// Never rewrite a tool argument or the stored response with the original.
const withheld = "[Local privacy check failed. Content withheld.]"
const refused = { drop: "Local privacy check failed. Check /privacy and restart after changing the dictionary." }
const token = /\{\{TEMP_[a-z2-7]{16}\}\}/g

function newSession(dictionary) {
  return { aliases: new Map(), labels: new Map(), dictionary }
}

async function local($, input) {
  const result = await $.process.run(["python3", "-IB", $.plugin.root + "/filter.py"], {
    stdin: JSON.stringify(input), timeoutMs: 25000,
  })
  if (result.exitCode !== 0 || result.isStdoutTruncated) throw Error("filter unavailable")
  return JSON.parse(result.stdout)
}

async function filter($, state, texts, model = true) {
  if (state.contextFailed) throw Error("context check failed")
  const { dictionary, rows } = await local($, { texts, model, dictionary: state.dictionary })
  if (typeof dictionary !== "string" || !Array.isArray(rows) || rows.length !== texts.length ||
      (state.dictionary !== undefined && state.dictionary !== dictionary)) throw Error("invalid filter state")
  state.dictionary = dictionary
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
        if (state.aliases.size >= 4096) throw Error("session limit")
        state.aliases.set(value, tag)
        state.labels.set(tag, value)
      }
      rename.set(tag, state.aliases.get(value))
    }
    return text.replace(token, id => rename.get(id) || id)
  })
  return output
}

// Modify only API text blocks, preserving tool IDs and other pinned fields.
// A failed scan replaces the whole visible text with a constant.
function rewrite(blocks, transform) {
  if (!Array.isArray(blocks) || !blocks.length) return [{ type: "text", text: withheld }]
  return blocks.flatMap(block => {
    if (!block || typeof block.type !== "string") return [{ type: "text", text: withheld }]
    if (block.type === "text") return [{ ...block, text: transform(block.text) }]
    if (block.type === "tool_result") {
      const parts = block.content
      const content = typeof parts === "string" ? transform(parts)
        : Array.isArray(parts) ? rewrite(parts, transform) : withheld
      return [{ ...block, content }]
    }
    if (["image", "document", "audio"].includes(block.type)) return [{ type: "text", text: withheld }]
    return [block]
  })
}

// Adapted from claude-code-redact scrub.ts (MIT). Drop unscanned nested payloads as a unit.
function withhold(blocks) {
  if (!Array.isArray(blocks) || !blocks.length) return [{ type: "text", text: withheld }]
  return blocks.map(block => {
    if (!block || typeof block.type !== "string" || ["image", "document", "audio"].includes(block.type))
      return { type: "text", text: withheld }
    if (block.type === 'text') return { ...block, text: withheld }
    if (block.type === 'tool_result') return { ...block, content: withheld }
    return block
  })
}

function stopStep($, e) {
  try {
    $.ui.log("Privacy check blocked this request. Check /privacy or use /clear for older messages.")
  } catch {}
  return { index: e.index, turnId: e.turnId, stopReason: null, usage: null, toolUses: [], answer: "" }
}

export function register(on) {
  let state = newSession()
  // A remote surface can choose its own name. Disable display restoration for
  // the rest of the process once any client attaches, even a "terminal".
  let shared = false
  on("session.attach", ($, e, next) => {
    shared = true
    return next(e)
  })
  on("session.end", ($, e, next) => {
    state = newSession(state.dictionary)
    return next(e)
  })
  on("session.start", async ($, e, next) => {
    state = newSession()
    try {
      const surfaces = await $.session.surfaces()
      shared ||= surfaces.length !== 1 || surfaces[0] !== "terminal"
    } catch {
      shared = true
    }
    await $.command.register({ name: "privacy", description: "Check the local privacy filter" })
    return next(e)
  })
  on("command.run", { command: "privacy" }, async ($, e) => {
    if (state.contextFailed) return { text: "APG unavailable. Context scan failed. Check instruction file sizes and restart.", isTextDisplayOnly: true }
    try {
      await filter($, state, ["APG local check"])
      return { text: "APG ready · " + (state.dictionary ? "dictionary loaded" : "no private dictionary") +
        (shared ? " · display restoration disabled" : " · labels in memory: " + state.labels.size), isTextDisplayOnly: true }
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
    if (e.attachments?.length) return { drop: "Attachments withheld. Review a masked copy separately." }
    const [text, ...context] = await filter($, state, [e.text, ...(e.context || [])])
    if ((e.command || e.isMeta) && text !== e.text) return refused
    return next({ ...e, text, ...(context.length ? { context } : {}) })
  }).catch(($, e, next) => next.called ? next(e) : refused)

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
    state.contextFailed = true
    return { instructionFiles: [], blocks: e.blocks.map(b => ({ ...b, text: withheld })) }
  })

  on("prompt.compose", async ($, e, next) => {
    const { sections } = await next(e)
    if (!sections.length) return { sections }
    const safe = await filter($, state, sections.map(s => s.text), false)
    return { sections: sections.map((s, i) => ({ ...s, text: safe[i] })) }
  }).catch(() => {
    state.contextFailed = true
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
    function inspect(blocks) {
      for (const b of blocks) {
        if (b.type === "text") texts.push(b.text)
        if (b.type === "tool_result") {
          if (typeof b.content === "string") texts.push(b.content)
          else inspect(b.content || [])
        }
        if (b.type === "tool_use") texts.push(JSON.stringify(b.input))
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
      const texts = []
      const original = e.message.content
      rewrite(original, text => { texts.push(text); return text })
      const safe = texts.length ? await filter($, state, texts, e.door === "tool-result") : []
      let i = 0
      const content = rewrite(original, () => safe[i++])
      return next({ ...e, message: { ...e.message, content } })
    }).catch(($, e, next) => {
      if (next.called) return next(e)
      return next({ ...e, message: { ...e.message, content: withhold(e.message?.content) } })
    })
  on("ui.render", { component: "AssistantMessage" }, ($, e, next) => {
    if (shared || e.surface !== "terminal" || !state.labels.size || !e.props.text.includes("{{TEMP_")) return next(e)
    // Avoid inserting labels into Markdown links, HTML or URL targets.
    if (/[:][\/]|\]\s*[(\[]|[<>]|^\s*\[.*?\]:/m.test(e.props.text)) return next(e)
    const text = e.props.text.replace(token, id => state.labels.get(id) || id)
    return next({ ...e, props: { ...e.props, text } })
  })
}
